"""Config model round-trip and validation tests."""

import pytest

from custom_components.dynamic_environment.const import (
    BOUNDS,
    CLASS_MIXED,
    CLASS_TRANSIT,
    DOMAIN_HEATING,
    DOMAIN_LIGHTING,
    MODE_REGISTRY,
)
from custom_components.dynamic_environment.models import (
    ConfigError,
    dump,
    parse,
)


def sample_raw() -> dict:
    return {
        "version": 1,
        "global": {
            "weather_entity": "weather.forecast_home",
            "persons": [
                {
                    "person": "person.rene",
                    "wake_time": "06:30",
                    "wake_time_weekend": "08:00",
                    "bed_sides": [
                        {
                            "name": "left",
                            "side": "left",
                            "entity": "binary_sensor.bett_rene_links",
                        }
                    ],
                    "alarm": "binary_sensor.wecker_rene",
                    "bedroom": "living_room",
                }
            ],
            "time_profiles": [{"start": "22:30", "end": "06:30", "mode": "Sleep"}],
        },
        "areas": {
            "living_room": {
                "class": "inhabited",
                "domains": {DOMAIN_LIGHTING: True, DOMAIN_HEATING: True},
                "membership": [
                    "light.living_room_1",
                    "binary_sensor.living_room_motion",
                ],
                "roles": {
                    "main_light": ["light.living_room_1"],
                    "presence": ["binary_sensor.living_room_motion"],
                    "thermostats": ["climate.living_room"],
                },
                "zones": {
                    "sofa": {
                        "presence": ["binary_sensor.zone_sofa"],
                        "lights": ["light.living_room_2"],
                        "sleep": True,
                    }
                },
                "bounds": {"lux_min": 45.0},
            },
            "kitchen": {"class": CLASS_MIXED},
            "hallway": {
                "class": CLASS_TRANSIT,
                "domains": {DOMAIN_LIGHTING: True},
            },
        },
        "graph": {
            "edges": [
                {
                    "sensor": "binary_sensor.door_hallway_kitchen",
                    "between": ["hallway", "kitchen"],
                }
            ]
        },
    }


def test_round_trip_is_stable():
    raw = sample_raw()
    config = parse(raw)
    again = dump(config)
    assert dump(parse(again)) == again
    assert config.areas["living_room"].bound("lux_min") == 45.0
    assert config.areas["kitchen"].bound("lux_min") == BOUNDS["lux_min"].default
    assert config.bound("unbekannt", "lux_max") == BOUNDS["lux_max"].default
    assert config.enabled_domains("living_room") == [DOMAIN_LIGHTING, DOMAIN_HEATING]
    assert (
        config.global_.persons[0].bed_sides[0].entity == "binary_sensor.bett_rene_links"
    )
    assert config.global_.persons[0].alarm == "binary_sensor.wecker_rene"
    assert config.global_.persons[0].bedroom == "living_room"
    assert config.areas["living_room"].zones["sofa"].sleep is True


def test_semantic_validation():
    raw = sample_raw()
    raw["graph"]["edges"][0]["between"] = ["hallway", "nixda"]
    with pytest.raises(ConfigError, match="unknown area"):
        parse(raw)

    raw = sample_raw()
    raw["areas"]["hallway"]["zones"] = {"bad": {"presence": ["binary_sensor.x"]}}
    with pytest.raises(ConfigError, match="transit areas must not define"):
        parse(raw)

    raw = sample_raw()
    raw["global"]["persons"][0]["bedroom"] = "nixda"
    with pytest.raises(ConfigError, match="bedroom"):
        parse(raw)

    raw = sample_raw()
    raw["areas"]["hallway"]["zones"] = {"schlaf": {"sleep": True}}
    with pytest.raises(ConfigError, match="transit areas must not define"):
        parse(raw)


def test_schema_rejects_bad_entities_and_versions():
    raw = sample_raw()
    raw["areas"]["living_room"]["roles"]["main_light"] = ["light living_room"]
    with pytest.raises(ConfigError):
        parse(raw)

    raw = sample_raw()
    raw["version"] = 99
    with pytest.raises(ConfigError, match="unsupported config version"):
        parse(raw)


def test_edge_requires_two_areas():
    with pytest.raises(ConfigError):
        parse(
            {
                "graph": {
                    "edges": [{"sensor": "binary_sensor.a", "between": ["hallway"]}]
                }
            }
        )


def test_mode_registry_covers_plan():
    assert set(MODE_REGISTRY) == {
        "Auto",
        "Eco",
        "Away",
        "Sleep",
        "Focus",
        "Ambience",
        "Party",
        "Manual",
    }
