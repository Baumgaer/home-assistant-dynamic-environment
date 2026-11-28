#!/usr/bin/env bash
# Run a throwaway Home Assistant test instance with this integration.
#
# Uses the dev venv (.venv, pinned to the production HA version) and a
# scratch config dir under /tmp. Nothing here touches a real instance.
#
#   scripts/run_test_instance.sh          # http://localhost:8123
#   scripts/run_test_instance.sh clean    # stop and remove everything
#
# The generated configuration.yaml contains a mock house backend: three
# template lights backed by input_booleans, which scripts/smoke_test.py
# drives end-to-end. HA 2026 ignores yaml http ports (the server port
# lives in UI storage), so the instance listens on 8123.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="${DE_CONF_DIR:-/tmp/opencode/ha-test}"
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
    cat >"$CONF/configuration.yaml" <<'YAML'
http:
auth:
onboarding:
person:
sun:
demo:  # real (fake) cover/climate/vacuum backends for the smoke test
logger:
  logs:
    custom_components.dynamic_environment: debug

# mock house backend for scripts/smoke_test.py
input_boolean:
  tpl_lr_ceiling:
    name: lr_ceiling backend
  tpl_lr_floor_lamp:
    name: lr_floor_lamp backend
  tpl_kitchen_ceiling:
    name: kitchen_ceiling backend
input_number:
  tpl_kitchen_west_pos:
    name: kitchen_west backend
    min: 0
    max: 100
template:
  - cover:
      - name: kitchen_west_blind
        unique_id: tpl_kitchen_west_blind
        position: >-
          {{ states('input_number.tpl_kitchen_west_pos') | round(0) }}
        open_cover:
          action: input_number.set_value
          target:
            entity_id: input_number.tpl_kitchen_west_pos
          data:
            value: 0
        close_cover:
          action: input_number.set_value
          target:
            entity_id: input_number.tpl_kitchen_west_pos
          data:
            value: 100
        set_cover_position:
          action: input_number.set_value
          target:
            entity_id: input_number.tpl_kitchen_west_pos
          data:
            value: "{{ position }}"
  - light:
      - name: lr_ceiling
        unique_id: tpl_lr_ceiling
        state: "{{ is_state('input_boolean.tpl_lr_ceiling', 'on') }}"
        turn_on:
          action: input_boolean.turn_on
          target:
            entity_id: input_boolean.tpl_lr_ceiling
        turn_off:
          action: input_boolean.turn_off
          target:
            entity_id: input_boolean.tpl_lr_ceiling
      - name: lr_floor_lamp
        unique_id: tpl_lr_floor_lamp
        state: "{{ is_state('input_boolean.tpl_lr_floor_lamp', 'on') }}"
        turn_on:
          action: input_boolean.turn_on
          target:
            entity_id: input_boolean.tpl_lr_floor_lamp
        turn_off:
          action: input_boolean.turn_off
          target:
            entity_id: input_boolean.tpl_lr_floor_lamp
      - name: kitchen_ceiling
        unique_id: tpl_kitchen_ceiling
        state: "{{ is_state('input_boolean.tpl_kitchen_ceiling', 'on') }}"
        turn_on:
          action: input_boolean.turn_on
          target:
            entity_id: input_boolean.tpl_kitchen_ceiling
        turn_off:
          action: input_boolean.turn_off
          target:
            entity_id: input_boolean.tpl_kitchen_ceiling
YAML
fi

echo "starting HA (config: $CONF) — Ctrl-C stops it; then run scripts/smoke_test.py"
cd "$CONF"
exec "$HASS" --config "$CONF"
