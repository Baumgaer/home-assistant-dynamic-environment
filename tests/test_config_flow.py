"""Config-flow walkthrough: user wizard through entry creation."""

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er_get

from custom_components.dynamic_environment.const import (
    CONF_WEATHER_ENTITY,
    DOMAIN,
    ROLE_BLINDS,
)


@pytest.fixture
def house_areas(hass):
    registry = ar.async_get(hass)
    for name in ("kitchen", "hallway"):
        registry.async_get_or_create(name)
    er = er_get.async_get(hass)
    er.async_get_or_create(
        "binary_sensor", "demo", "presence_kt", suggested_object_id="presence_kt"
    )
    er.async_get_or_create("cover", "demo", "kt_blind", suggested_object_id="kt_blind")
    er.async_update_entity("binary_sensor.presence_kt", area_id="kitchen")
    er.async_update_entity("cover.kt_blind", area_id="kitchen")
    hass.states.async_set(
        "binary_sensor.presence_kt", "on", {"device_class": "occupancy"}
    )
    hass.states.async_set("cover.kt_blind", "closed", {"device_class": "blind"})
    return registry


async def _to_windows_step(hass):
    """Drive the wizard up to the windows step of the kitchen."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "global"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_WEATHER_ENTITY: "weather.home"}
    )
    assert result["step_id"] == "areas"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"areas": ["kitchen"]}
    )
    assert result["step_id"] == "area_class"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"class": "inhabited"}
    )
    assert result["step_id"] == "area_roles"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "role_presence": ["binary_sensor.presence_kt"],
            "role_blinds": ["cover.kt_blind"],
        },
    )
    assert result["step_id"] == "area_domains"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "dom_lighting": True,
            "dom_heating": True,
            "dom_shading": True,
        },
    )
    return result


async def test_window_supersedes_blinds_role(
    hass, enable_custom_integrations, house_areas
):
    """A window cover must not stay in the blinds role (D-2026-20).

    Discovery pre-fills the blinds role; the windows step is the later,
    authoritative decision and silently wins instead of failing at create.
    """
    result = await _to_windows_step(hass)
    assert result["step_id"] == "area_windows"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cover": "cover.kt_blind", "azimuth": 270}
    )
    assert result["step_id"] == "area_windows"  # repeat for the next window
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "graph"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "create"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    kitchen = result["data"]["areas"]["kitchen"]
    assert ROLE_BLINDS not in kitchen["roles"]
    assert kitchen["windows"][0]["cover"] == "cover.kt_blind"
    assert kitchen["windows"][0]["id"] == "window_1"
    # the cover stays watched through membership
    assert "cover.kt_blind" in kitchen["membership"]
    assert "binary_sensor.presence_kt" in kitchen["membership"]


async def test_single_entry_allowed(hass, enable_custom_integrations, house_areas):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(domain=DOMAIN, title="Dynamic Environment", data={}).add_to_hass(
        hass
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_entry_allowed"


async def test_discovery_follows_device_area_and_honours_exclusions(
    hass, enable_custom_integrations, house_areas
):
    """D-2026-26: entities that inherit their area from a device are found;
    globally excluded entities never are."""
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.dynamic_environment.config_flow import _discovery

    entry = MockConfigEntry(domain=DOMAIN, title="de", data={})
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("demo", "hub")}
    )
    devices.async_update_device(device.id, area_id="kitchen")
    registry = er_get.async_get(hass)
    registry.async_get_or_create(
        "light",
        "demo",
        "kt_strip",
        suggested_object_id="kt_strip",
        device_id=device.id,
    )
    hass.states.async_set("light.kt_strip", "off")

    found = _discovery(hass, "kitchen")
    assert "light.kt_strip" in found["main_light"]
    assert "cover.kt_blind" in found["blinds"]

    # excluded entities drop out of every role, device area or not
    gone = _discovery(hass, "kitchen", frozenset({"light.kt_strip", "cover.kt_blind"}))
    assert "light.kt_strip" not in gone["main_light"]
    assert gone["blinds"] == []
