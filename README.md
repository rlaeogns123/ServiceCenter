# 수리센터 시연

고객 문의, 기사 배정과 방문, 견적, 모의 결제, 부품 사용 및 대체 모델 추천을 시연하는 독립 운영계 프로젝트입니다. 화면은 React와 TypeScript, API는 FastAPI, 접수와 부품 재고는 MySQL로 구현했습니다. 제품, 견적 금액, 방문 구역과 선반 코드는 가상 시연 정보입니다.

[**수리센터 사이트 열기**](https://repairlens.eastasia.cloudapp.azure.com/service-center/)

## 학교에서 시연

사이트를 연 뒤 같은 브라우저 탭에서 상단의 역할을 바꿉니다. 접수와 집계는 브라우저별로 저장되므로 처음 여는 브라우저에서는 새 접수부터 시작합니다.

1. **고객 A**에서 **세탁기 · RL-WASH-100**, **동부 시연 구역**, 배수 불량 증상을 고르고 **문의 접수**를 누릅니다.
2. **센터 담당자**의 **수리 접수 대장**에서 새 접수를 열고 **기사 A**를 배정합니다.
3. **기사 A**의 **배정된 작업**에서 같은 접수를 열어 부품 위치를 확인합니다. **센터 출발 등록**, **고객 구역 도착 등록**을 누르고 진단 결과를 선택해 **수리 가능으로 기록**을 누릅니다.
4. 센터에서 **배수 호스** 한 개를 선택해 **견적 보내기**를 누릅니다. 고객 상세의 **모의 결제하기** 버튼으로 시연 결제를 기록합니다.
5. 기사 화면에서 조치 내용과 **배수 호스 사용 수량** 한 개를 입력해 **부품 사용 등록 및 수리 완료**를 누릅니다. 센터에서 **누적 부품 사용**, **부품 재고와 선반 위치**, **최근 처리 기록**을 확인합니다.

## 로컬에서 실행

Python, Node.js, pnpm, MySQL Server 8.4가 준비된 Windows에서 이 폴더를 PowerShell로 엽니다.

```powershell
py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
pnpm --dir frontend install --frozen-lockfile
& .\.venv\Scripts\python.exe run_demo.py
```

[로컬 수리센터](http://127.0.0.1:5186/)에서 열립니다. 프로젝트의 `.runtime/local/` 안에 전용 MySQL 데이터와 로그를 저장합니다. 기존에 설치된 MySQL 프로그램을 사용해 이 시연 전용 서버를 포트 3326에서 시작합니다.

종료는 `& .\.venv\Scripts\python.exe run_demo.py --stop`을 실행합니다. 종료 후 같은 명령으로 시작하면 이전 기록이 복원됩니다. 새 기록으로 시작하려면 인스턴스 이름을 `--instance classroom`처럼 지정합니다.

## DB와 배포

Workbench에서는 `127.0.0.1:3326`에 `repairlens_center_read` 계정으로 접속합니다. 연결에 사용할 읽기 전용 비밀번호는 로컬 `.runtime/local/settings.json`의 `reader_password`입니다. [스키마](database/schema.sql) · [센터 조회 SQL](database/inspect.sql)

공개 시연은 기존 학생용 Azure VM 안에서 별도 FastAPI 서비스 `service-center-api`와 독립 빌드로 실행합니다. 수리센터 전용 MySQL과 브라우저 쿠키를 사용합니다. 분리 작업의 배포 스크립트는 기존 HTTPS 주소에 수리센터 경로를 연결하고 서비스를 시작합니다. [운영 전환 스크립트](deploy/split_azure.sh) · [공개 기능 검증 스크립트](deploy/verify_public.py)
