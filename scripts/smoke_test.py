#!/usr/bin/env python3
"""End-to-end smoke test against a running local test instance.

Drives the integration the way a user would, over REST/WebSocket only:
onboards (first run), creates areas, runs the full config flow, checks
that all entities appear, calls every service, imports a configured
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
    for name in ("Wohnzimmer", "Küche", "Flur"):
        res = ws([{"type": "config/area_registry/create", "name": name}])[0]
        assert res.get("success"), (name, res)

    states: dict[str, tuple[str, dict]] = {
        "binary_sensor.praesenz_wz": ("on", {"device_class": "occupancy"}),
        "sensor.lux_wz": (
            "30",
            {"device_class": "illuminance", "unit_of_measurement": "lx"},
        ),
        "binary_sensor.tuer_flur_kueche": ("on", {}),
        "binary_sensor.tuer_flur_wz": ("on", {}),
        "binary_sensor.kueche_bewegung": ("off", {"device_class": "motion"}),
        "sensor.lux_kueche": (
            "400",
            {"device_class": "illuminance", "unit_of_measurement": "lx"},
        ),
        "cover.kueche_rollo": ("open", {}),
        "binary_sensor.kueche_fenster": ("off", {"device_class": "window"}),
        "climate.wz_thermostat": (
            "heat",
            {"temperature": 21.0, "current_temperature": 20.2},
        ),
    }
    for eid, (state, attrs) in states.items():
        req("POST", f"/api/states/{eid}", {"state": state, "attributes": attrs})
    print("mock house created")


def run_config_flow() -> None:
    status, out = req(
        "POST", "/api/config/config_entries/flow", {"handler": "dynamic_environment"}
    )
    assert status == 200, (status, out)
    if out.get("type") == "abort":
        print("flow: entry already configured — skipping creation")
        return
    flow = out["flow_id"]
    print("flow started:", out.get("step_id"))

    def submit(payload: dict) -> dict:
        nonlocal flow
        status, out = req("POST", f"/api/config/config_entries/flow/{flow}", payload)
        assert status == 200, (status, out)
        if out.get("flow_id"):
            flow = out["flow_id"]
        return out

    out = submit({})  # user step
    assert out["step_id"] == "global", out
    out = submit({})  # global (no weather/security)
    assert out["step_id"] == "bereiche", out
    out = submit({"bereiche": ["wohnzimmer", "kuche", "flur"]})
    assert out["step_id"] == "area_klasse", out
    for i, klasse in enumerate(("bewohnt", "gemischt", "transit")):
        assert submit({"klasse": klasse})["step_id"] == "area_rollen"
        submit({})  # accept discovery defaults
        out = submit(
            {"dom_licht": True, "dom_heizung": i == 0, "dom_beschattung": True}
        )
        if i < 2:
            assert out["step_id"] == "area_klasse", out
    assert out["step_id"] == "graph", out
    submit({"sensor": "binary_sensor.tuer_flur_kueche", "zwischen": ["flur", "kuche"]})
    submit({"sensor": "binary_sensor.tuer_flur_wz", "zwischen": ["flur", "wohnzimmer"]})
    out = submit({})  # finish edges → menu
    assert out.get("type") == "menu", out
    out = submit({"next_step_id": "anlegen"})
    assert out["type"] == "create_entry", out
    print("entry created:", out["result"])


def check_entities() -> None:
    must = [
        "select.dynamic_environment_hausmodus",
        "select.dynamic_environment_wohnzimmer_modus",
        "select.dynamic_environment_flur_modus",
        "number.dynamic_environment_wohnzimmer_lux_min",
        "switch.dynamic_environment_wohnzimmer_licht",
        "binary_sensor.dynamic_environment_wohnzimmer_belegt",
        "sensor.dynamic_environment_wohnzimmer_lux",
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
        "/api/services/dynamic_environment/benachrichtige",
        {"nachricht": "Smoke-Test", "dringlichkeit": "info"},
    )
    print("benachrichtige:", status)
    assert status == 200
    status, _ = req(
        "POST",
        "/api/services/dynamic_environment/setze_override",
        {"bereich": "wohnzimmer", "minuten": 5},
    )
    print("setze_override:", status)
    assert status == 200
    time.sleep(4)  # let the debounced tick run
    status, all_states = req("GET", "/api/states")
    flag = next(
        s
        for s in all_states
        if s["entity_id"]
        == "binary_sensor.dynamic_environment_wohnzimmer_manueller_eingriff"
    )
    assert flag["state"] == "on", flag


IMPORTED_CONFIG = {
    "version": 1,
    "global": {
        "persons": [{"person": "person.rene", "weckzeit": "06:30", "betten": []}]
    },
    "areas": {
        "wohnzimmer": {
            "klasse": "bewohnt",
            "domains": {"licht": True},
            "teilnahme": [
                "light.wz_decke",
                "light.wz_stehlampe",
                "binary_sensor.praesenz_wz",
                "sensor.lux_wz",
            ],
            "rollen": {
                "hauptlicht": ["light.wz_decke", "light.wz_stehlampe"],
                "praesenz": ["binary_sensor.praesenz_wz"],
                "helligkeit": ["sensor.lux_wz"],
            },
        },
        "kuche": {
            "klasse": "gemischt",
            "domains": {"licht": True},
            "teilnahme": [
                "light.kueche_decke",
                "binary_sensor.kueche_bewegung",
                "sensor.lux_kueche",
            ],
            "rollen": {
                "hauptlicht": ["light.kueche_decke"],
                "praesenz": ["binary_sensor.kueche_bewegung"],
                "helligkeit": ["sensor.lux_kueche"],
            },
        },
        "flur": {
            "klasse": "transit",
            "domains": {"licht": True},
            "teilnahme": ["binary_sensor.flur_bewegung"],
            "rollen": {"praesenz": ["binary_sensor.flur_bewegung"]},
        },
    },
    "graph": {
        "kanten": [
            {"sensor": "binary_sensor.tuer_flur_kueche", "zwischen": ["flur", "kuche"]},
            {
                "sensor": "binary_sensor.tuer_flur_wz",
                "zwischen": ["flur", "wohnzimmer"],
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
            {"exportiert": "smoke", "konfiguration": IMPORTED_CONFIG},
            allow_unicode=True,
        ),
        "utf-8",
    )
    status, out = req(
        "POST",
        "/api/services/dynamic_environment/import",
        {"datei": "smoke_import.yaml"},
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
    # empty the room first: that ends the setze_override window (legacy
    # parity — an empty room is a fresh start)
    req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "off"})
    time.sleep(4)
    assert light_state("light.wz_decke")["state"] == "off", "empty room must be dark"

    req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "on"})
    time.sleep(4)
    state = light_state("light.wz_decke")
    print("wz_decke after presence:", state["state"])
    assert state["state"] == "on", state

    req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "off"})
    time.sleep(4)
    state = light_state("light.wz_decke")
    print("wz_decke after leaving:", state["state"])
    assert state["state"] == "off", state


def check_user_ruleset() -> None:
    """A user ruleset must override the shipped behavior after reload."""
    import yaml

    drop = CONF / "dynamic_environment" / "rulesets-nutzer"
    drop.mkdir(parents=True, exist_ok=True)
    rule_file = drop / "smoke_dunkelhalten.yaml"
    rule_file.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "smoke_dunkelhalten",
                    "domain": "licht",
                    "scope": "flaeche",
                    "when": {"flaeche.klasse": "bewohnt", "flaeche.belegt": True},
                    "then": {"an": False, "grund": "smoke"},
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
        req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "on"})
        time.sleep(4)
        state = light_state("light.wz_decke")
        print("wz_decke under user rule:", state["state"])
        assert state["state"] == "off", f"user rule must win: {state}"
    finally:
        rule_file.unlink(missing_ok=True)
        status, out = req("POST", "/api/services/dynamic_environment/reload", {})
        assert status == 200 and not out, (status, out)
    req("POST", "/api/services/dynamic_environment/recompute", {})
    time.sleep(4)
    state = light_state("light.wz_decke")
    print("wz_decke after removing rule:", state["state"])
    assert state["state"] == "on", f"auto path must resume: {state}"
    req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "off"})
    time.sleep(3)


def mutate_live_config(mutator) -> None:
    """Export the live config, apply ``mutator(konfiguration)``, re-import."""
    import glob

    import yaml

    status, _ = req("POST", "/api/services/dynamic_environment/export", {})
    assert status == 200
    time.sleep(1)
    exports = sorted(glob.glob(str(CONF / "dynamic_environment" / "export_*.yaml")))
    assert exports, "export service produced no file"
    payload = yaml.safe_load(Path(exports[-1]).read_text("utf-8"))
    mutator(payload["konfiguration"])
    target = CONF / "dynamic_environment" / "smoke_mutated.yaml"
    target.write_text(yaml.safe_dump(payload, allow_unicode=True), "utf-8")
    status, out = req(
        "POST",
        "/api/services/dynamic_environment/import",
        {"datei": "smoke_mutated.yaml"},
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
    """A setze_override window must freeze the automation and release it.

    The room is lit (occupied + dark). While the window is open the lux
    fact is raised above ``lux_max`` — the automatic path would switch
    off, but must not. After the window lapses the same facts make the
    room go dark by itself. (A "human" backend switch would re-open the
    window — that is correct behavior and therefore not used here.)
    """
    req("POST", "/api/states/person.rene", {"state": "home"})
    req("POST", "/api/states/sensor.lux_wz", {"state": "10"})
    req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "on"})
    time.sleep(5)
    assert light_state("light.wz_decke")["state"] == "on", "auto lights the room"

    status, _ = req(
        "POST",
        "/api/services/dynamic_environment/setze_override",
        {"bereich": "wohnzimmer", "minuten": 0.5},
    )
    assert status == 200
    req("POST", "/api/states/sensor.lux_wz", {"state": "500"})  # >= lux_max
    time.sleep(3)
    req("POST", "/api/services/dynamic_environment/recompute", {})
    time.sleep(3)
    state = light_state("light.wz_decke")["state"]
    print("wz_decke during override window:", state)
    assert state == "on", "the window must freeze the automation"

    time.sleep(35)  # window lapses (0.5 min); lux is still >= lux_max
    req("POST", "/api/services/dynamic_environment/recompute", {})
    time.sleep(4)
    state = light_state("light.wz_decke")["state"]
    print("wz_decke after the window lapsed:", state)
    assert state == "off", "auto must take over again after the window"

    req("POST", "/api/states/binary_sensor.praesenz_wz", {"state": "off"})
    time.sleep(3)


def check_domain_backends() -> None:
    """Controllers must actuate real backends (the demo cover/climate).

    Re-imports the live config with beschattung/heizung enabled on the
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

    # the heating setback ladder is the Abwesenheit path — and it must run
    # as the FIRST heating tick (anti-thrash holds later changes for a while)
    persons = [s["entity_id"] for s in states if s["entity_id"].startswith("person.")]
    for pid in persons:
        req("POST", f"/api/states/{pid}", {"state": "not_home"})
    time.sleep(3)

    # snapshot the live config, wire the two domains onto wohnzimmer
    def apply(cfg: dict) -> None:
        wz = cfg["areas"]["wohnzimmer"]
        wz.setdefault("domains", {})
        wz["domains"]["beschattung"] = True
        wz["domains"]["heizung"] = True
        roles = wz.setdefault("rollen", {})
        roles["rolladen"] = [cover]
        roles["thermostate"] = [climate]
        wz.setdefault("teilnahme", []).extend([cover, climate])

    mutate_live_config(apply)

    drop = CONF / "dynamic_environment" / "rulesets-nutzer"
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
        rule_file = drop / "smoke_heizung.yaml"
        rule_file.write_text(yaml.safe_dump([rule], allow_unicode=True), "utf-8")

    try:
        # heating: an external 22 °C set defines the comfort reference, then a
        # rule intent (eco, default -2 K) must punch through anti-thrash
        req(
            "POST",
            "/api/services/climate/set_temperature",
            {"entity_id": climate, "temperature": 22},
        )
        time.sleep(3)
        write_rule(
            {
                "id": "smoke_heizung_eco",
                "domain": "heizung",
                "scope": "flaeche",
                "when": {"flaeche.klasse": "bewohnt"},
                "then": {"preset": "eco", "grund": "smoke"},
            }
        )
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        got = wait_attr(climate, "temperature", 20.0)
        print(f"climate under eco intent: {got} (external set was 22)")
        assert got is not None and abs(float(got) - 20.0) < 0.01, (
            f"eco intent must reach 20 °C: {got}"
        )

        # shading: intent position, then a changed intent must re-issue
        rule_file = drop / "smoke_rolladen.yaml"

        def write_cover_rule(position: int) -> None:
            rule_file.write_text(
                yaml.safe_dump(
                    [
                        {
                            "id": "smoke_rolladen",
                            "domain": "beschattung",
                            "scope": "flaeche",
                            "when": {"flaeche.klasse": "bewohnt"},
                            "then": {"position": position, "grund": "smoke"},
                        }
                    ],
                    allow_unicode=True,
                ),
                "utf-8",
            )

        write_cover_rule(40)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        got = wait_attr(cover, "current_position", 40)
        print(f"cover under rule position 40: {got}")
        assert got == 40, f"intent must move the cover: {got}"

        write_cover_rule(80)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
        got = wait_attr(cover, "current_position", 80)
        print(f"cover after intent changed to 80: {got}")
        assert got == 80, f"changed intent must re-issue: {got}"
    finally:
        for stale in ("smoke_heizung.yaml", "smoke_rolladen.yaml"):
            (drop / stale).unlink(missing_ok=True)
        assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
    # lapsed intent: the auto ladder (Abwesenheit → eco_tief, -5 K) must
    # re-assert against the eco state the rule left behind
    req("POST", "/api/services/dynamic_environment/recompute", {})
    got = wait_attr(climate, "temperature", 17.0)
    print(f"climate after intent lapse: {got}")
    assert got is not None and abs(float(got) - 17.0) < 0.01, (
        f"ladder must reach 17 °C: {got}"
    )
    req("POST", "/api/services/dynamic_environment/recompute", {})


def check_aufgaben_live() -> None:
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
        print("aufgaben: no demo vacuum — skipped")
        return
    vacuum = vacuums[0]

    def apply(cfg: dict) -> None:
        wz = cfg["areas"]["wohnzimmer"]
        wz.setdefault("domains", {})
        wz["domains"]["aufgaben"] = True
        wz.setdefault("rollen", {})["cleaner"] = [vacuum]
        wz.setdefault("teilnahme", []).append(vacuum)
        wz.setdefault("schranken", {})["zeit_start_stunde"] = 0
        wz["schranken"]["zeit_ende_stunde"] = 24

    mutate_live_config(apply)

    drop = CONF / "dynamic_environment" / "rulesets-nutzer"
    drop.mkdir(parents=True, exist_ok=True)
    rule_file = drop / "smoke_sauger.yaml"

    def write_sauger_rule(on: bool) -> None:
        rule_file.write_text(
            yaml.safe_dump(
                [
                    {
                        "id": "smoke_sauger",
                        "domain": "aufgaben",
                        "scope": "flaeche",
                        "when": {"flaeche.klasse": "bewohnt"},
                        "then": {"an": on, "grund": "smoke"},
                    }
                ],
                allow_unicode=True,
            ),
            "utf-8",
        )

    # an earlier run (boot, or stopped by rücksicht during the smoke) would
    # hold the intervall_stunden lane — an:true re-queues deterministically
    write_sauger_rule(True)
    assert req("POST", "/api/services/dynamic_environment/reload", {})[1] == []
    req("POST", "/api/services/dynamic_environment/recompute", {})
    got = wait_state(vacuum, lambda s: s == "cleaning")
    print(f"vacuum after re-queue + scheduler start: {got}")
    assert got == "cleaning", f"scheduler must start the run: {got}"

    write_sauger_rule(False)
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
    assert any(f["key"] == "sonne.azimut" for f in schema["fakten"]), "no azimut fact"
    ids = [d["id"] for d in schema["domaenen"]]
    assert "beschattung" in ids and "licht" in ids, ids
    status, listen = req("GET", f"{base}/rulesets")
    assert status == 200 and listen["hausintern"], listen
    # a broken rule must be refused with 400 and never touch the disk
    kaputt = {
        "regeln": [
            {
                "id": "editor-smoke",
                "domain": "licht",
                "scope": "flaeche",
                "when": {"flaeche.lux": {"moechtegern": 5}},
                "then": {"an": True},
            }
        ]
    }
    status, out = req("POST", f"{base}/ruleset/editor-smoke.yaml", kaputt)
    assert status == 400 and out.get("fehler"), (status, out)
    status, _ = req("GET", f"{base}/ruleset/editor-smoke.yaml")
    assert status == 404, "broken file must not have been written"
    print("editor api ok (schema, read-only list, 400 on invalid)")


def main() -> int:
    onboard_and_login()
    create_mock_house()
    run_config_flow()
    check_entities()
    check_services()
    import_full_config()
    check_lighting_behavior()
    check_user_ruleset()
    check_editor_api()
    check_override_window()
    check_domain_backends()
    check_aufgaben_live()
    check_diagnostics()
    check_error_log()
    print("SMOKE GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
