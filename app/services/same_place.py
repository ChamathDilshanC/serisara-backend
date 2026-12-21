"""
Module: same_place.py

Description:
    Decides whether two entries of maps mean the same place.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import math
import re
import unicodedata
from collections.abc import Iterable
from difflib import SequenceMatcher
from typing import NamedTuple

_EARTH_RADIUS_M = 6_371_000.0
_NEAR_M = 150
SAME_NAME_M = 1_000
_SIMILAR = 0.85
# Joiners only change how Sinhala letters are drawn. Vowel signs are no letters to Python.
_IGNORED = re.compile(r"[\u200c\u200d'\u2019.]")
_SEPARATORS = re.compile(r"[\s\-_,/()&:;\"]+")


class Entry(NamedTuple):
    """A place with all of its names."""

    lat: float
    lng: float
    names: frozenset[str]


def entry(lat: float, lng: float, names: Iterable[str | None]) -> Entry:
    """Build an entry whose names can be compared."""
    return Entry(lat, lng, frozenset(filter(None, (_plain(name) for name in names if name))))


def distance_m(lat: float, lng: float, other_lat: float, other_lng: float) -> float:
    """Return the distance along the surface."""
    lat1, lat2 = math.radians(lat), math.radians(other_lat)
    half_lng = math.radians(other_lng - lng) / 2
    chord = (
        math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(half_lng) ** 2
    )
    return 2 * _EARTH_RADIUS_M * math.asin(math.sqrt(chord))


def is_same_place(one: Entry, other: Entry, *, same_name_m: float = SAME_NAME_M) -> bool:
    """Compare two entries: close together with similar names, or a bit apart with equal ones."""
    apart = distance_m(one.lat, one.lng, other.lat, other.lng)
    if apart <= same_name_m and one.names & other.names:
        return True
    return apart <= _NEAR_M and any(_similar(a, b) for a in one.names for b in other.names)


def _plain(name: str) -> str:
    text = _IGNORED.sub("", unicodedata.normalize("NFC", name)).casefold()
    return _SEPARATORS.sub(" ", text).strip()


def _similar(one: str, other: str) -> bool:
    """Compare spellings, and find a short name inside a long one."""
    words, more_words = sorted((set(one.split()), set(other.split())), key=len)
    # A single common word such as "temple" says nothing.
    if len(words) > 1 and words <= more_words:
        return True
    return SequenceMatcher(None, one, other).ratio() >= _SIMILAR
