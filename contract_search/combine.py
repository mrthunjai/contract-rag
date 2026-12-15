"""Combine several rankings of the same passages into one.

Keyword search and embedding search each give a ranked list. Their scores
cannot be added up, because they are on different scales (a keyword score may
be 30, an embedding score is at most 1). So only the places are used: a
passage earns points for its place in each list, and the points are added.

    points from one list = 1 / (FUSION_K + place),   place 1 = best

A passage near the top of both lists beats one that is top of one list and
far down the other. FUSION_K sets how much the very top places count over
the ones just below; 60 is the value from the paper that introduced the
method (reciprocal rank fusion) and has not been tuned here. A passage missing
from a list earns nothing from that list.
"""

from __future__ import annotations

from collections.abc import Sequence

FUSION_K = 60


def fuse(rankings: Sequence[Sequence[int]]) -> list[int]:
    """One ranking from several, best first. Equal points go to the lower number."""
    points: dict[int, float] = {}
    for ranking in rankings:
        for place, number in enumerate(ranking, start=1):
            points[number] = points.get(number, 0.0) + 1 / (FUSION_K + place)
    return sorted(points, key=lambda number: (-points[number], number))
