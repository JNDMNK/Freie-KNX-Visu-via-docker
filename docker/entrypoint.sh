#!/bin/sh
# Starts as root only to hand /data to PUID:PGID, then drops all privileges for good.
# Also installed as `knx-visu`, so console commands run as the same user.
set -eu

umask 077

if [ "$(basename "$0")" = "knx-visu" ]; then
    set -- python -m app.cli "$@"
    cd /opt/knx-visu/backend
elif [ "$#" -eq 0 ]; then
    # One process: it owns the single bus connection and the live state.
    set -- uvicorn --factory app.main:create_app \
        --host 0.0.0.0 --port "$PORT" \
        --no-proxy-headers --no-server-header --no-access-log \
        --ws-max-size 65536 --timeout-graceful-shutdown 8
fi

if [ "$(id -u)" -eq 0 ]; then
    if [ "$PUID" -eq 0 ]; then
        echo "PUID=0 is not allowed: the app must not run as root." >&2
        exit 1
    fi
    mkdir -p "$KNXVISU_DATA_DIR"
    if [ "$(stat -c %u:%g "$KNXVISU_DATA_DIR")" != "$PUID:$PGID" ]; then
        chown -R "$PUID:$PGID" "$KNXVISU_DATA_DIR"
    fi
    exec setpriv --reuid "$PUID" --regid "$PGID" --clear-groups \
        --inh-caps=-all --bounding-set=-all --no-new-privs "$@"
fi
exec "$@"
