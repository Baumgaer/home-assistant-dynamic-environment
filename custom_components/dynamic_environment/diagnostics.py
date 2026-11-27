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
                    "weckzeit": p.weckzeit,
                    "weckzeit_wochenende": p.weckzeit_wochenende,
                    "betten": [
                        {"name": b.name, "seite": b.seite, "entity": b.entity}
                        for b in p.betten
                    ],
                }
                for p in cfg.global_.persons
            ],
            "wetter": cfg.global_.weather_entity,
            "security": cfg.global_.security_entity,
        },
        "areas": {
            area_id: {
                "klasse": area.klasse,
                "domains": dict(area.domains),
                "rollen": dict(area.rollen),
                "teilnahme": list(area.teilnahme),
                "zonen": list(area.zonen),
                "schranken": dict(area.schranken),
                "gelernt": dict(area.gelernt),
            }
            for area_id, area in cfg.areas.items()
        },
        "graph": [
            {"sensor": e.sensor, "zwischen": list(e.zwischen)} for e in cfg.edges
        ],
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
            "quelle": coord.house.quelle,
            "at_home": coord.house.at_home,
            "personen_zuhause": coord.house.personen_zuhause,
            "energiepreis": coord.house.energiepreis,
            "rücksicht_aktiv": any(rt.ruecksicht.aktiv for rt in coord.areas.values()),
        },
        "runtime": {
            area_id: {
                "mode": rt.mode,
                "belegt": rt.belegt,
                "lux": rt.lux,
                "override": rt.override_bis is not None,
                "rücksicht": rt.ruecksicht.aktiv,
                "aufheizrate": rt.aufheizrate,
            }
            for area_id, rt in coord.areas.items()
        },
    }
