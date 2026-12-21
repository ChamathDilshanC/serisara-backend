"""
Module: i18n_review.py

Description:
    Moves the Sinhala and Tamil texts of this repository to a reviewer and back, as one
    CSV file with the same columns as the file of the mobile app. Covers the web pages,
    the legal texts, the category names and the names of places.

    uv run python scripts/i18n_review.py export [file]
    uv run python scripts/i18n_review.py import <reviewed file>

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import csv
import io
import json
import re
import sys
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEW_FILE = ROOT / "i18n-review" / "serisara-server.csv"
COLUMNS = (
    "key",
    "screen",
    "context",
    "max_length",
    "english",
    "sinhala_current",
    "sinhala_suggested",
    "tamil_current",
    "tamil_suggested",
    "reviewer_notes",
)
TRANSLATIONS = {"si": "sinhala", "ta": "tamil"}

_CATEGORY_LENGTH = 80
_PLACE_LENGTH = 120
# The first group is the last part of the key; then come the names in English, Sinhala, Tamil.
_CATEGORY = re.compile(r"^  \('([a-z-]+)', '([^']+)', '([^']+)', '([^']+)', '[a-z]+'\)", re.M)
_PLACE = re.compile(
    r"^    \('[0-9-]+(\d{3})', '((?:[^']|'')+)', '([^']+)', '([^']+)', '[a-z]+', ", re.M
)
# Shown to the reviewer in the last column, by source.
_NOTES = {
    "place": "needs Tamil review",
    "curated_place": "Sinhala reviewed on 2026-12-21, needs Tamil review",
    "terms": "needs Sinhala review, needs Tamil review",
    "privacy": "needs Sinhala review, needs Tamil review",
}
_SEED = "supabase/seed.sql"
_SQL_NAMES = {
    "category": (_SEED, _CATEGORY),
    "place": (_SEED, _PLACE),
    "curated_place": ("supabase/migrations/20261221150100_curated_places.sql", _PLACE),
}
_MARKER = re.compile(r"(#+ |- )?(.*)")
# What a translation must keep: placeholders, the targets of links, and bold marks.
_FIXED = re.compile(r"<[A-Z_]+>|\]\([^)]+\)|\*\*")
# Spreadsheets take such a cell for a formula. A space in front keeps it a text.
_FORMULA = re.compile(r"[=+\-@]")

# Receives the key and the text of one unit and returns the text to write.
Change = Callable[[str, str], str]


def change_page(name: str, language: str, change: Change) -> tuple[Path, str]:
    """Run ``change`` over the texts of a web page and return its file and new content."""
    path = ROOT / "app" / "api" / "pages" / f"{name}.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    texts = content[language]
    content[language] = {key: change(f"web.{name}.{key}", text) for key, text in texts.items()}
    return path, json.dumps(content, ensure_ascii=False, indent=2) + "\n"


def change_document(name: str, language: str, change: Change) -> tuple[Path, str]:
    """Run ``change`` over the lines and table cells of a legal text."""
    path = ROOT / "legal" / (f"{name}.md" if language == "en" else f"{name}.{language}.md")
    lines = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        key = f"legal.{name}.{number:03}"
        if not line or line.startswith("| ---"):
            lines.append(line)
        elif line.startswith("| "):
            cells = line.strip("| ").split(" | ")
            changed = [change(f"{key}.{column}", cell) for column, cell in enumerate(cells, 1)]
            lines.append(f"| {' | '.join(changed)} |")
        else:
            found = _MARKER.fullmatch(line)
            assert found  # noqa: S101 - the pattern matches every line
            lines.append((found[1] or "") + change(key, found[2]))
    return path, "\n".join(lines) + "\n"


def change_sql(name: str, language: str, change: Change) -> tuple[Path, str]:
    """Run ``change`` over the names of the categories or places in an SQL file."""
    file, pattern = _SQL_NAMES[name]
    path = ROOT / file
    group = {"en": 2, "si": 3, "ta": 4}[language]

    def rewrite(found: re.Match[str]) -> str:
        start, end = (position - found.start() for position in found.span(group))
        text = change(f"{name}.{found[1]}", found[group].replace("''", "'"))
        return found[0][:start] + text.replace("'", "''") + found[0][end:]

    return path, pattern.sub(rewrite, path.read_text(encoding="utf-8"))


# Function, name, screen, context, and the maximum length if there is one.
_SOURCES: tuple[
    tuple[Callable[[str, str, Change], tuple[Path, str]], str, str, str, int | None], ...
] = (
    (change_sql, "category", "Home, filters, place", "Kind of a place", _CATEGORY_LENGTH),
    (change_sql, "place", "Search, place", "Name of a sample place, also searched", _PLACE_LENGTH),
    (change_sql, "curated_place", "Explore, search, place", "Name of a place", _PLACE_LENGTH),
    (change_page, "account_deletion", "Web page: delete account", "Text of the page", None),
    (change_page, "legal", "Web pages: terms, privacy", "Note at the top, links below", None),
    (change_document, "terms", "Web page: Terms of Use", "Legal text. Keep the meaning", None),
    (change_document, "privacy", "Web page: Privacy Policy", "Legal text. Keep the meaning", None),
)


def collect_rows() -> Iterator[dict[str, str]]:
    """Yield one row per text, with empty columns for the reviewer."""
    for source, name, screen, context, limit in _SOURCES:
        texts: dict[str, dict[str, str]] = {}
        for language in ("en", *TRANSLATIONS):
            texts[language] = {}
            source(name, language, partial(_keep, texts[language]))
        for key, english in texts["en"].items():
            yield {
                **dict.fromkeys(COLUMNS, ""),
                "key": key,
                "screen": screen,
                "context": context,
                "max_length": str(limit or ""),
                "english": _as_cell(english),
                "sinhala_current": _as_cell(texts["si"][key]),
                "tamil_current": _as_cell(texts["ta"][key]),
                "reviewer_notes": _NOTES.get(name, ""),
            }


def _keep(texts: dict[str, str], key: str, text: str) -> str:
    texts[key] = text
    return text


def _as_cell(text: str) -> str:
    return f" {text}" if _FORMULA.match(text) else text


def to_csv() -> str:
    """Return the review file. The mark at the start tells Excel that it is UTF-8."""
    output = io.StringIO()
    writer = csv.DictWriter(output, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(collect_rows())
    return "﻿" + output.getvalue()


def check(rows: list[dict[str, str]]) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Return the suggestions by language and key, and everything that is wrong with them."""
    known = {row["key"]: row for row in collect_rows()}
    accepted: dict[str, dict[str, str]] = {language: {} for language in TRANSLATIONS}
    problems = []
    seen = set()
    for row in rows:
        key = row.get("key") or ""
        if key not in known or key in seen:
            problems.append(f"{key or '(empty)'}: the key is unknown or appears twice")
            continue
        seen.add(key)
        for language, name in TRANSLATIONS.items():
            text = (row.get(f"{name}_suggested") or "").strip()
            if not text:
                continue
            problems += [f"{key}, {name}: {why}" for why in _problems_of(known[key], text)]
            accepted[language][key] = text
    return accepted, problems


def _problems_of(row: dict[str, str], text: str) -> Iterator[str]:
    if sorted(_FIXED.findall(text)) != sorted(_FIXED.findall(row["english"])):
        yield "placeholders, link addresses and ** must be the same as in English"
    if "\n" in text:
        yield "must be one line"
    if row["max_length"] and len(text) > int(row["max_length"]):
        yield f"{len(text)} characters, but only {row['max_length']} fit"
    if row["key"].startswith(("category.", "place.")) and "'" in text:
        yield "must not contain the sign '"
    # Hosted databases have run the migration already, so changing it would change nothing there.
    if row["key"].startswith("curated_place."):
        yield "comes from an applied migration; correct it with a new one"
    if row["key"].startswith("legal.") and "|" in text:
        yield "must not contain the sign |"


def apply(suggestions: dict[str, dict[str, str]]) -> int:
    """Write the suggestions into the files and return how many texts changed."""
    count = 0

    def change_to(wanted: dict[str, str]) -> Change:
        def change(key: str, text: str) -> str:
            nonlocal count
            new = wanted.get(key, text)
            count += new != text
            return new

        return change

    for source, name, *_ in _SOURCES:
        for language, wanted in suggestions.items():
            path, content = source(name, language, change_to(wanted))
            path.write_text(content, encoding="utf-8", newline="\n")
    return count


def main(arguments: list[str]) -> str | None:
    """Run a command and return what went wrong, if anything."""
    match arguments:
        case ["export"] | ["export", _]:
            target = Path(arguments[1]) if len(arguments) > 1 else REVIEW_FILE
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(to_csv(), encoding="utf-8", newline="")
            print(f"Wrote {target}")
            return None
        case ["import", name]:
            with Path(name).open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            suggestions, problems = check(rows)
            if not rows or problems:
                return "\n".join(["Nothing was changed.", *(problems or ["The file is empty."])])
            print(f"Changed {apply(suggestions)} texts. Run the export and the tests now.")
            return None
        case _:
            return "Usage: i18n_review.py export [file] | import <file>"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
