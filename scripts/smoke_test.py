#!/usr/bin/env python3
"""End-to-end smoke test against a running local test instance.

Drives the integration the way a user would, over REST/WebSocket only:
onboards (first run), creates areas, confirms the single config-flow step
(D-2026-83), configures the house through the editor API, checks that all
entities appear, calls every service, imports a configured
house and verifies the lighting behavior end to end (presence → light
on, empty room → light off, override lifecycle).

Preconditions: ``scripts/run_test_instance.sh`` is up and HA is serving.

    .venv/bin/python scripts/smoke_test.py

Environment:
    DE_SMOKE_BASE   base URL (default http://localhost:8123)
    DE_CONF_DIR     config dir of the test instance (import drop area,
                    token cache; default /tmp/opencode/ha-test)

Re-runnable: token is cached, an existing config entry just skips the
flow-creation part. Exit code 0 means green.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("DE_SMOKE_BASE", "http://localhost:8123")
CONF = Path(os.environ.get("DE_CONF_DIR", "/tmp/opencode/ha-test"))
TOKEN_FILE = CONF / ".smoke_token"
WS_BASE = BASE.replace("http://", "ws://").replace("https://", "wss://")

# IndieAuth in HA 2026: the client id must be a URL on the same host
CLIENT_ID = f"{BASE}/smoke"
REDIRECT_URI = f"{BASE}/callback"

TOKEN: str | None = None


def req(
    method: str,
    path: str,
    body: object = None,
    *,
    expect_json: bool = True,
    form: bool = False,
) -> tuple[int, object]:
    url = BASE + path
    if form:
        assert isinstance(body, dict)
        data: bytes | None = urllib.parse.urlencode(body).encode()
    else:
        data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method)
    r.add_header(
        "Content-Type",
        "application/x-www-form-urlencoded" if form else "application/json",
    )
    if TOKEN:
        r.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if expect_json and raw else None)
    except urllib.error.HTTPError as err:
        raw = err.read()
        if err.code == 401 and not getattr(req, "_retrying", False):
            # long-lived tokens occasionally go stale after instance
            # restarts — one transparent re-login, then retry
            req._retrying = True
            try:
                force_relogin()
                return req(method, path, body, expect_json=expect_json, form=form)
            finally:
                req._retrying = False
        try:
            return err.code, json.loads(raw)
        except Exception:
            return err.code, raw.decode(errors="replace")


def ws(commands: list[dict]) -> list[dict]:
    """Send WebSocket commands sequentially, return their responses."""
    import aiohttp

    async def _run() -> list[dict]:
        async with (
            aiohttp.ClientSession() as session,
            session.ws_connect(f"{WS_BASE}/api/websocket") as sock,
        ):
            msg = await sock.receive_json()
            assert msg["type"] == "auth_required", msg
            await sock.send_json({"type": "auth", "access_token": TOKEN})
            msg = await sock.receive_json()
            assert msg["type"] == "auth_ok", msg
            results = []
            for i, cmd in enumerate(commands, 1):
                await sock.send_json({"id": i, **cmd})
                while True:
                    resp = await sock.receive_json()
                    if resp.get("id") == i:
                        results.append(resp)
                        break
            return results

    return asyncio.run(_run())


def login_flow() -> str:
    """Username/password via the 2026 login flow + IndieAuth token grant."""
    status, out = req(
        "POST",
        "/auth/login_flow",
        {
            "client_id": CLIENT_ID,
            "handler": ["homeassistant", None],
            "redirect_uri": REDIRECT_URI,
        },
    )
    assert status == 200, (status, out)
    status, out = req(
        "POST",
        f"/auth/login_flow/{out['flow_id']}",
        {
            "client_id": CLIENT_ID,
            "username": "smoke",
            "password": "smoketest123",
        },
    )
    # the flow finishes with type create_entry, result = auth code
    assert out.get("type") == "create_entry", out
    status, out = req(
        "POST",
        "/auth/token",
        {
            "grant_type": "authorization_code",
            "code": out["result"],
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
        },
        form=True,
    )
    assert status == 200, (status, out)
    return out["access_token"]


def force_relogin() -> None:
    """Drop the cached token and run the login flow again."""
    global TOKEN
    TOKEN_FILE.unlink(missing_ok=True)
    TOKEN = login_flow()
    TOKEN_FILE.write_text(TOKEN, "utf-8")
    print("re-logged in, token refreshed")


def onboard_and_login() -> None:
    global TOKEN
    TOKEN = TOKEN_FILE.read_text("utf-8").strip() if TOKEN_FILE.exists() else None
    if TOKEN:
        status, _ = req("GET", "/api/config")
        if status == 200:
            print("cached token ok")
            return
    status, onboard = req("GET", "/api/onboarding")
    if (
        status == 200
        and onboard
        and any(s["step"] == "user" and not s.get("done") for s in onboard)
    ):
        status, out = req(
            "POST",
            "/api/onboarding/users",
            {
                "client_id": CLIENT_ID,
                "name": "Smoke",
                "username": "smoke",
                "password": "smoketest123",
                "language": "de",
            },
        )
        assert status in (200, 201), (status, out)
        status, out = req(
            "POST",
            "/auth/token",
            {
                "grant_type": "authorization_code",
                "code": out["auth_code"],
                "client_id": CLIENT_ID,
                "redirect_uri": REDIRECT_URI,
            },
            form=True,
        )
        assert status == 200, (status, out)
        TOKEN = out["access_token"]
        print("onboarded, token ok")
    else:
        TOKEN = login_flow()
        print("logged in, token ok")
    TOKEN_FILE.write_text(TOKEN, "utf-8")


def create_mock_house() -> None:
    """Areas via WebSocket (no REST for the area registry), states via REST."""
    listed = ws([{"type": "config/area_registry/list"}])[0]
    for area in listed.get("result", []):
        ws(
            [
                {
                    "type": "config/area_registry/delete",
                    "area_id": area.get("id") or area["area_id"],
                }
            ]
        )
    for name in ("Living room", "Kitchen", "Hallway"):
        res = ws([{"type": "config/area_registry/create", "name": name}])[0]
        assert res.get("success"), (name, res)

    states: dict[str, tuple[str, dict]] = {
        "binary_sensor.presence_lr": ("on", {"device_class": "occupancy"}),
        "sensor.lux_lr": (
            "30",
            {"device_class": "illuminance", "unit_of_measurement": "lx"},
        ),
        "binary_sensor.door_hallway_kitchen": ("on", {}),
        "binary_sensor.door_hallway_lr": ("on", {}),
        "binary_sensor.kitchen_motion": ("off", {"device_class": "motion"}),
        "sensor.lux_kitchen": (
            "30000",
            {"device_class": "illuminance", "unit_of_measurement": "lx"},
        ),
        "cover.kitchen_blind": ("open", {}),
        "binary_sensor.kitchen_window": ("off", {"device_class": "window"}),
        "climate.lr_thermostat": (
            "heat",
            {"temperature": 21.0, "current_temperature": 20.2},
        ),
    }
    for eid, (state, attrs) in states.items():
        req("POST", f"/api/states/{eid}", {"state": state, "attributes": attrs})
    print("mock house created")


def run_config_flow() -> None:
    """The flow is a single confirmation since D-2026-83 — confirm, done."""
    status, out = req(
        "POST", "/api/config/config_entries/flow", {"handler": "dynamic_environment"}
    )
    assert status == 200, (status, out)
    if out.get("type") == "abort":
        print("flow: entry already configured — skipping creation")
        return
    assert out.get("step_id") == "user", out
    status, out = req("POST", f"/api/config/config_entries/flow/{out['flow_id']}", {})
    assert status == 200 and out.get("type") == "create_entry", (status, out)
    print("entry created:", out["result"])


def configure_house() -> None:
    """Switch the three rooms on the way the editor panel does (D-2026-83).

    The wizard steps are gone; the editor's ``/config`` API is the only
    way a house takes shape — the smoke test walks exactly that path:
    GET the normalised tree, enable rooms with the discovery proposals
    the view itself offers, add the kitchen's west window and the two
    passages, POST it back through ``parse``.
    """
    base = "/api/dynamic_environment_editor"
    view = None
    deadline = time.time() + 60
    while time.time() < deadline:
        status, out = req("GET", f"{base}/config")
        if status == 200:
            view = out
            break
        time.sleep(1)
    assert view is not None, "editor API never answered with a config"

    meta = view["meta"]
    proposals = view.get("proposals", {})
    cfg = view["config"]
    plan = [
        ("living_room", "inhabited", True),
        ("kitchen", "mixed", False),
        ("hallway", "transit", False),
    ]
    for area_id, cls, heating in plan:
        domains = {
            d: d in ("lighting", "notifications", "shading")
            or (d == "heating" and heating)
            for d in meta["domains"]
        }
        roles = {r: list(v) for r, v in (proposals.get(area_id) or {}).items() if v}
        membership = sorted({e for v in roles.values() for e in v})
        bounds = {
            name: spec["default"]
            for name, spec in meta["bounds"].items()
            if domains.get(spec["domain"])
        }
        cfg["areas"][area_id] = {
            "class": cls,
            "domains": domains,
            "membership": membership,
            "roles": roles,
            "bounds": bounds,
        }
    # the west window of the auto-shading check (D-2026-20 defaults:
    # shading + night rest on)
    kitchen = cfg["areas"]["kitchen"]
    kitchen["windows"] = [
        {
            "id": "kitchen_west",
            "cover": "cover.kitchen_west_blind",
            "azimuth": 270,
            "sector": 90,
        }
    ]
    kitchen["membership"] = sorted({*kitchen["membership"], "cover.kitchen_west_blind"})
    cfg["graph"]["edges"] = [
        {
            "sensor": "binary_sensor.door_hallway_kitchen",
            "between": ["hallway", "kitchen"],
        },
        {
            "sensor": "binary_sensor.door_hallway_lr",
            "between": ["hallway", "living_room"],
        },
    ]
    status, out = req("POST", f"{base}/config", cfg)
    assert status == 200, (status, out)
    print("house configured through the editor api")


def check_entities() -> None:
    must = [
        "select.dynamic_environment_house_mode",
        "select.dynamic_environment_living_room_mode",
        "select.dynamic_environment_hallway_mode",
        "number.dynamic_environment_living_room_lux_min",
        "switch.dynamic_environment_living_room_lighting",
        "binary_sensor.dynamic_environment_living_room_occupied",
        "sensor.dynamic_environment_living_room_lux",
    ]
    # platform entities appear shortly after the entry loads — poll instead
    # of racing the event loop (the editor panel registration can add a beat)
    deadline = time.time() + 60
    while True:
        status, all_states = req("GET", "/api/states")
        assert status == 200, status
        ids = {s["entity_id"] for s in all_states}
        missing = [m for m in must if m not in ids]
        if not missing or time.time() > deadline:
            break
        time.sleep(2)
    de = sorted(e for e in ids if "dynamic_environment" in e)
    print(f"{len(de)} dynamic_environment entities")
    assert not missing, f"missing: {missing}"


def check_services() -> None:
    status, out = req("POST", "/api/services/dynamic_environment/recompute", {})
    print("recompute:", status, out)
    assert status == 200
    status, _ = req("POST", "/api/services/dynamic_environment/export", {})
    print("export:", status)
    assert status == 200
    status, _ = req(
        "POST",
        "/api/services/dynamic_environment/notify",
        {"message": "Smoke-Test", "urgency": "info"},
    )
    print("notify:", status)
    assert status == 200
    status, _ = req(
        "POST",
        "/api/services/dynamic_environment/set_override",
        {"area": "living_room", "minutes": 5},
    )
    print("set_override:", status)
    assert status == 200
    time.sleep(4)  # let the debounced tick run
    status, all_states = req("GET", "/api/states")
    flag = next(
        s
        for s in all_states
        if s["entity_id"]
        == "binary_sensor.dynamic_environment_living_room_manual_override"
    )
    assert flag["state"] == "on", flag


IMPORTED_CONFIG = {
    "version": 1,
    "global": {
        "persons": [{"person": "person.rene", "wake_time": "06:30", "bed_sides": []}]
    },
    "areas": {
        "living_room": {
            "class": "inhabited",
            "domains": {"lighting": True},
            "membership": [
                "light.lr_ceiling",
                "light.lr_floor_lamp",
                "binary_sensor.presence_lr",
                "sensor.lux_lr",
            ],
            "roles": {
                "main_light": ["light.lr_ceiling", "light.lr_floor_lamp"],
                "presence": ["binary_sensor.presence_lr"],
                "illuminance": ["sensor.lux_lr"],
            },
        },
        "kitchen": {
            "class": "mixed",
            "domains": {"lighting": True},
            "membership": [
                "light.kitchen_ceiling",
                "binary_sensor.kitchen_motion",
                "sensor.lux_kitchen",
            ],
            "roles": {
                "main_light": ["light.kitchen_ceiling"],
                "presence": ["binary_sensor.kitchen_motion"],
                "illuminance": ["sensor.lux_kitchen"],
            },
        },
        "hallway": {
            "class": "transit",
            "domains": {"lighting": True},
            "membership": ["binary_sensor.hallway_motion"],
            "roles": {"presence": ["binary_sensor.hallway_motion"]},
        },
    },
    "graph": {
        "edges": [
            {
                "sensor": "binary_sensor.door_hallway_kitchen",
                "between": ["hallway", "kitchen"],
            },
            {
                "sensor": "binary_sensor.door_hallway_lr",
                "between": ["hallway", "living_room"],
            },
        ]
    },
}


def import_full_config() -> None:
    import yaml

    drop = CONF / "dynamic_environment"
    drop.mkdir(parents=True, exist_ok=True)
    (drop / "smoke_import.yaml").write_text(
        yaml.safe_dump(
            {"exported": "smoke", "configuration": IMPORTED_CONFIG},
            allow_unicode=True,
        ),
        "utf-8",
    )
    status, out = req(
        "POST",
        "/api/services/dynamic_environment/import",
        {"file": "smoke_import.yaml"},
    )
    print("import:", status)
    assert status == 200, (status, out)
    time.sleep(4)


def light_state(entity_id: str) -> dict:
    status, out = req("GET", f"/api/states/{entity_id}")
    assert status == 200, (status, out)
    return out


def check_lighting_behavior() -> None:
    req("POST", "/api/states/person.rene", {"state": "home"})  # house → Auto
    time.sleep(1)
    # empty the room first: that ends the set_override window (legacy
    # parity — an empty room is a fresh start)
    req("POST", "/api/states/binary_sensor.presence_lr", {"state": "off"})
    time.sleep(4)
    assert light_state("light.lr_ceiling")["state"] == "off", "empty room must be dark"

    req("POST", "/api/states/binary_sensor.presence_lr", {"state": "on"})
    time.sleep(4)
    state = light_state("light.lr_ceiling")
    print("lr_ceiling after presence:", state["state"])
    assert state["state"] == "on", state

    req("POST", "/api/states/binary_sensor.presence_lr", {"state": "off"})
    time.sleep(4)
    state = light_state("light.lr_ceiling")
    print("lr_ceiling after leaving:", state["state"])
    assert state["state"] == "off", state


def check_user_ruleset() -> None:
    """A user ruleset must override the controller behaviour after reload."""
    import yaml

    drop = CONF / "dynamic_environment" / "rulesets-user"
    drop.mkdir(parents=True, exist_ok=True)
    rule_file = drop / "smoke_keep_dark.yaml"
    rule_file.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "smoke_keep_dark",
                    "domain": "lighting",
                    "scope": "area",
                    "when": {"area.class": "inhabited", "area.occupied": True},
                    "then": {"on": False, "reason": "smoke"},
                }
            ],
            allow_unicode=True,
        ),
        "utf-8",
    )
    try:
        status, out = req("POST", "/api/services/dynamic_environment/reload", {})
        print("reload (with user ruleset):", status, out)
        assert status == 200 and not out, (status, out)  # out = list of errors
        req("POST", "/api/states/binary_sensor.presence_lr", {"state": "on"})
        time.sleep(4)
        state = light_state("light.lr_ceiling")
        print("lr_ceiling under user rule:", state["state"])
        assert state["state"] == "off", f"user rule must win: {state}"
    finally:
        rule_file.unlink(missing_ok=True)
        status, out = req("POST", "/api/services/dynamic_environment/reload", {})
        assert status == 200 and not out, (status, out)
    req("POST", "/api/services/dynamic_environment/recompute", {})
    time.sleep(4)
    state = light_state("light.lr_ceiling")
    print("lr_ceiling after removing rule:", state["state"])
    assert state["state"] == "on", f"auto path must resume: {state}"
    req("POST", "/api/states/binary_sensor.presence_lr", {"state": "off"})
    time.sleep(3)


def mutate_live_config(mutator) -> None:
    """Export the live config, apply ``mutator(configuration)``, re-import."""
    import glob

    import yaml

    status, _ = req("POST", "/api/services/dynamic_environment/export", {})
    assert status == 200
    time.sleep(1)
    exports = sorted(glob.glob(str(CONF / "dynamic_environment" / "export_*.yaml")))
    assert exports, "export service produced no file"
    payload = yaml.safe_load(Path(exports[-1]).read_text("utf-8"))
    mutator(payload["configuration"])
    target = CONF / "dynamic_environment" / "smoke_mutated.yaml"
    target.write_text(yaml.safe_dump(payload, allow_unicode=True), "utf-8")
    status, out = req(
        "POST",
        "/api/services/dynamic_environment/import",
        {"file": "smoke_mutated.yaml"},
    )
    assert status == 200, (status, out)
    time.sleep(4)


def wait_state(entity_id: str, done, timeout: float = 20) -> str | None:
    deadline = time.time() + timeout
    state = None
    while time.time() < deadline:
        _, s = req("GET", f"/api/states/{entity_id}")
        state = s["state"]
        if done(state):
            return state
        time.sleep(2)
    return state


def check_override_window() -> None:
    """A set_override window must freeze the automation and release it.

    The room is lit (occupied + dark). While the window is open the lux
    fact is raised above ``lux_max`` — the automatic path would switch
    off, but must not. After the window lapses the same facts make the
    room go dark by itself. (A "human" backend switch would re-open the
    window — that is correct behavior and therefore not used here.)
    """
    req("POST", "/api/states/person.rene", {"state": "home"})
    req("POST", "/api/states/sensor.lux_lr", {"state": "10"})
    req("POST", "/api/states/binary_sensor.presence_lr", {"state": "on"})
    time.sleep(5)
    assert light_state("light.lr_ceiling")["state"] == "on", "auto lights the room"

    status, _ = req(
        "POST",
        "/api/services/dynamic_environment/set_override",
        {"area": "living_room", "minutes": 0.5},
    )
    assert status == 200
    req("POST", "/api/states/sensor.lux_lr", {"state": "500"})  # >= lux_max
    time.sleep(3)
    req("POST", "/api/services/dynamic_environment/recompute", {})
    time.sleep(3)
    state = light_state("light.lr_ceiling")["state"]
    print("lr_ceiling during override window:", state)
    assert state == "on", "the window must freeze the automation"

    time.sleep(35)  # window lapses (0.5 min); lux is still >= lux_max
    req("POST", "/api/services/dynamic_environment/recompute", {})
    time.sleep(4)
    state = light_state("light.lr_ceiling")["state"]
    print("lr_ceiling after the window lapsed:", state)
    assert state == "off", "auto must take over again after the window"

    req("POST", "/api/states/binary_sensor.presence_lr", {"state": "off"})
    time.sleep(3)


def check_domain_backends() -> None:
    """Controllers must actuate real backends (the demo cover/climate).

    Re-imports the live config with shading/heating enabled on the
    living room, wired to demo entities, then verifies a rule intent
    drives the cover (including the D-2026-16 re-issue on intent change)
    and the heating ladder lowers the climate target.
    """
    import yaml

    states = req("GET", "/api/states")[1]
    covers = sorted(
        s["entity_id"]
        for s in states
        if s["entity_id"].startswith("cover.")
        and (s["attributes"].get("supported_features", 0) & 4)  # SET_POSITION
        and s["attributes"].get("current_position") is not None
    )
    climates = sorted(
        s["entity_id"]
        for s in states
        if s["entity_id"].startswith("climate.")
        and s["attributes"].get("temperature") is not None
        and s["attributes"].get("current_temperature") is not None
    )
    if not covers or not climates:
        print("domain backends: no demo cover/climate — skipped")
        return
    cover, climate = covers[0], climates[0]
    temp0 = float(
        next(s for s in states if s["entity_id"] == climate)["attributes"][
            "temperature"
        ]
    )
    print(f"domain backends: cover={cover} climate={climate} temp0={temp0}")

    # the heating setback ladder is the Away path — and it must run
    # as the FIRST heating tick (anti-thrash holds later changes for a while)
    persons = [s["entity_id"] for s in states if s["entity_id"].startswith("person.")]
    for pid in persons:
        req("POST", f"/api/states/{pid}", {"state": "not_home"})
    time.sleep(3)

    # snapshot the live config, wire the two domains onto living_room
    def apply(cfg: dict) -> None:
        lr = cfg["areas"]["living_room"]
        lr.setdefault("domains", {})
        lr["domains"]["shading"] = True
        lr["domains"]["heating"] = True
        roles = lr.setdefault("roles", {})
        roles["blinds"] = [cover]
        roles["thermostats"] = [climate]
        lr.setdefault("membership", []).extend([cover, climate])
        # pin the ladder: an explicit comfort bound beats whatever previous
        # runs or probes taught the learner (D-2026-33) — every rung below
        # (22 / 20 / 19.5 / 17 / 5) becomes deterministic
        lr.setdefault("bounds", {})["comfort_temp"] = 22.0

    mutate_live_config(apply)

    drop = CONF / "dynamic_environment" / "rulesets-user"
    drop.mkdir(parents=True, exist_ok=True)

    def wait_attr(entity_id: str, attr: str, expected: float | int) -> object:
        deadline = time.time() + 45  # the demo cover animates ~10 %/s
        value = None
        while time.time() < deadline:
            _, s = req("GET", f"/api/states/{entity_id}")
            value = s["attributes"].get(attr)
            if value is not None and abs(float(value) - expected) < 0.01:
                return value
            time.sleep(2)
        return value

    def write_rule(rule: dict) -> None:
        rule_file = drop / "smoke_heating.yaml"
        rule_file.write_text(yaml.safe_dump([rule], allow_unicode=True), "utf-8")

    try:
        # heating: a manual set holds the thermostat per device (D-2026-32) —
        # not even a rule intent may reset it — until release_override frees it
        req("POST", "/api/states/binary_sensor.presence_lr", {"state": "on"})
        time.sleep(3)  # occupied — a hold taken now must stay in force
        # manual value 1.5 K off the current setpoint — never a silent
        # no-op, and never on a ladder rung of the pinned 22.0 comfort
        _, s = req("GET", f"/api/states/{climate}")
        manual = round(float(s["attributes"].get("temperature") or 21.0) + 1.5, 1)
        req(
            "POST",
            "/api/services/climate/set_temperature",
            {"entity_id": climate, "temperature": manual},
        )
        time.sleep(4)  # the hold must be tracked before the rule lands
        # poll briefly: the hold lands within a tick, but a reload debounce
        # can delay it — one fixed sleep races it
        flag = None
        deadline = time.time() + 20
        while time.time() < deadline:
            _, flag = req(
                "GET",
                "/api/states/binary_sensor.dynamic_environment_living_room_manual_override",
            )
            if flag["state"] == "on":
                break
            time.sleep(2)
        assert flag["state"] == "on", f"manual set must flag the override: {flag}"
        write_rule(
            {
                "id": "smoke_heating_eco",
                "domain": "heating",
                "scope": "area",
                "when": {"area.class": "inhabited"},
                "then": {"preset": "eco_deep", "reason": "smoke"},
            }
        )
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        time.sleep(8)  # several ticks — a held thermostat must not move
        _, s = req("GET", f"/api/states/{climate}")
        got = s["attributes"].get("temperature")
        print(f"held thermostat through eco intent: {got} (held at {manual})")
        assert got is not None and abs(float(got) - manual) < 0.01, (
            f"a held thermostat must ignore rule intents: {got}"
        )
        status, _ = req(
            "POST",
            "/api/services/dynamic_environment/release_override",
            {"entity_id": climate},
        )
        assert status == 200, status
        # released — the intent applies again against the pinned comfort
        # bound, eco_deep = comfort - 5 K
        got = wait_attr(climate, "temperature", 17.0)
        print(f"climate under eco_deep intent after release: {got}")
        assert got is not None and abs(float(got) - 17.0) < 0.01, (
            f"eco_deep intent must reach 17 °C after release: {got}"
        )
        req("POST", "/api/states/binary_sensor.presence_lr", {"state": "off"})

        # shading: intent position, then a changed intent must re-issue
        rule_file = drop / "smoke_blinds.yaml"

        def write_cover_rule(position: int) -> None:
            rule_file.write_text(
                yaml.safe_dump(
                    [
                        {
                            "id": "smoke_blinds",
                            "domain": "shading",
                            "scope": "area",
                            "when": {"area.class": "inhabited"},
                            "then": {"position": position, "reason": "smoke"},
                        }
                    ],
                    allow_unicode=True,
                ),
                "utf-8",
            )

        # D-2026-66: the intent speaks closing degrees (40 = 40 % shut);
        # the demo cover is the Home Assistant standard (0 % = closed),
        # so it has to end up reading 60 on the wire
        write_cover_rule(40)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        got = wait_attr(cover, "current_position", 60)
        print(f"cover under rule position 40 (closing degrees): {got}")
        assert got == 60, f"intent must move the cover: {got}"

        write_cover_rule(80)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        got = wait_attr(cover, "current_position", 20)
        print(f"cover after intent changed to 80 (closing degrees): {got}")
        assert got == 20, f"changed intent must re-issue: {got}"
    finally:
        for stale in ("smoke_heating.yaml", "smoke_blinds.yaml"):
            (drop / stale).unlink(missing_ok=True)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
    # lapsed intent: the auto ladder (Away → eco_deep, or eco while the
    # consideration window keeps a sleeping side warm) must re-assert
    # against the deep set the rule left behind — against the pinned
    # comfort bound of 22 °C those rungs are 17.0 and 20.0
    req("POST", "/api/services/dynamic_environment/recompute", {})
    _, cons = req(
        "GET", "/api/states/binary_sensor.dynamic_environment_living_room_consideration"
    )
    ladder = 20.0 if cons.get("state") == "on" else 17.0  # eco vs eco_deep
    got = wait_attr(climate, "temperature", ladder)
    print(f"climate after intent lapse (consideration={cons.get('state')}): {got}")
    assert got is not None and abs(float(got) - ladder) < 0.01, (
        f"ladder must reach {ladder} °C: {got}"
    )
    req("POST", "/api/services/dynamic_environment/recompute", {})


def check_auto_shading() -> None:
    """D-2026-20: window sector x lux coupling moves the kitchen's west blind."""
    window_cover = "cover.kitchen_west_blind"

    def apply(cfg: dict) -> None:
        # D-2026-50: shading only acts on a positively reported sunny sky
        cfg.setdefault("global", {})["weather_entity"] = "weather.smoke_sky"
        kitchen = cfg["areas"]["kitchen"]
        kitchen.setdefault("domains", {})["shading"] = True
        kitchen["windows"] = [
            {
                "id": "west",
                "cover": window_cover,
                "azimuth": 270.0,
                "sector": 90.0,
            }
        ]
        if window_cover not in kitchen["membership"]:
            kitchen["membership"].append(window_cover)

    mutate_live_config(apply)

    req(
        "POST",
        "/api/states/weather.smoke_sky",
        {"state": "sunny"},
    )
    # fake a late-afternoon sun right in the west window's sector
    req(
        "POST",
        "/api/states/sun.sun",
        {
            "state": "above_horizon",
            "attributes": {"azimuth": 275.0, "elevation": 30.0},
        },
    )
    deadline = time.time() + 45
    pos = None
    while time.time() < deadline:
        req("POST", "/api/services/dynamic_environment/recompute", {})
        _, s = req("GET", f"/api/states/{window_cover}")
        pos = s["attributes"].get("current_position")
        if pos is not None and abs(float(pos) - 60) < 0.01:
            break
        time.sleep(2)
    print(f"kitchen west window, sun 275° at 30000 lx: position {pos}")
    assert pos is not None and abs(float(pos) - 60) < 0.01, (
        f"auto shading must close the west window to 40 closing degrees "
        f"(60 on a standard cover): {pos}"
    )

    # sun in the east → release back to open
    req(
        "POST",
        "/api/states/sun.sun",
        {
            "state": "above_horizon",
            "attributes": {"azimuth": 90.0, "elevation": 30.0},
        },
    )
    deadline = time.time() + 30
    while time.time() < deadline:
        req("POST", "/api/services/dynamic_environment/recompute", {})
        _, s = req("GET", f"/api/states/{window_cover}")
        pos = s["attributes"].get("current_position")
        if pos is not None and float(pos) == 100:
            break
        time.sleep(2)
    print(f"west window with the sun gone east: position {pos}")
    assert pos is not None and float(pos) == 100, f"must release to open: {pos}"


def check_tasks_live() -> None:
    """The cleaning scheduler must start and stop a real (demo) vacuum."""
    import yaml

    states = req("GET", "/api/states")[1]
    vacuums = sorted(
        s["entity_id"]
        for s in states
        if s["entity_id"].startswith("vacuum.")
        and s["attributes"].get("supported_features", 0) & 1024  # START
        and s["attributes"].get("supported_features", 0) & 16  # RETURN_HOME
    )
    if not vacuums:
        print("tasks: no demo vacuum — skipped")
        return
    vacuum = vacuums[0]

    def apply(cfg: dict) -> None:
        lr = cfg["areas"]["living_room"]
        lr.setdefault("domains", {})
        lr["domains"]["tasks"] = True
        lr.setdefault("roles", {})["cleaner"] = [vacuum]
        # the smoke tests the explicit-dispatch lane (an:true outranks
        # calendar and day mark, D-2026-70) — a live cleaning calendar
        # would make the auto lane race the wall clock
        lr["roles"].pop("cleaning_calendar", None)
        lr.setdefault("membership", []).append(vacuum)

    mutate_live_config(apply)

    drop = CONF / "dynamic_environment" / "rulesets-user"
    drop.mkdir(parents=True, exist_ok=True)
    rule_file = drop / "smoke_vacuum.yaml"

    def write_vacuum_rule(on: bool) -> None:
        rule_file.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "smoke_vacuum",
                        "domain": "tasks",
                        "scope": "area",
                        "when": {"area.class": "inhabited"},
                        "then": {"on": on, "reason": "smoke"},
                    }
                ],
                allow_unicode=True,
            ),
            "utf-8",
        )

    # an earlier run today would hold the day mark (D-2026-70) — the
    # explicit an:true intent outranks it deterministically
    write_vacuum_rule(True)
    assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
    req("POST", "/api/services/dynamic_environment/recompute", {})
    got = wait_state(vacuum, lambda s: s == "cleaning")
    print(f"vacuum after re-queue + scheduler start: {got}")
    assert got == "cleaning", f"scheduler must start the run: {got}"

    write_vacuum_rule(False)
    try:
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        quiet = ("returning", "docked", "idle", "paused")
        got = wait_state(vacuum, lambda s: s in quiet)
        print(f"vacuum after an:false intent: {got}")
        assert got in quiet, f"intent must end the run: {got}"
    finally:
        rule_file.unlink(missing_ok=True)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []


def check_diagnostics() -> None:
    status, entries = req("GET", "/api/config/config_entries/entry")
    assert status == 200
    entry = next(e for e in entries if e["domain"] == "dynamic_environment")
    status, data = req("GET", f"/api/diagnostics/config_entry/{entry['entry_id']}")
    assert status == 200, (status, data)
    data = data.get("data", data)
    must = {"global", "areas", "graph", "rules", "house", "runtime"}
    missing = must - set(data)
    assert not missing, f"diagnostics missing sections: {missing}"
    assert not data["rules"]["errors"], data["rules"]["errors"]
    print(f"diagnostics ok ({len(data['rules']['loaded'])} rules loaded)")


def check_error_log() -> None:
    status, log = req("GET", "/api/error_log", expect_json=False)
    assert status == 200, status
    text = log if isinstance(log, str) else ""
    hits = [
        line
        for line in text.splitlines()
        if "dynamic_environment" in line and ("Error" in line or "Traceback" in line)
    ]
    print("error_log hits:", len(hits))
    for line in hits[:12]:
        print("  ", line)
    assert not hits, "integration errors in the HA error log"
    # HA 2026 turns blocking I/O on the loop into warnings — none are legal
    blocking = [
        line
        for line in text.splitlines()
        if "dynamic_environment" in line and "blocking" in line.lower()
    ]
    print("blocking-call hits:", len(blocking))
    for line in blocking[:12]:
        print("  ", line)
    assert not blocking, "blocking calls detected for the integration"


def check_editor_api() -> None:
    base = "/api/dynamic_environment_editor"
    status, schema = req("GET", f"{base}/schema")
    assert status == 200, status
    assert any(f["key"] == "sun.azimuth" for f in schema["facts"]), "no azimuth fact"
    ids = [d["id"] for d in schema["domains"]]
    assert "shading" in ids and "lighting" in ids, ids
    status, listen = req("GET", f"{base}/rulesets")
    assert status == 200 and isinstance(listen["user"], list), listen
    assert "builtin" not in listen, "the integration no longer ships rulesets"
    # a broken rule must be refused with 400 and never touch the disk
    kaputt = {
        "rules": [
            {
                "id": "editor-smoke",
                "domain": "lighting",
                "scope": "area",
                "when": {"area.lux": {"bogus": 5}},
                "then": {"on": True},
            }
        ]
    }
    status, out = req("POST", f"{base}/ruleset/editor-smoke.yaml", kaputt)
    assert status == 400 and out.get("errors"), (status, out)
    status, _ = req("GET", f"{base}/ruleset/editor-smoke.yaml")
    assert status == 404, "broken file must not have been written"
    status, wins = req("GET", f"{base}/windows")
    assert status == 200, status
    assert any(a["area_id"] == "kitchen" for a in wins["areas"]), wins
    status, _ = req("POST", f"{base}/windows/nowhere", {"windows": []})
    assert status == 404, "unknown area must be refused"
    print("editor api ok (schema, user-only list, 400 on invalid, windows api)")


def main() -> int:
    onboard_and_login()
    create_mock_house()
    run_config_flow()
    configure_house()
    check_entities()
    check_services()
    import_full_config()
    check_lighting_behavior()
    check_user_ruleset()
    check_editor_api()
    check_override_window()
    check_domain_backends()
    check_auto_shading()
    check_tasks_live()
    check_diagnostics()
    check_error_log()
    print("SMOKE GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
