"""Run the independent service center demo against private loopback MySQL."""

import argparse
from contextlib import closing, suppress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from mysql.connector import Error as MySQLError, connect

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "database"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HOST = "127.0.0.1"


def mysql_bin() -> Path:
    override = os.environ.get("SERVICE_CENTER_MYSQL_BIN")
    if override:
        path = Path(override)
    elif installed := shutil.which("mysqld"):
        path = Path(installed).parent
    else:
        path = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "MySQL" / "MySQL Server 8.4" / "bin"
    if not executable(path, "mysqld").is_file() or not executable(path, "mysql").is_file():
        raise RuntimeError("MySQL Server 8.4의 bin 위치를 SERVICE_CENTER_MYSQL_BIN에 지정해 주세요.")
    return path


def executable(path: Path, name: str) -> Path:
    return path / (name + ".exe" if os.name == "nt" else name)


def wait_ready(process: subprocess.Popen, check, label: str, seconds: int = 35):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{label}가 종료됐습니다. 시연 폴더의 로그를 확인해 주세요.")
        if value := check():
            return value
        time.sleep(0.22)
    raise RuntimeError(f"{label} 준비 시간이 초과됐습니다. 시연 폴더의 로그를 확인해 주세요.")


def free_ports(ports: tuple[int, ...]) -> None:
    if len(set(ports)) != len(ports) or not all(1024 <= port <= 65535 for port in ports):
        raise RuntimeError("서로 다른 1024–65535 포트를 지정해 주세요.")
    for port in ports:
        with socket.socket() as listener:
            try:
                listener.bind((HOST, port))
            except OSError as exc:
                raise RuntimeError(f"로컬 포트 {port}를 이미 사용 중입니다.") from exc


def settings_for(folder: Path) -> dict:
    file = folder / "settings.json"
    if file.is_file():
        return json.loads(file.read_text(encoding="utf-8"))
    if (folder / "mysql-data").exists():
        raise RuntimeError("시연 설정 파일이 필요한 데이터 폴더입니다. 다른 시연 이름을 지정해 주세요.")
    names = ("root_password", "center_password", "reader_password")
    values = {name: secrets.token_hex(24) for name in names}
    file.write_text(json.dumps(values, indent=2), encoding="utf-8")
    return values


def start_process(command: list[str], log: Path, *, directory: Path = ROOT, environment: dict | None = None) -> subprocess.Popen:
    with log.open("ab") as output:
        return subprocess.Popen(
            command, cwd=directory, env=environment, stdin=subprocess.DEVNULL, stdout=output,
            stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
        )


def get_admin(process: subprocess.Popen, port: int, datadir: Path, password: str):
    def try_connect():
        for candidate in (password, ""):
            try:
                connection = connect(host=HOST, port=port, user="root", password=candidate,
                                     autocommit=True, connection_timeout=1, read_timeout=3, write_timeout=3)
            except MySQLError:
                continue
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT @@datadir")
                    if Path(cursor.fetchone()[0]).resolve() != datadir.resolve():
                        raise RuntimeError("실행한 MySQL이 전용 시연 디렉터리를 사용하지 않습니다.")
                    if not candidate:
                        cursor.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s", (password,))
            except Exception:
                connection.close()
                raise
            return connection
        return None

    return wait_ready(process, try_connect, "전용 MySQL")


def prepare_database(binary: Path, folder: Path, port: int, settings: dict, admin) -> None:
    credentials = folder / "mysql-admin.cnf"
    credentials.write_text(
        "[client]\nprotocol=TCP\nhost=127.0.0.1\n"
        f"port={port}\nuser=root\npassword={settings['root_password']}\ndefault-character-set=utf8mb4\n",
        encoding="utf-8",
    )
    shell_env = os.environ | {"MYSQL_TEST_LOGIN_FILE": str(folder / "unused-login-file")}
    files = (DATABASE / "schema.sql", DATABASE / "seed.sql")
    for file in files:
        result = subprocess.run(
            [str(executable(binary, "mysql")), f"--defaults-file={credentials}"],
            input=file.read_bytes(), capture_output=True, env=shell_env, creationflags=NO_WINDOW,
        )
        if result.returncode:
            raise RuntimeError(f"{file.name} 적용 실패\n{result.stderr.decode('utf-8', errors='replace')}")
    with admin.cursor() as cursor:
        cursor.execute("CREATE USER IF NOT EXISTS 'repairlens_center_app'@'127.0.0.1' IDENTIFIED BY %s",
                       (settings["center_password"],))
        cursor.execute("CREATE USER IF NOT EXISTS 'repairlens_center_read'@'127.0.0.1' IDENTIFIED BY %s",
                       (settings["reader_password"],))
        for user in ("repairlens_center_app", "repairlens_center_read"):
            cursor.execute(f"GRANT SELECT ON repairlens_service_center.* TO '{user}'@'127.0.0.1'")
        for table in ("service_requests", "request_events", "repair_quotes", "demo_payments",
                      "repair_work", "part_usage", "replacement_recommendations"):
            cursor.execute(f"GRANT INSERT ON repairlens_service_center.{table} TO 'repairlens_center_app'@'127.0.0.1'")
        for table, columns in (
            ("service_requests", "technician_id, status"), ("repair_quotes", "part_id, part_quantity, part_unit_price, revision"),
            ("part_stock", "reserved, quantity"), ("replacement_recommendations", "model_id, reason"),
        ):
            cursor.execute(f"GRANT UPDATE ({columns}) ON repairlens_service_center.{table} TO 'repairlens_center_app'@'127.0.0.1'")


def accessible(url: str) -> bool:
    try:
        with urlopen(url, timeout=1) as response:
            return response.status == 200
    except (URLError, TimeoutError):
        return False


def terminate(process: subprocess.Popen | None) -> None:
    if process and process.poll() is None:
        process.terminate()
        process.wait(timeout=10)


def run(args, folder: Path):
    binary = mysql_bin()
    node = shutil.which("node")
    frontend = ROOT / "frontend"
    vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
    if not node or not vite.is_file():
        raise RuntimeError("Node.js와 프런트엔드 의존성을 먼저 준비해 주세요.")
    ready = folder / "url.txt"
    if ready.is_file() and accessible(ready.read_text(encoding="utf-8").strip()):
        raise RuntimeError("같은 이름의 수리센터 시연이 실행 중입니다.")
    free_ports((args.mysql_port, args.api_port, args.web_port))
    folder.mkdir(parents=True, exist_ok=True)
    output, datadir = folder / "dist", folder / "mysql-data"
    if output.resolve() != output or datadir.resolve() != datadir:
        raise RuntimeError("수리센터 전용 데이터와 빌드 경로를 확인해 주세요.")
    api_origin = f"http://{HOST}:{args.api_port}"
    web_origin = f"http://{HOST}:{args.web_port}"
    health = "/api/service-center/health"
    web_env = os.environ | {"SERVICE_CENTER_API_ORIGIN": api_origin, "SERVICE_CENTER_WEB_BASE": "/",
                             "VITE_SERVICE_CENTER_PUBLIC": "0"}
    with (folder / "build.log").open("wb") as log:
        build = subprocess.run([node, str(vite), "build", "--configLoader", "runner", "--outDir", str(output), "--emptyOutDir"],
                               cwd=frontend, env=web_env, stdout=log, stderr=subprocess.STDOUT,
                               creationflags=NO_WINDOW, timeout=120)
    if build.returncode:
        raise RuntimeError("화면 빌드에 실패했습니다. build.log를 확인해 주세요.")

    credentials = settings_for(folder)
    mysqld = str(executable(binary, "mysqld"))
    if not datadir.exists():
        init = subprocess.run([mysqld, "--no-defaults", "--initialize-insecure", f"--datadir={datadir}", "--console"],
                              capture_output=True, creationflags=NO_WINDOW, timeout=110)
        (folder / "mysql-init.log").write_bytes(init.stderr + init.stdout)
        if init.returncode:
            raise RuntimeError("전용 MySQL 초기화에 실패했습니다. mysql-init.log를 확인해 주세요.")
    stop = folder / "stop"
    stop.unlink(missing_ok=True)
    ready.unlink(missing_ok=True)
    server = start_process([mysqld, "--no-defaults", f"--datadir={datadir}", f"--bind-address={HOST}",
                            f"--port={args.mysql_port}", "--mysqlx=OFF", "--skip-log-bin", "--console"], folder / "mysql.log")
    api = web = admin = None
    try:
        admin = get_admin(server, args.mysql_port, datadir, credentials["root_password"])
        prepare_database(binary, folder, args.mysql_port, credentials, admin)
        api_env = os.environ | {
            "SERVICE_CENTER_PORT": str(args.mysql_port), "SERVICE_CENTER_WEB_PORT": str(args.web_port),
            "SERVICE_CENTER_DATABASE": "repairlens_service_center", "SERVICE_CENTER_USER": "repairlens_center_app",
            "SERVICE_CENTER_PUBLIC_HOST": "", "SERVICE_CENTER_PASSWORD": credentials["center_password"],
        }
        api = start_process([sys.executable, "-m", "uvicorn", "service_center:app", "--host", HOST, "--port", str(args.api_port)],
                            folder / "api.log", environment=api_env)
        wait_ready(api, lambda: accessible(api_origin + health), "수리센터 API")
        web = start_process([node, str(vite), "preview", "--configLoader", "runner", "--outDir", str(output),
                             "--host", HOST, "--port", str(args.web_port), "--strictPort"],
                            folder / "web.log", directory=frontend, environment=web_env)
        wait_ready(web, lambda: accessible(web_origin + health), "수리센터 웹")
        ready.write_text(web_origin + "/\n", encoding="utf-8")
        print(f"수리센터 시연  {web_origin}/", flush=True)
        while not stop.exists() and all(process.poll() is None for process in (server, api, web)):
            time.sleep(0.5)
        if not stop.exists():
            raise RuntimeError("실행 중 서비스가 종료됐습니다. 시연 폴더의 로그를 확인해 주세요.")
    finally:
        ready.unlink(missing_ok=True)
        for process in (web, api):
            with suppress(OSError, subprocess.TimeoutExpired):
                terminate(process)
        if admin:
            with closing(admin), suppress(MySQLError, subprocess.TimeoutExpired):
                with admin.cursor() as cursor:
                    cursor.execute("SHUTDOWN")
                server.wait(timeout=10)
        terminate(server)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", default="local")
    parser.add_argument("--mysql-port", type=int, default=3326)
    parser.add_argument("--api-port", type=int, default=8026)
    parser.add_argument("--web-port", type=int, default=5186)
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,23}", args.instance):
        parser.error("시연 이름은 영문 소문자, 숫자, 하이픈을 사용해 주세요.")
    folder = ROOT / ".runtime" / args.instance
    if folder.resolve() != folder:
        parser.error("수리센터 프로젝트 안의 실행 폴더만 사용할 수 있습니다.")
    if args.stop:
        if not (folder / "url.txt").is_file():
            parser.error("실행 중인 해당 수리센터 시연이 없습니다.")
        (folder / "stop").touch()
        return
    try:
        run(args, folder)
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, MySQLError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
