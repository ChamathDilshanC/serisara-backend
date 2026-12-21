"""
Module: test_i18n_review.py

Description:
    Tests of the review file for the Sinhala and Tamil texts, on a copy of the real files.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import csv
import json
import shutil
from pathlib import Path

import pytest

from scripts import i18n_review

FILES = (
    *(Path("app/api/pages") / f"{name}.json" for name in ("account_deletion", "legal")),
    *(Path("legal") / f"{name}{end}" for name in ("terms", "privacy") for end in (".md",)),
    *(
        Path("legal") / f"{name}.{code}.md"
        for name in ("terms", "privacy")
        for code in ("si", "ta")
    ),
    Path("supabase/migrations/20261221150100_curated_places.sql"),
    Path("supabase/seed.sql"),
)


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for file in FILES:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(i18n_review.ROOT / file, tmp_path / file)
    monkeypatch.setattr(i18n_review, "ROOT", tmp_path)
    return tmp_path


def review(folder: Path, changes: dict[str, dict[str, str]]) -> str:
    """Write a reviewed file with the given cells and return its path."""
    rows = [row | changes.get(row["key"], {}) for row in i18n_review.collect_rows()]
    path = folder / "reviewed.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, i18n_review.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return str(path)


def contents(folder: Path) -> list[bytes]:
    return [(folder / file).read_bytes() for file in FILES]


def test_the_committed_file_is_up_to_date() -> None:
    """If this fails, run: uv run python scripts/i18n_review.py export"""
    committed = i18n_review.REVIEW_FILE.read_text(encoding="utf-8").splitlines()
    assert committed == i18n_review.to_csv().splitlines()


def test_a_file_without_suggestions_changes_nothing(copy: Path) -> None:
    before = contents(copy)
    assert i18n_review.main(["import", review(copy, {})]) is None
    assert contents(copy) == before


def test_suggestions_reach_every_kind_of_file(copy: Path) -> None:
    path = review(
        copy,
        {
            "category.beach": {"sinhala_suggested": " වෙරළ තීරය "},
            "place.002": {"sinhala_suggested": "ඇල්ල ගල"},
            "web.legal.other_terms": {"tamil_suggested": "விதிமுறைகள்"},
            "legal.privacy.001": {"sinhala_suggested": "පෞද්ගලිකත්වය"},
            "legal.privacy.018.1": {"tamil_suggested": "மின்னஞ்சல்"},
            "legal.terms.017": {
                "sinhala_suggested": "[නියම](https://maps.google.com/help/terms_maps/)"
            },
        },
    )
    assert i18n_review.main(["import", path]) is None
    seed = (copy / FILES[-1]).read_text("utf-8")
    assert "('beach', 'Beach', 'වෙරළ තීරය', 'கடற்கரை'," in seed
    assert "'Ella Rock', 'ඇල්ල ගල', 'எல்லா பாறை', 'hike'," in seed
    page = json.loads((copy / "app/api/pages/legal.json").read_text("utf-8"))
    assert page["ta"]["other_terms"] == "விதிமுறைகள்"
    assert (copy / "legal/privacy.si.md").read_text("utf-8").startswith("# පෞද්ගලිකත්වය\n")
    assert "\n| மின்னஞ்சல் | " in (copy / "legal/privacy.ta.md").read_text("utf-8")
    assert "\n- [නියම](https://maps" in (copy / "legal/terms.si.md").read_text("utf-8")
    # English is never changed by a reviewer.
    assert (copy / "legal/terms.md").read_bytes() == (
        Path(__file__).parents[2] / "legal/terms.md"
    ).read_bytes()


@pytest.mark.parametrize(
    ("key", "text", "reason"),
    [
        ("legal.terms.003", "දිනය", "placeholders, link addresses"),
        ("legal.terms.017", "[නියම](https://example.com/)", "placeholders, link addresses"),
        ("category.beach", "අ" * 81, "only 80 fit"),
        ("category.beach", "it's", "must not contain the sign '"),
        ("place.002", "it's", "must not contain the sign '"),
        ("place.002", "අ" * 121, "only 120 fit"),
        ("curated_place.015", "ඇල්ල", "correct it with a new one"),
        ("legal.privacy.018.1", "a | b", "must not contain the sign |"),
        ("web.legal.other_terms", "a\nb", "must be one line"),
    ],
)
def test_a_wrong_suggestion_stops_everything(copy: Path, key: str, text: str, reason: str) -> None:
    before = contents(copy)
    good = {"category.hike": {"tamil_suggested": "நடைபயணம்"}}
    message = i18n_review.main(["import", review(copy, good | {key: {"sinhala_suggested": text}})])
    assert message is not None
    assert f"{key}, sinhala: " in message
    assert reason in message
    assert contents(copy) == before


def test_the_file_holds_every_curated_place() -> None:
    rows = {row["key"]: row for row in i18n_review.collect_rows()}
    curated = [row for key, row in rows.items() if key.startswith("curated_place.")]
    assert len(curated) == 32
    assert rows["curated_place.013"]["english"] == "Adam's Peak"
    assert {row["reviewer_notes"] for row in curated} == {
        "Sinhala reviewed on 2026-12-21, needs Tamil review"
    }


def test_unknown_and_repeated_keys_are_refused() -> None:
    rows = list(i18n_review.collect_rows())
    _, problems = i18n_review.check([rows[0], rows[0], {"key": "made.up"}])
    assert len(problems) == 2


def test_cells_never_look_like_a_formula(monkeypatch: pytest.MonkeyPatch) -> None:
    assert i18n_review._as_cell("+ 5") == " + 5"
    cells = [value for row in i18n_review.collect_rows() for value in row.values()]
    assert not [cell for cell in cells if cell.startswith(("=", "+", "-", "@"))]


def test_usage_is_shown() -> None:
    assert str(i18n_review.main([])).startswith("Usage")
