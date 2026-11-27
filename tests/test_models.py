"""Config model round-trip and validation tests."""

import pytest

from custom_components.dynamic_environment.const import (
    BOUNDS,
    CLASS_GEMISCHT,
    CLASS_TRANSIT,
    DOMAIN_HEIZUNG,
    DOMAIN_LICHT,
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
                    "weckzeit": "06:30",
                    "weckzeit_wochenende": "08:00",
                    "betten": [
                        {
                            "name": "links",
                            "seite": "links",
                            "entity": "binary_sensor.bett_rene_links",
                        }
                    ],
                }
            ],
            "zeitprofile": [{"von": "22:30", "bis": "06:30", "modus": "Schlafen"}],
        },
        "areas": {
            "wohnzimmer": {
                "klasse": "bewohnt",
                "domains": {DOMAIN_LICHT: True, DOMAIN_HEIZUNG: True},
                "teilnahme": ["light.wohnzimmer_1", "binary_sensor.wohnzimmerbewegung"],
                "rollen": {
                    "hauptlicht": ["light.wohnzimmer_1"],
                    "praesenz": ["binary_sensor.wohnzimmerbewegung"],
                    "thermostate": ["climate.wohnzimmer"],
                },
                "zonen": {
                    "sofa": {
                        "praesenz": ["binary_sensor.zone_sofa"],
                        "lampen": ["light.wohnzimmer_2"],
                    }
                },
                "schranken": {"lux_min": 45.0},
            },
            "kueche": {"klasse": CLASS_GEMISCHT},
            "flur": {
                "klasse": CLASS_TRANSIT,
                "domains": {DOMAIN_LICHT: True},
            },
        },
        "graph": {
            "kanten": [
                {
                    "sensor": "binary_sensor.tuer_flur_kueche",
                    "zwischen": ["flur", "kueche"],
                }
            ]
        },
    }


def test_round_trip_is_stable():
    raw = sample_raw()
    config = parse(raw)
    again = dump(config)
    assert dump(parse(again)) == again
    assert config.areas["wohnzimmer"].bound("lux_min") == 45.0
    assert config.areas["kueche"].bound("lux_min") == BOUNDS["lux_min"].default
    assert config.bound("unbekannt", "lux_max") == BOUNDS["lux_max"].default
    assert config.enabled_domains("wohnzimmer") == [DOMAIN_LICHT, DOMAIN_HEIZUNG]
    assert config.global_.persons[0].betten[0].entity == "binary_sensor.bett_rene_links"


def test_semantic_validation():
    raw = sample_raw()
    raw["graph"]["kanten"][0]["zwischen"] = ["flur", "nixda"]
    with pytest.raises(ConfigError, match="unknown area"):
        parse(raw)

    raw = sample_raw()
    raw["areas"]["flur"]["zonen"] = {"bad": {"praesenz": ["binary_sensor.x"]}}
    with pytest.raises(ConfigError, match="transit areas must not define"):
        parse(raw)


def test_schema_rejects_bad_entities_and_versions():
    raw = sample_raw()
    raw["areas"]["wohnzimmer"]["rollen"]["hauptlicht"] = ["light wohnzimmer"]
    with pytest.raises(ConfigError):
        parse(raw)

    raw = sample_raw()
    raw["version"] = 99
    with pytest.raises(ConfigError, match="unsupported config version"):
        parse(raw)


def test_edge_requires_two_areas():
    with pytest.raises(ConfigError):
        parse(
            {"graph": {"kanten": [{"sensor": "binary_sensor.a", "zwischen": ["flur"]}]}}
        )


def test_mode_registry_covers_plan():
    assert set(MODE_REGISTRY) == {
        "Auto",
        "Energiespar",
        "Abwesenheit",
        "Schlafen",
        "Konzentriert",
        "Ambiente",
        "Party",
        "Manuell",
    }
