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
