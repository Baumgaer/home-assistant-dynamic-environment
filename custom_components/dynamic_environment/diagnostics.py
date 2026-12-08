"""Diagnostics export (Settings → Devices → Dynamic Environment).

Dumps the effective configuration (including per-area bounds), the loaded
rulesets with their errors, and the live runtime facts — everything needed
to reproduce a behavior report without shell access. No secrets: the config
only ever contains entity ids and numbers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DATA_DIR, DOMAIN, RULESETS_USER_DIR

if TYPE_CHECKING:
    from .coordinator import DynamicEnvironmentCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    coord: DynamicEnvironmentCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    cfg = coord.config
    return {
        "global": {
            "persons": [
                {
                    "person": p.person,
                    "wake_times": [
                        {"days": list(w.days), "start": w.start, "end": w.end}
                        for w in p.wake_times
                    ],
                    "bed_sides": [
                        {"name": b.name, "side": b.side, "entity": b.entity}
                        for b in p.bed_sides
                    ],
                    "alarm": p.alarm,
                    "bedroom": p.bedroom,
                }
                for p in cfg.global_.persons
            ],
            "weather": cfg.global_.weather_entity,
            "security": cfg.global_.security_entity,
        },
        "areas": {
            area_id: {
                "class": area.area_class,
                "domains": dict(area.domains),
                "roles": dict(area.roles),
                "membership": list(area.membership),
                "zones": {name: {"sleep": z.sleep} for name, z in area.zones.items()},
                "bounds": dict(area.bounds),
                "learned": dict(area.learned),
            }
            for area_id, area in cfg.areas.items()
        },
        "graph": [{"sensor": e.sensor, "between": list(e.between)} for e in cfg.edges],
        "rules": {
            "loaded": [
                {"source": r.source, "id": r.id, "domain": r.domain, "scope": r.scope}
                for r in coord.rules.rules
            ],
            "errors": list(coord.rules.errors),
            "user_dir": str(hass.config.path(DATA_DIR, RULESETS_USER_DIR)),
        },
        "house": {
            "mode": coord.house.mode,
            "source": coord.house.source,
            "at_home": coord.house.at_home,
            "people_home": coord.house.people_home,
            "energy_price": coord.house.energy_price,
            "consideration_active": any(
                rt.consideration.active for rt in coord.areas.values()
            ),
        },
        "runtime": {
            area_id: {
                "mode": rt.mode,
                "occupied": rt.occupied,
                "lux": rt.lux,
                "override": rt.override_until is not None,
                "consideration": rt.consideration.active,
                "reheat_rate": rt.reheat_rate,
            }
            for area_id, rt in coord.areas.items()
        },
    }
