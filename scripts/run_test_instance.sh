#!/usr/bin/env bash
# Run a throwaway Home Assistant test instance with this integration.
#
# Uses the dev venv (.venv, pinned to the production HA version) and a
# scratch config dir under /tmp. Nothing here touches a real instance.
#
#   scripts/run_test_instance.sh          # http://localhost:8124
#   scripts/run_test_instance.sh clean    # stop and remove everything
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="${DE_CONF_DIR:-/tmp/opencode/ha-test}"
PORT="${DE_TEST_PORT:-8124}"
HASS="$REPO/.venv/bin/hass"

case "${1:-run}" in
clean)
    pkill -f "[b]in/hass --config $CONF" 2>/dev/null || true
    sleep 1
    rm -rf "$CONF"
    echo "removed $CONF"
    exit 0
    ;;
esac

[[ -x "$HASS" ]] || { echo "missing $HASS — run the uv sync steps from CONTRIBUTING.md"; exit 1; }

mkdir -p "$CONF/custom_components"
ln -sfn "$REPO/custom_components/dynamic_environment" \
        "$CONF/custom_components/dynamic_environment"

if [[ ! -f "$CONF/configuration.yaml" ]]; then
    # deliberately minimal: `config:` pulls in camera/ffmpeg which is
    # unavailable in this WSL and stalls first startup
    printf 'http:\n  port: %s\nauth:\nonboarding:\nperson:\nsun:\n' \
        "$PORT" >"$CONF/configuration.yaml"
fi

echo "starting HA on http://localhost:$PORT (config: $CONF) — Ctrl-C stops it"
cd "$CONF"
exec "$HASS" --config "$CONF"
