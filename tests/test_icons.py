"""Icon names the panel renders must exist in Material Design Icons.

``ha-icon`` shows nothing for an unknown name, so a typo silently
loses its glyph — ``mdi:sliders`` and ``mdi:dots-square-horizontal``
both did on the live panel (D-2026-139). The vendored name list is
the upstream ``@mdi/svg`` set the HA frontend draws from.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "custom_components" / "dynamic_environment" / "editor_panel"


def test_panel_mdi_icons_exist() -> None:
    names = set(
        json.loads((ROOT / "tests" / "data" / "mdi_names.json").read_text("utf-8"))
    )
    used: set[str] = set()
    for source in sorted(PANEL.glob("*.js")):
        used |= set(re.findall(r'"mdi:([a-z0-9-]+)"', source.read_text("utf-8")))
    assert used, "the panel sources no mdi icons"
    missing = sorted(used - names)
    assert not missing, f"unknown MDI icons in the panel: {missing}"
