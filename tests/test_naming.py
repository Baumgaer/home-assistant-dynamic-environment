"""Translation parity for entity display names (D-2026-22).

Every ``translation_key`` the platforms pass to :class:`DEEntityBase`
must have a name in ``strings.json`` *and* in both committed translation
files, with matching ``{area}`` placeholders. This guards the naming
scheme against silently un-named entities (HA would fall back to the
raw entity_id).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.dynamic_environment.const import BOUNDS, V1_DOMAINS

CC = (
    Path(__file__).resolve().parent.parent / "custom_components" / "dynamic_environment"
)

#: keys used by the platforms, per entity platform
EXPECTED_KEYS = {
    "select": {"house_mode", "area_mode"},
    "number": {f"bound_{name}" for name in BOUNDS},
    "switch": {f"domain_{domain}" for domain in V1_DOMAINS},
    "sensor": {
        "house_mode_source",
        "hypothetical_mode",
        "house_hypothetical_mode",
        "lux",
        "occupied_for",
        "away_in",
        "reheat_rate",
        "cleaner_plan",
        "dirt",
    },
    "binary_sensor": {"occupied", "consideration", "override"},
}


def _load(rel: str) -> dict:
    return json.loads((CC / rel).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "rel", ["strings.json", "translations/en.json", "translations/de.json"]
)
def test_entity_names_complete(rel: str) -> None:
    entity = _load(rel).get("entity", {})
    for platform, keys in EXPECTED_KEYS.items():
        section = entity.get(platform, {})
        missing = keys - set(section)
        assert not missing, f"{rel}: {platform} missing names for {sorted(missing)}"
        for key in keys:
            name = section[key].get("name")
            assert name, f"{rel}: {platform}.{key} has no name"


def test_area_placeholder_parity() -> None:
    master = _load("strings.json")["entity"]
    for rel in ("translations/en.json", "translations/de.json"):
        other = _load(rel)["entity"]
        for platform, keys in EXPECTED_KEYS.items():
            for key in keys:
                en_wants_area = "{area}" in master[platform][key]["name"]
                de_wants_area = "{area}" in other[platform][key]["name"]
                assert en_wants_area == de_wants_area, f"{rel}: {platform}.{key}"


def test_english_names_match_strings_json() -> None:
    """strings.json is the English master; en.json must mirror its names."""
    master = _load("strings.json")["entity"]
    en = _load("translations/en.json")["entity"]
    for platform, keys in EXPECTED_KEYS.items():
        for key in keys:
            assert master[platform][key]["name"] == en[platform][key]["name"], (
                platform,
                key,
            )


def test_every_mode_is_translated_where_it_can_show() -> None:
    """Every registry mode carries a state label in all three files —
    on both selects, on the hypothetical sensors (Manual excepted:
    the theory can never *be* Manual) and on the effective-mode sensor
    (Manual included: reality can). New modes failing to register a
    label here show as raw English ids in a German UI (D-2026-121/126)."""
    from custom_components.dynamic_environment.const import (
        MODE_DERIVE,
        MODE_FOLLOW,
        MODE_MANUAL,
        MODE_REGISTRY,
    )

    wanted = {
        "select.house_mode": set(MODE_REGISTRY),
        "select.area_mode": set(MODE_REGISTRY) | {MODE_FOLLOW, MODE_DERIVE},
        "sensor.hypothetical_mode": set(MODE_REGISTRY) - {MODE_MANUAL},
        "sensor.house_hypothetical_mode": set(MODE_REGISTRY) - {MODE_MANUAL},
        "sensor.mode": set(MODE_REGISTRY),
    }
    for rel in ("strings.json", "translations/en.json", "translations/de.json"):
        entity = _load(rel)["entity"]
        for path, modes in wanted.items():
            platform, key = path.split(".")
            states = set(entity[platform][key].get("state", {}))
            missing = modes - states
            assert not missing, f"{rel}: {path} missing state labels {sorted(missing)}"
