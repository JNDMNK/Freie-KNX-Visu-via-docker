#!/bin/sh
# Proves that an image starts, stays healthy, runs without root and keeps its data.
set -eu

image="$1"
name="knx-visu-smoke-$$"
volume="$name-data"
port="${SMOKE_PORT:-18080}"
url="http://127.0.0.1:$port"

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then docker logs "$name" 2>&1 | tail -50 || true; fi
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker volume rm "$volume" >/dev/null 2>&1 || true
    exit "$status"
}
trap cleanup EXIT

start() {
    docker run -d --name "$name" -p "127.0.0.1:$port:9000" -e PORT=9000 \
        -v "$volume:/data" "$image" >/dev/null
    for _ in $(seq 60); do
        if curl -fs "$url/api/health" >/dev/null 2>&1; then return 0; fi
        sleep 0.5
    done
    echo "not healthy in time" >&2
    return 1
}

expect() {
    if [ "$2" != "$3" ]; then
        echo "FAILED: $1: expected '$3', got '$2'" >&2
        exit 1
    fi
    echo "ok: $1"
}

start
expect "runs as PUID:PGID" "$(docker exec "$name" sh -c 'stat -c %u:%g /proc/1')" "99:100"
expect "holds no capabilities" \
    "$(docker exec "$name" sh -c 'grep CapEff /proc/1/status | tr -d "[:space:]"')" \
    "CapEff:0000000000000000"
expect "serves the app" "$(curl -fs "$url/" | grep -c '<title>KNX-Visu</title>')" "1"
expect "serves the panel test" "$(curl -fs "$url/panel/test" | grep -c '<title>')" "1"
expect "knows public certificates" "$(docker exec "$name" sh -c 'ls /etc/ssl/certs/ca-certificates.crt')" \
    "/etc/ssl/certs/ca-certificates.crt"
expect "healthcheck passes" \
    "$(docker inspect -f '{{json .Config.Healthcheck.Test}}' "$name" | grep -c CMD)" "1"
docker exec "$name" python -c "import os, urllib.request as r; r.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/api/health')"

setup='{"username":"smoke","password":"smoke test password"}'
expect "creates the admin" "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$url/api/setup" \
    -H 'X-KNX-Visu: 1' -H 'Content-Type: application/json' -d "$setup")" "201"

# Exit code 4 means that the program runs and refuses a file that is no project.
expect "runs the project importer" "$(docker exec "$name" sh -c \
    'cd /opt/knx-visu/importer; .venv/bin/python -I knx_project_export.py LICENSE </dev/null; echo $?')" "4"

begin=$(date +%s)
docker stop -t 10 "$name" >/dev/null
expect "stops cleanly" "$(docker inspect -f '{{.State.ExitCode}}' "$name")" "0"
echo "ok: stopped after $(($(date +%s) - begin)) s"

docker rm "$name" >/dev/null
start
expect "keeps data in a new container" \
    "$(curl -fs "$url/api/session" | grep -c '"setup_required":false')" "1"
