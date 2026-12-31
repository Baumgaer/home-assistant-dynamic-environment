"""Shared sample configuration for the integration tests.

A miniature version of the reference house: one inhabited area (living_room,
lighting + heating + notifications), one mixed area (kitchen, lighting +
shading) and one transit area (hallway) connected by two passage sensors.
"""

from __future__ import annotations

from custom_components.dynamic_environment.const import (
    CLASS_INHABITED,
    CLASS_MIXED,
    CLASS_TRANSIT,
    DOMAIN_HEATING,
    DOMAIN_LIGHTING,
    DOMAIN_NOTIFICATIONS,
    DOMAIN_SHADING,
    DOMAIN_TASKS,
)


def raw_for_test_house() -> dict:
    """Entry ``data`` for the test house (plain dicts, YAML-shaped)."""
    return {
        "version": 1,
        "global": {
            "persons": [
                {
                    "person": "person.rene",
                    "wake_times": [
                        {"days": [0, 1, 2, 3, 4], "start": "06:30", "end": "07:30"},
                        {"days": [5, 6], "start": "08:00", "end": "09:00"},
                    ],
                    "bed_sides": [],
                }
            ],
        },
        "areas": {
            "living_room": {
                "class": CLASS_INHABITED,
                "domains": {
                    DOMAIN_LIGHTING: True,
                    DOMAIN_HEATING: True,
                    DOMAIN_NOTIFICATIONS: True,
                    DOMAIN_TASKS: True,
                },
                "membership": [
                    "light.lr_ceiling",
                    "light.lr_floor_lamp",
                    "binary_sensor.presence_lr",
                    "sensor.lux_lr",
                    "climate.lr_thermostat",
                    "vacuum.cleaner",
                    "media_player.living_room",
                    "calendar.lr_cleaning",
                ],
                "roles": {
                    "main_light": ["light.lr_ceiling", "light.lr_floor_lamp"],
                    "presence": ["binary_sensor.presence_lr"],
                    "illuminance": ["sensor.lux_lr"],
                    "thermostats": ["climate.lr_thermostat"],
                    "push_target": ["notify.mobile_app_rene"],
                    "speaker": ["media_player.living_room"],
                    "cleaner": ["vacuum.cleaner"],
                    "cleaning_calendar": ["calendar.lr_cleaning"],
                },
                "bounds": {
                    "lux_min": 45.0,
                    # the reference house measures no real stays and never
                    # stood dirty (D-2026-177 gates and triggers on both) —
                    # dedicated tests enable them
                    "clean_use_min": 0.0,
                    "dirt_max": 0.0,
                },
            },
            "kitchen": {
                "class": CLASS_MIXED,
                "domains": {DOMAIN_LIGHTING: True, DOMAIN_SHADING: True},
                "membership": [
                    "light.kitchen_ceiling",
                    "binary_sensor.kitchen_motion",
                    "sensor.lux_kitchen",
                    "cover.kitchen_blind",
                    "cover.kitchen_west",
                    "cover.kitchen_south",
                    "binary_sensor.kitchen_window",
                ],
                "roles": {
                    "main_light": ["light.kitchen_ceiling"],
                    "presence": ["binary_sensor.kitchen_motion"],
                    "illuminance": ["sensor.lux_kitchen"],
                    "blinds": ["cover.kitchen_blind"],
                    "window_contact": ["binary_sensor.kitchen_window"],
                },
                "windows": [
                    {"id": "west", "cover": "cover.kitchen_west", "azimuth": 270.0},
                    {
                        "id": "south",
                        "cover": "cover.kitchen_south",
                        "azimuth": 180.0,
                        "position": 60.0,
                        "pos_min": 10.0,
                    },
                ],
                "bounds": {"clean_use_min": 0.0, "dirt_max": 0.0},
            },
            "hallway": {
                "class": CLASS_TRANSIT,
                "domains": {DOMAIN_LIGHTING: True},
                "membership": ["binary_sensor.hallway_motion"],
                "roles": {"presence": ["binary_sensor.hallway_motion"]},
                "bounds": {"clean_use_min": 0.0, "dirt_max": 0.0},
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
