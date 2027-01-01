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
    OBSOLETE_BOUNDS,
    ConfigError,
    EntityConfig,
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


def test_time_profile_conditions_round_trip():
    """Conditional profiles (D-2026-122): stacks parse, bare rows dump bare."""
    raw = sample_raw()
    raw["global"]["time_profiles"] = [
        {
            "start": "09:00",
            "end": "17:00",
            "mode": "Focus",
            "when": [{"entity": "person.rene", "is": "home", "for_min": 5}],
            "unless": [{"entity": "binary_sensor.guest_mode", "is": "on"}],
        },
        {"start": "22:30", "end": "06:30", "mode": "Sleep"},
    ]
    config = parse(raw)
    profile = config.global_.time_profiles[0]
    assert profile.when[0]["for_min"] == 5
    assert profile.unless[0]["is"] == ["on"]  # the validator normalises states
    assert not config.global_.time_profiles[1].when
    again = dump(config)
    assert again["global"]["time_profiles"][1] == {
        "start": "22:30",
        "end": "06:30",
        "mode": "Sleep",
    }  # a profile without conditions carries no condition keys
    assert dump(parse(again)) == again

    bad = sample_raw()
    bad["global"]["time_profiles"] = [
        {"start": "09:00", "end": "17:00", "mode": "Focus", "when": [{"nope": 1}]}
    ]
    with pytest.raises(ConfigError):
        parse(bad)
    assert config.global_.persons[0].alarm == "binary_sensor.wecker_rene"
    assert config.global_.persons[0].bedroom == "living_room"
    # D-2026-74: the legacy area zone became a global zone definition
    assert config.global_.zones["sofa"].sleep is True
    assert "zones" not in again["areas"]["living_room"]


def test_semantic_validation():
    raw = sample_raw()
    raw["graph"]["edges"][0]["between"] = ["hallway", "nixda"]
    with pytest.raises(ConfigError, match="unknown area"):
        parse(raw)

    # a lamp may only name a zone the house defines (D-2026-74)
    raw = sample_raw()
    raw["areas"]["living_room"]["entities"] = {"light.x": {"zone": "nixda"}}
    with pytest.raises(ConfigError, match="unknown zone"):
        parse(raw)

    # transit rooms never host a zone
    raw = sample_raw()
    raw["global"]["zones"] = {
        "bad": {"presence": ["binary_sensor.x"], "rooms": ["hallway"]}
    }
    with pytest.raises(ConfigError, match="transit areas must not live in zones"):
        parse(raw)

    raw = sample_raw()
    raw["global"]["persons"][0]["bedroom"] = "nixda"
    with pytest.raises(ConfigError, match="bedroom"):
        parse(raw)

    # a floor's robot must be a vacuum (D-2026-76)
    raw = sample_raw()
    raw["global"]["floors"] = {"first": {"cleaner": "light.standing_lamp"}}
    with pytest.raises(ConfigError, match="not a vacuum"):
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


def test_legacy_zones_lift_into_the_global_zone_library():
    """D-2026-74: stored area zones migrate before validation — the
    definition goes global, every lamp carries zone + type in the room's
    entity settings, and the migrated form is round-trip stable."""
    raw = sample_raw()
    raw["areas"]["living_room"]["zones"]["sofa"]["lights"] = [
        "light.legacy_plain",  # legacy string → type "main"
        {"entity": "light.sofa_lamp", "type": "ambient"},
        {"entity": "light.sofa_nightlight", "type": "night"},
    ]
    config = parse(raw)
    zone = config.global_.zones["sofa"]
    assert zone.presence == ["binary_sensor.zone_sofa"] and zone.sleep is True
    area = config.areas["living_room"]
    assert area.entities["light.legacy_plain"].light_type == "main"
    assert area.entities["light.legacy_plain"].zone == "sofa"
    assert area.entities["light.sofa_lamp"].light_type == "ambient"
    assert area.entities["light.sofa_nightlight"].light_type == "night"
    again = dump(config)
    assert "zones" not in again["areas"]["living_room"]
    assert dump(parse(again)) == again  # migrated form is stable

    # colliding zone names in two rooms survive side by side
    raw = sample_raw()
    raw["areas"]["kitchen"]["zones"] = {
        "sofa": {"presence": ["binary_sensor.zone_kitchen"]}
    }
    config = parse(raw)
    assert {"sofa", "kitchen_sofa"} <= config.global_.zones.keys()
    assert config.global_.zones["kitchen_sofa"].presence == [
        "binary_sensor.zone_kitchen"
    ]

    # an unknown light type is still an error — now on the entity settings
    raw = sample_raw()
    raw["areas"]["living_room"]["entities"] = {"light.x": {"light_type": "strobe"}}
    with pytest.raises(ConfigError):
        parse(raw)


def test_opt_out_and_auto_roles():
    """D-2026-75: auto-discovered members join the role view; the room's
    opt-out wins over everything and a forced role redirects the auto hit."""
    config = parse(sample_raw())
    area = config.areas["living_room"]
    area.auto = {
        "main_light": ["light.auto_lamp", "light.moved_lamp"],
        "night_light": ["light.moved_lamp"],  # where it actually belongs
        "presence": ["binary_sensor.auto_motion"],
    }
    area.entities = {"light.moved_lamp": EntityConfig(role="night_light")}
    area.opt_out = ["binary_sensor.auto_motion"]
    assert area.role("main_light") == ["light.living_room_1", "light.auto_lamp"]
    assert area.role("night_light") == ["light.moved_lamp"]
    assert area.role("presence") == ["binary_sensor.living_room_motion"]
    assert not area.participates("binary_sensor.auto_motion")
    assert area.controlled_by("light.auto_lamp")  # auto devices are "ours"
    assert not area.controlled_by("binary_sensor.auto_motion")  # opted out


def test_global_exceptions_filter_the_runtime_view():
    raw = sample_raw()
    raw["global"]["excluded_entities"] = ["light.living_room_1"]
    config = parse(raw)
    area = config.areas["living_room"]
    assert config.is_excluded("light.living_room_1")
    assert area.role("main_light") == []  # excluded from the runtime view
    assert "light.living_room_1" in area.membership  # raw config untouched
    assert not area.participates("light.living_room_1")
    assert area.participates("light.living_room_2")
    # the raw entry keeps the entity where it was — un-excluding is lossless
    assert (
        "light.living_room_1"
        in dump(config)["areas"]["living_room"]["roles"]["main_light"]
    )
    assert dump(config)["global"]["excluded_entities"] == ["light.living_room_1"]


def test_window_sun_elevation_band():
    raw = sample_raw()
    kitchen = raw["areas"]["kitchen"]
    kitchen["windows"] = [
        {"id": "west", "cover": "cover.kitchen_west", "azimuth": 270.0},
        {
            "id": "roof",
            "cover": "cover.kitchen_roof",
            "azimuth": 180.0,
            "elev_min": 10.0,
            "elev_max": 45.0,
        },
    ]
    config = parse(raw)
    west, roof = config.areas["kitchen"].windows
    assert west.elev_min is None and west.elev_max is None
    assert (roof.elev_min, roof.elev_max) == (10.0, 45.0)
    assert dump(parse(dump(config))) == dump(config)

    for band in ({"elev_min": 50.0, "elev_max": 45.0}, {"elev_min": 120.0}):
        raw_bad = sample_raw()
        raw_bad["areas"]["kitchen"] = {
            "windows": [
                {
                    "id": "roof",
                    "cover": "cover.kitchen_roof",
                    "azimuth": 180.0,
                    **band,
                }
            ]
        }
        with pytest.raises(ConfigError):
            parse(raw_bad)


def test_mode_registry_covers_plan():
    assert set(MODE_REGISTRY) == {
        "Auto",
        "Morning",
        "Active",
        "Evening",
        "Eco",
        "Away",
        "Holiday",
        "Sleep",
        "Focus",
        "Film",
        "Ambience",
        "Party",
        "Manual",
    }


def test_removed_cleaning_bounds_migrate_away() -> None:
    """D-2026-70 follow-up: old config flows materialised every bound of
    an enabled domain, so live entry data still carries the removed
    cleaning keys — *parse* must sweep them, not fail setup over names
    nothing reads any more. A real typo must still be an error."""
    raw = sample_raw()
    raw["areas"]["living_room"].setdefault("bounds", {}).update(
        {"start_hour": 10.0, "end_hour": 20.0, "interval_hours": 24.0, "lux_min": 40.0}
    )
    area = parse(raw).areas["living_room"]
    assert area.bounds.get("lux_min") == 40.0
    assert not OBSOLETE_BOUNDS & area.bounds.keys()

    typo = sample_raw()
    typo["areas"]["living_room"].setdefault("bounds", {})["lux_min_min"] = 1.0
    with pytest.raises(ConfigError):
        parse(typo)


def test_dusk_toggle_migrates_into_night_rhythm() -> None:
    """D-2026-89: the retired night_blinds_at_dusk bound becomes the
    room's down trigger — 1 was "dusk", 0 was the deep-dusk rule."""
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    raw["areas"]["kitchen"].setdefault("bounds", {})["night_blinds_at_dusk"] = 0
    cfg = parse(raw)
    assert cfg.areas["kitchen"].night_down_at == "dark"
    assert "night_blinds_at_dusk" not in cfg.areas["kitchen"].bounds
    assert dump(cfg)["areas"]["kitchen"]["night_down_at"] == "dark"
    assert "night_blinds_at_dusk" not in dump(cfg)["areas"]["kitchen"]["bounds"]

    raw = raw_for_test_house()
    raw["areas"]["kitchen"].setdefault("bounds", {})["night_blinds_at_dusk"] = 1
    assert parse(raw).areas["kitchen"].night_down_at == "dusk"
    # untouched areas keep the plain default
    assert parse(raw_for_test_house()).areas["living_room"].night_down_at == "dusk"


def test_meal_area_migrates_into_two_witnesses() -> None:
    """D-2026-187: the either/or meal select became two checkboxes —
    the old choice maps onto the witness it named, and the stored form
    round-trips without the retired key."""
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["meal_area"] = "cook"
    raw["areas"]["living_room"]["meal_area"] = "eat"
    cfg = parse(raw)
    assert (cfg.areas["kitchen"].cook_area, cfg.areas["kitchen"].eat_area) == (
        True,
        False,
    )
    assert (cfg.areas["living_room"].cook_area, cfg.areas["living_room"].eat_area) == (
        False,
        True,
    )
    out = dump(cfg)["areas"]["kitchen"]
    assert "meal_area" not in out and out["cook_area"] is True
    # the migrated form is round-trip stable
    assert parse(dump(cfg)) == cfg
    # the empty old choice simply vanishes, and a dining kitchen checks both
    raw = raw_for_test_house()
    raw["areas"]["kitchen"]["meal_area"] = ""
    empty = parse(raw).areas["kitchen"]
    assert (empty.cook_area, empty.eat_area) == (False, False)
    both = raw_for_test_house()
    both["areas"]["kitchen"].update({"cook_area": True, "eat_area": True})
    stacked = parse(both).areas["kitchen"]
    assert (stacked.cook_area, stacked.eat_area) == (True, True)


def test_retired_floor_cleaning_keys_migrate_away() -> None:
    """D-2026-94 revision: 0.9.5 put the announcement and the
    per-attempt modes on the floor — the announcement lives on the
    rooms now and how the robot cleans is its own decision, so the old
    floor keys are swept from stored configs instead of failing them."""
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    floor = raw["global"].setdefault("floors", {}).setdefault("ground", {})
    floor.update(
        {
            "cleaner": "vacuum.cleaner",
            "prep_lead_min": 5,
            "notify_urgency": "warning",
            "fan_speeds": "quiet, turbo",
            "mop_entity": "select.bot_mop",
            "mop_modes": "deep, scrub",
        }
    )
    cfg = parse(raw)
    kept = cfg.global_.floors["ground"]
    assert kept.cleaner == "vacuum.cleaner"
    assert (kept.retry_min, kept.attempts) == (15, 3)
    assert kept.ready_min == 3, "the landing rest of D-2026-127 defaults on"
    dumped = dump(cfg)["global"]["floors"]["ground"]
    assert set(dumped) == {
        "cleaner",
        "cleaning_calendar",
        "retry_min",
        "attempts",
        "ready_min",
    }
    # the room's own announcement parses — and defaults to silence
    area = cfg.areas["living_room"]
    assert area.prep_message == ""
    assert area.prep_urgency == "info"
    assert area.prep_lead_min == 0


def test_wake_pair_migrates_into_bands() -> None:
    """D-2026-90: the retired wake_time pair becomes two explicit
    bands — weekday and weekend, each with the window's hour of grace."""
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    p = raw["global"]["persons"][0]
    assert "wake_times" in p  # the sample already carries bands
    cfg = parse(raw)
    assert cfg.global_.persons[0].wake_times[0].start == "06:30"
    assert cfg.global_.persons[0].wake_times[1].days == [5, 6]

    legacy = raw_for_test_house()
    lp = legacy["global"]["persons"][0]
    del lp["wake_times"]
    lp["wake_time"] = "06:15"
    lp["wake_time_weekend"] = "08:45"
    migrated = parse(legacy).global_.persons[0]
    assert [(w.days, w.start, w.end) for w in migrated.wake_times] == [
        ([0, 1, 2, 3, 4], "06:15", "07:15"),
        ([5, 6], "08:45", "09:45"),
    ]
    dumped = dump(parse(legacy))["global"]["persons"][0]
    assert "wake_time" not in dumped and "wake_time_weekend" not in dumped


def test_wake_band_validation() -> None:
    """A band needs days and must not cross itself (D-2026-90)."""
    from sample_config import raw_for_test_house

    raw = raw_for_test_house()
    raw["global"]["persons"][0]["wake_times"] = [
        {"days": [0], "start": "07:30", "end": "07:00"}
    ]
    with pytest.raises(ConfigError, match="before"):
        parse(raw)

    raw = raw_for_test_house()
    raw["global"]["persons"][0]["wake_times"] = [{"days": [], "start": "07:00"}]
    with pytest.raises(ConfigError):
        parse(raw)


def test_auto_groups_round_trip() -> None:
    """D-2026-125: the dashboard-group flag defaults on and survives
    the parse-dump round trip."""
    from sample_config import raw_for_test_house

    assert parse(raw_for_test_house()).global_.auto_groups is True

    raw = raw_for_test_house()
    raw["global"]["auto_groups"] = False
    dumped = dump(parse(raw))
    assert dumped["global"]["auto_groups"] is False
    assert parse(dumped).global_.auto_groups is False


def test_window_sun_sensor_survives_the_round_trip():
    """D-2026-163: the facade witness persists like its contact beside it."""
    raw = sample_raw()
    raw["areas"]["kitchen"]["windows"] = [
        {
            "id": "west",
            "cover": "cover.kitchen_west",
            "contact": "binary_sensor.kitchen_window",
            "sun_sensor": "sensor.kitchen_facade",
        }
    ]
    window = parse(raw).areas["kitchen"].windows[0]
    assert window.sun_sensor == "sensor.kitchen_facade"
    dumped = dump(parse(raw))
    assert dumped["areas"]["kitchen"]["windows"][0]["sun_sensor"] == (
        "sensor.kitchen_facade"
    )
