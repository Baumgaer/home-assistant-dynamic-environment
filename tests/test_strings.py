"""String-catalogue hygiene: HA convention is English source + de overlay."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "dynamic_environment"


def _load(name: Path) -> dict[str, Any]:
    return json.loads(name.read_text("utf-8"))


def _keys(node: dict[str, Any], prefix: str = "") -> set[str]:
    out = set()
    for key, value in node.items():
        out.add(prefix + key)
        if isinstance(value, dict):
            out |= _keys(value, prefix + key + ".")
    return out


def test_strings_json_is_the_english_source() -> None:
    strings = _load(COMPONENT / "strings.json")
    english = _load(COMPONENT / "translations" / "en.json")
    assert strings == english, "strings.json must mirror translations/en.json"


def test_german_translation_covers_every_key() -> None:
    strings = _load(COMPONENT / "strings.json")
    german = _load(COMPONENT / "translations" / "de.json")
    missing = _keys(strings) - _keys(german)
    assert not missing, f"translations/de.json missing keys: {sorted(missing)}"


def test_source_strings_carry_no_german_diacritics() -> None:
    """The English source stays English; German lives in de.json.

    (Mode names and DSL keywords legitimately stay German, but they never
    appear in the string catalogues — only translated labels do.)
    """
    raw = (COMPONENT / "strings.json").read_text("utf-8")
    # english-ok: begin — the check itself must name the umlauts
    german = [c for c in raw if c in "äöüÄÖÜß"]
    # english-ok: end
    assert not german, "German text in strings.json"


def test_bound_group_captions_match_the_registry() -> None:
    """Editor bound groups need a heading and an intro in both languages.

    A group in the registry without a caption renders as an icon-only
    heading in the editor; a caption for a retired group is dead
    string — both are pinned away here (D-2026-139).
    """
    from custom_components.dynamic_environment.const import BOUNDS

    groups = {spec.group for spec in BOUNDS.values() if spec.group}
    assert groups, "the registry is meant to group the room's bounds"
    for name in ("strings.json", "translations/de.json"):
        editor = _load(COMPONENT / name)["editor"]
        heading = set(editor["bound_groups"])
        intro = set(editor["bound_group_helps"])
        assert groups <= heading, (
            f"{name}: captions missing for {sorted(groups - heading)}"
        )
        assert heading == intro, f"{name}: bound_groups and bound_group_helps differ"
