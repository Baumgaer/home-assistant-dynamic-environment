"""Shared sample configuration for the integration tests.

A miniature version of the reference house: one inhabited area (wohnzimmer,
lighting + heating + notifications), one mixed area (kuche, lighting +
shading) and one transit area (flur) connected by two passage sensors.
"""

from __future__ import annotations

from custom_components.dynamic_environment.const import (
    CLASS_BEWOHNT,
    CLASS_GEMISCHT,
    CLASS_TRANSIT,
    DOMAIN_AUFGABEN,
    DOMAIN_BENACHRICHTIGUNG,
    DOMAIN_BESCHATTUNG,
    DOMAIN_HEIZUNG,
    DOMAIN_LICHT,
)


def raw_for_test_house() -> dict:
    """Entry ``data`` for the test house (plain dicts, YAML-shaped)."""
    return {
        "version": 1,
        "global": {
            "persons": [
                {
                    "person": "person.rene",
                    "weckzeit": "06:30",
                    "weckzeit_wochenende": "08:00",
                    "betten": [],
                }
            ],
        },
        "areas": {
            "wohnzimmer": {
                "klasse": CLASS_BEWOHNT,
                "domains": {
                    DOMAIN_LICHT: True,
                    DOMAIN_HEIZUNG: True,
                    DOMAIN_BENACHRICHTIGUNG: True,
                    DOMAIN_AUFGABEN: True,
                },
                "teilnahme": [
                    "light.wz_decke",
                    "light.wz_stehlampe",
                    "binary_sensor.praesenz_wz",
                    "sensor.lux_wz",
                    "climate.wz_thermostat",
                    "vacuum.staubsauger",
                    "media_player.wohnzimmer",
                ],
                "rollen": {
                    "hauptlicht": ["light.wz_decke", "light.wz_stehlampe"],
                    "praesenz": ["binary_sensor.praesenz_wz"],
                    "helligkeit": ["sensor.lux_wz"],
                    "thermostate": ["climate.wz_thermostat"],
                    "push_ziel": ["notify.mobile_app_rene"],
                    "speaker": ["media_player.wohnzimmer"],
                    "cleaner": ["vacuum.staubsauger"],
                },
                "schranken": {
                    "lux_min": 45.0,
                    "zeit_start_stunde": 0.0,
                    "zeit_ende_stunde": 24.0,
                },
            },
            "kuche": {
                "klasse": CLASS_GEMISCHT,
                "domains": {DOMAIN_LICHT: True, DOMAIN_BESCHATTUNG: True},
                "teilnahme": [
                    "light.kueche_decke",
                    "binary_sensor.kueche_bewegung",
                    "sensor.lux_kueche",
                    "cover.kueche_rollo",
                    "binary_sensor.kueche_fenster",
                ],
                "rollen": {
                    "hauptlicht": ["light.kueche_decke"],
                    "praesenz": ["binary_sensor.kueche_bewegung"],
                    "helligkeit": ["sensor.lux_kueche"],
                    "rolladen": ["cover.kueche_rollo"],
                    "fensterkontakt": ["binary_sensor.kueche_fenster"],
                },
            },
            "flur": {
                "klasse": CLASS_TRANSIT,
                "domains": {DOMAIN_LICHT: True},
                "teilnahme": ["binary_sensor.flur_bewegung"],
                "rollen": {"praesenz": ["binary_sensor.flur_bewegung"]},
            },
        },
        "graph": {
            "kanten": [
                {
                    "sensor": "binary_sensor.tuer_flur_kueche",
                    "zwischen": ["flur", "kuche"],
                },
                {
                    "sensor": "binary_sensor.tuer_flur_wz",
                    "zwischen": ["flur", "wohnzimmer"],
                },
            ]
        },
    }
