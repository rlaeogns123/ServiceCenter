#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
trap 'printf "Service center deployment failed at line %s.\n" "$LINENO" >&2' ERR

if [[ $# -ne 2 || $EUID -ne 0 ]]; then
    echo 'Usage as root: split_azure.sh AZURE_DNS_NAME SERVICE_CENTER_REVISION' >&2
    exit 2
fi
site=$1
revision=$2
[[ $site =~ ^[a-z0-9][a-z0-9-]*\.[a-z0-9]+\.cloudapp\.azure\.com$ && $revision =~ ^[0-9a-f]{40}$ ]]

source_root=$(cd "$(dirname "$0")/.." && pwd -P)
base=/srv/service-center
release="$base/releases/$revision"
old_combined=/srv/repairlens-releases/a15bd26583bf78f9bb8a0cf26110e69af8d2ca03
analytics=/srv/repairlens-releases/31af641ffe2fe702ce7e0a108145cfd8c281e0a7
site_file=/etc/nginx/sites-available/repairlens
analytics_override=/etc/systemd/system/repairlens-api.service.d/zz-workflow-demo.conf
center_unit=/etc/systemd/system/service-center-api.service
center_snippet=/etc/nginx/snippets/service-center-public.conf
old_env=/etc/repairlens/service-center-public.env
center_env=/etc/service-center/production.env

exec 9>/run/lock/repairlens-website-release.lock
flock -n 9
test "$(systemctl show repairlens-api -p WorkingDirectory --value)" = "$old_combined"
test "$(systemctl is-active repairlens-api)" = active
test -r "$analytics/frontend/dist/index.html"
test -f "$analytics_override"
test ! -e "$center_unit"
test ! -e "$center_snippet"
test ! -e "$base/current"
test ! -L "$base/current"
grep -Fxq "REPAIRLENS_CENTER_PUBLIC_HOST=$site" "$old_env"
grep -Fxq 'REPAIRLENS_CENTER_DATABASE=repairlens_service_center_public' "$old_env"

install -d -m 0755 "$base/releases"
work=$(mktemp -d "$base/.stage.XXXXXXXX")
center_changed=0
analytics_changed=0
verified=0
cleanup() {
    local status=$?
    trap - EXIT
    if (( ! verified )); then
        set +e
        if (( analytics_changed )); then
            cp -p "$work/old.nginx" "$site_file"
            cp -p "$work/old.service" "$analytics_override"
            systemctl daemon-reload
            systemctl restart repairlens-api
            nginx -t && systemctl reload nginx
        fi
        if (( center_changed )); then
            systemctl disable --now service-center-api >/dev/null 2>&1
            rm -f -- "$center_unit" "$center_snippet" "$base/current"
            systemctl daemon-reload
        fi
        echo 'Kept or restored the combined website.' >&2
    fi
    [[ $work == "$base"/.stage.* ]] && rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ ! -f $release/frontend/dist/index.html ]]; then
    install -d -m 0755 "$work/release"
    cp -a "$source_root/." "$work/release/"
    export PATH=/opt/repairlens-node/bin:$PATH CI=true NODE_OPTIONS=--max-old-space-size=320
    frontend="$work/release/frontend"
    if ! pnpm --dir "$frontend" install --frozen-lockfile --prefer-offline > "$work/install.log" 2>&1; then
        tail -n 8 "$work/install.log" >&2
        exit 1
    fi
    if ! (cd "$frontend" && VITE_SERVICE_CENTER_PUBLIC=1 SERVICE_CENTER_WEB_BASE=/service-center/ \
        nice -n 10 node node_modules/vite/bin/vite.js build --configLoader runner) > "$work/build.log" 2>&1; then
        tail -n 10 "$work/build.log" >&2
        exit 1
    fi
    grep -q '/service-center/assets/' "$frontend/dist/index.html"
    rm -rf -- "$frontend/node_modules"
    mv -T "$work/release" "$release"
fi
chmod 0755 "$release"
runuser -u www-data -- test -r "$release/frontend/dist/index.html"
runuser -u repairlens -- test -r "$release/service_center.py"

if [[ ! -x $base/venv/bin/python ]]; then
    python3 -m venv "$base/venv"
fi
if ! "$base/venv/bin/python" -m pip install --disable-pip-version-check -r "$release/requirements.txt" > "$work/pip.log" 2>&1; then
    tail -n 8 "$work/pip.log" >&2
    exit 1
fi
install -d -m 0700 /etc/service-center
sed 's/^REPAIRLENS_CENTER_/SERVICE_CENTER_/' "$old_env" > "$work/center.env"
install -m 0600 "$work/center.env" "$center_env"
grep -Fxq "SERVICE_CENTER_PUBLIC_HOST=$site" "$center_env"
grep -Fxq 'SERVICE_CENTER_DATABASE=repairlens_service_center_public' "$center_env"

cat > "$work/center.service" <<'UNIT'
[Unit]
Description=Independent service center demo API
After=network.target mysql.service
Requires=mysql.service

[Service]
User=repairlens
WorkingDirectory=/srv/service-center/current
EnvironmentFile=/etc/service-center/production.env
ExecStart=/srv/service-center/venv/bin/python -m uvicorn service_center:app --host 127.0.0.1 --port 8001 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
UNIT
cat > "$work/center.nginx" <<'NGINX'
    location = /service-center {
        return 308 /service-center/;
    }
    location ^~ /service-center/assets/ {
        alias /srv/service-center/current/frontend/dist/assets/;
        expires 7d;
    }
    location ^~ /service-center/ {
        alias /srv/service-center/current/frontend/dist/;
        index index.html;
        expires -1;
    }
    location ^~ /api/service-center/ {
        limit_req zone=repairlens_api burst=20 nodelay;
        limit_req_status 429;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_connect_timeout 3s;
        proxy_read_timeout 20s;
        proxy_pass http://127.0.0.1:8001;
    }
NGINX

center_changed=1
ln -s "$release" "$base/current"
install -m 0644 "$work/center.service" "$center_unit"
install -m 0644 "$work/center.nginx" "$center_snippet"
systemctl daemon-reload
systemctl enable --now service-center-api > /dev/null
curl -fsS --retry 7 --retry-all-errors --retry-delay 1 --max-time 7 -H "Host: $site" \
    -H 'X-Forwarded-Proto: https' http://127.0.0.1:8001/api/service-center/health > "$work/center-health.json"
python3 -c 'import json,sys; assert json.load(open(sys.argv[1])) == {"service": "service-center", "database": "repairlens_service_center_public"}' \
    "$work/center-health.json"

cp -p "$site_file" "$work/old.nginx"
cp -p "$analytics_override" "$work/old.service"
sed -E "s@^([[:space:]]*)root /srv/repairlens[^;]*/frontend/dist;@\1root $analytics/frontend/dist;@" \
    "$work/old.nginx" | sed '/^[[:space:]]*location \/api\/ {/i\    include /etc/nginx/snippets/service-center-public.conf;' > "$work/next.nginx"
grep -Fq "root $analytics/frontend/dist;" "$work/next.nginx"
test "$(grep -Fc 'include /etc/nginx/snippets/service-center-public.conf;' "$work/next.nginx")" = 1
awk -v analytics="$analytics" -v removed="EnvironmentFile=$old_env" '
    $0 == removed { next }
    /^WorkingDirectory=/ { print "WorkingDirectory=" analytics; next }
    { print }
' "$work/old.service" > "$work/next.service"
grep -Fxq "WorkingDirectory=$analytics" "$work/next.service"
grep -Fxq 'EnvironmentFile=/etc/repairlens/workflow-public.env' "$work/next.service"
if grep -Fq "$old_env" "$work/next.service"; then exit 1; fi

analytics_changed=1
install -m 0644 "$work/next.service" "$analytics_override"
install -m 0644 "$work/next.nginx" "$site_file"
nginx -t
systemctl daemon-reload
systemctl restart repairlens-api
systemctl reload nginx
curl -fsS --retry 7 --retry-all-errors --retry-delay 1 --max-time 7 http://127.0.0.1:8000/api/health > /dev/null

web=(curl -fsS --max-time 12 --resolve "$site:443:127.0.0.1")
"${web[@]}" "https://$site/service-center/" > "$work/page"
grep -q '/service-center/assets/' "$work/page"
"${web[@]}" "https://$site/api/service-center/health"
"${web[@]}" "https://$site/api/operations/workflow/profiles" | python3 -c \
    'import json,sys; assert len(json.load(sys.stdin)) == 5; print("WORKFLOW_PROFILES=5")'
"${web[@]}" "https://$site/api/summary" | python3 -c \
    'import json,sys; count=json.load(sys.stdin)["outcomes"]["total"]; assert count > 0; print(f"ANALYTICS_RECORDS={count}")'
test "$(systemctl is-active service-center-api)" = active
test "$(systemctl is-enabled service-center-api)" = enabled
verified=1
printf 'SERVICE_CENTER_REVISION=%s\n' "$revision"
