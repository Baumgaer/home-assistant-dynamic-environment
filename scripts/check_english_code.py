#!/usr/bin/env python3
"""Guard: the code is English-only (global rule — code, comments, docs).

German crept back in once before (the 2026-12 rename of ~2000
identifiers); this check keeps it out. Three passes over every
``.py`` file (and an umlaut-only pass over ``.js``):

1. **umlauts** — no ``äöüß`` anywhere (a line may opt out with a trailing
   ``# english-ok`` marker, e.g. for the editor's filename regex);
2. **identifiers** — collected from the AST (functions, classes, names,
   arguments, attributes, keywords) and matched per token against a list
   of German word stems, so ``naechste_wiederholung_fuer`` fails;
3. **prose** — every line's text (comments, docstrings, string
   literals) is matched against German function words, so a German
   comment fails too.

Run: python3 scripts/check_english_code.py
Run on some files:   python3 scripts/check_english_code.py path ...
Line opt-out:        <code>  # english-ok: reason
Block opt-out:       # english-ok: begin … # english-ok: end
                     (for code that *tests* the German translation)
File opt-out:        # english-ok: file   (within the first 15 lines —
                     for translation catalogues like the editor's)

This script is excluded from its own scan.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

UMLAUTS = re.compile(r"[äöüÄÖÜß]")
ALLOW = "# english-ok"

# Identifier tokens (split on `_` and camelCase) that start with a German
# stem. English look-alikes are deliberately absent (tag, alt, hell, war,
# plan, lang, stand, den …): they would fire on legitimate English code.
GERMAN_STEMS = (
    "abstand",
    "ablauf",
    "anfang",
    "anfrage",
    "anlauf",
    "anzahl",
    "auf",
    "aus",
    "bereich",
    "bereit",
    "beschatt",
    "bett",
    "blockier",
    "dauer",
    "dunkel",
    "ebene",
    "ein",
    "einheit",
    "einstell",
    "einrichtung",
    "energie",
    "erst",
    "etage",
    "fertig",
    "fehl",
    "fenster",
    "flaeche",
    "frist",
    "frei",
    "geraet",
    "gebiet",
    "geplant",
    "grenz",
    "grund",
    "haus",
    "heiz",
    "heim",
    "intervall",
    "jetzt",
    "jahr",
    "kalt",
    "kalender",
    "zimmer",
    "klass",
    "klein",
    "knopf",
    "kurz",
    "kuehl",
    "lauf",
    "leer",
    "letz",
    "licht",
    "lampe",
    "langsam",
    "luft",
    "meld",
    "menge",
    "meldung",
    "naechst",
    "nach",
    "nacht",
    "neu",
    "niedrig",
    "offen",
    "personen",
    "pausier",
    "pruef",
    "raum",
    "regel",
    "reinig",
    "roboter",
    "ruck",
    "saug",
    "schlaf",
    "schlaef",
    "schalter",
    "schnell",
    "schwelle",
    "seit",
    "setz",
    "sperr",
    "standort",
    "sturm",
    "tief",
    "tuer",
    "ueber",
    "verzo",
    "vorgang",
    "wach",
    "waerme",
    "wasser",
    "weg",
    "wetter",
    "wert",
    "wieder",
    "wisch",
    "wolke",
    "wohn",
    "zahl",
    "zeit",
    "zimmer",
    "ziel",
    "zu_ende",
    "zustand",
    "zurueck",
    "zweck",
)

# German function words for prose (comments, docstrings, strings).
# Matched at word boundaries, case-insensitive. Ambiguous with English
# (war, was, den?, die?, man, will, hat, an, in …) are left out or
# chosen with care.
GERMAN_WORDS = (
    "aber",
    "alle",
    "auch",
    "auf",
    "aus",
    "bei",
    "bereits",
    "bzw",
    "dann",
    "dass",
    "dem",
    "den",
    "der",
    "des",
    "dessen",
    "diese",
    "dieser",
    "dieses",
    "doch",
    "dort",
    "eine",
    "einem",
    "einen",
    "einer",
    "ein",
    "etwaige",
    "etwas",
    "eigentlich",
    "folgende",
    "gegen",
    "gleich",
    "gemacht",
    "gerade",
    "gewesen",
    "hatten",
    "hatte",
    "hier",
    "immer",
    "im",
    "irgend",
    "jedoch",
    "jetzt",
    "keine",
    "keinem",
    "keinen",
    "keiner",
    "kein",
    "koennen",
    "koennte",
    "können",
    "könnte",
    "muesste",
    "müsste",
    "mussen",
    "musste",
    "mit",
    "nach",
    "nicht",
    "noch",
    "nur",
    "obige",
    "oder",
    "ohne",
    "schon",
    "selbst",
    "selten",
    "seit",
    "sich",
    "sind",
    "sollte",
    "sondern",
    "sonst",
    "sofort",
    "sodass",
    "solche",
    "solcher",
    "sowie",
    "über",
    "ueber",
    "und",
    "unter",
    "vom",
    "von",
    "viele",
    "vor",
    "vorher",
    "waehrend",
    "während",
    "waren",
    "warum",
    "weg",
    "weil",
    "weiter",
    "weiterhin",
    "welche",
    "welcher",
    "wenn",
    "werde",
    "werden",
    "wird",
    "wurde",
    "wurden",
    "wusste",
    "zur",
    "zum",
    "zurueck",
    "zurück",
    "zusammen",
    "zwar",
    "überhaupt",
)

_TOKEN = re.compile(r"[A-Z]+(?![a-z])|[A-Za-z0-9]+")
_WORD = re.compile(
    r"\b(" + "|".join(sorted(set(GERMAN_WORDS), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def identifiers(tree: ast.AST) -> list[tuple[int, str]]:
    """Every identifier the file defines or touches, with its line."""
    out: list[tuple[int, str]] = []

    def add(lineno: int, name: str | None) -> None:
        if name:
            out.append((lineno, name))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(node.lineno, node.name)
        elif isinstance(node, ast.Name):
            add(node.lineno, node.id)
        elif isinstance(node, ast.Attribute):
            add(node.lineno, node.attr)
        elif isinstance(node, ast.arg):
            add(node.lineno or 0, node.arg)
        elif isinstance(node, ast.keyword):
            add(getattr(node, "lineno", 0), node.arg)
        elif isinstance(node, ast.alias):
            add(node.lineno, node.asname or node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                add(node.lineno, name)
    return out


def check_file(path: Path) -> list[str]:
    try:
        rel = path.resolve().relative_to(ROOT)
    except ValueError:
        rel = path
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    lines = text.splitlines()
    if any("# english-ok: file" in line for line in lines[:15]):
        return []  # translation catalogue — German is its content
    problems: list[str] = []

    def allowed_lines() -> set[int]:
        """Lines skipped via ``# english-ok`` (line) or begin/end block."""
        allowed: set[int] = set()
        block = False
        for no, line in enumerate(lines, 1):
            if ALLOW in line:
                allowed.add(no)
                if "begin" in line:
                    block = True
                elif "end" in line:
                    block = False
            elif block:
                allowed.add(no)
        return allowed

    ok = allowed_lines()

    # 1 — umlauts anywhere (identifiers, comments, strings)
    for no, line in enumerate(lines, 1):
        if no not in ok and UMLAUTS.search(line):
            problems.append(f"{rel}:{no}: umlaut in code (use ASCII): {line.strip()}")

    if path.suffix != ".py":
        return problems  # .js files only get the umlaut pass

    # 2 — German identifier stems (AST, so comments and strings are out)
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        problems.append(f"{rel}:{exc.lineno}: syntax error: {exc.msg}")
        return problems
    for no, name in identifiers(tree):
        for tok in _TOKEN.findall(name):
            tok = tok.lower()
            for stem in GERMAN_STEMS:
                if tok.startswith(stem):
                    problems.append(
                        f"{rel}:{no}: German identifier {name!r} (token {tok!r})"
                    )
                    break

    # 3 — German prose (comments, docstrings, string literals)
    for no, line in enumerate(lines, 1):
        if no in ok:
            continue
        m = _WORD.search(line)
        if m:
            problems.append(
                f"{rel}:{no}: German word {m.group(1)!r} in text: {line.strip()[:70]}"
            )
    return problems


def main(argv: list[str]) -> int:
    here = Path(__file__).resolve()
    if len(argv) > 1:
        targets: list[Path] = []
        for arg in argv[1:]:
            path = Path(arg)
            if path.is_file():
                targets.append(path)
            elif path.is_dir():
                targets += [p for p in path.rglob("*") if p.is_file()]
        targets = [
            p for p in targets if p.suffix in {".py", ".js"} and p.resolve() != here
        ]
    else:
        targets = [
            p
            for base in ("custom_components", "tests")
            for p in (ROOT / base).rglob("*")
            if p.suffix in {".py", ".js"}
        ]
    problems: list[str] = []
    for path in sorted(set(targets)):
        problems += check_file(path)
    if problems:
        print("\n".join(problems))
        print(
            f"\n{len(problems)} finding(s): the code is English-only — rename "
            "identifiers and translate text (see AGENTS.md). Line opt-out: "
            f"{ALLOW}: reason"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
