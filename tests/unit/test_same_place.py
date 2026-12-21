"""
Module: test_same_place.py

Description:
    Which entries of two maps count as one place.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import pytest

from app.services.same_place import distance_m, entry, is_same_place

# One degree of latitude is about 111 km.
METRE = 1 / 111_195


def test_distance():
    assert distance_m(6.9271, 79.8612, 7.2906, 80.6337) == pytest.approx(94_300, rel=0.01)
    assert distance_m(7, 80, 7, 80) == 0


@pytest.mark.parametrize(
    ("ours", "theirs", "apart_m", "same"),
    [
        # Two spellings in OpenStreetMap of the same bridge.
        (["Demodara Nine Arch Bridge"], ["Demodora Nine Arch Bridge"], 60, True),
        (["Temple of the Tooth"], ["Sri Dalada", "Temple of the Sacred Tooth Relic"], 100, True),
        (["Diyaluma Falls", "දියලුම ඇල්ල"], ["දියලුම ඇල්ල"], 140, True),
        (["St. Paul's Church"], ["St Pauls Church"], 10, True),
        # A large area whose two entries have their point at different corners.
        (["Horton Plains National Park"], ["Horton Plains National Park"], 900, True),
        (["Horton Plains National Park"], ["Horton Plains National Park"], 1_100, False),
        # Similar names are the same place only close together.
        (["Hantana 1"], ["Hantana 2"], 2_800, False),
        (["Demodara Nine Arch Bridge"], ["Demodora Nine Arch Bridge"], 200, False),
        (["Ella Rock"], ["Little Adam's Peak"], 20, False),
        # One common word is not enough.
        (["Temple"], ["Rawana Ella Temple"], 20, False),
        ([], [], 0, False),
    ],
)
def test_same_place(ours, theirs, apart_m, same):
    one = entry(6.9, 81.0, ours)
    other = entry(6.9 + apart_m * METRE, 81.0, theirs)
    assert is_same_place(one, other) is same
    assert is_same_place(other, one) is same
