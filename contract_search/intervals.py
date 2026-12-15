"""How sure is a number? A 95% interval by redrawing contracts.

A result such as "53.9% recall" was measured on one particular set of
contracts. A different set would give a slightly different number. The
interval says how different: the range the number would mostly stay inside if
the contracts were drawn again.

How it is worked out (the method is called a bootstrap):

1. Draw as many contracts as there are, at random, from the contracts
   themselves, allowing repeats. Some contracts come up twice, some not at all.
2. Work out the average over the questions of the drawn contracts.
3. Do this 2,000 times, sort the 2,000 averages, and cut off the lowest 2.5%
   and the highest 2.5%. What is left is the 95% interval.

Whole contracts are drawn, not single questions, because questions about the
same contract succeed or fail together. Drawing single questions would treat
them as unrelated and make the interval too narrow.

To compare two methods, give this the per-question difference (method A minus
method B). If the interval for the difference does not contain zero, the gap
is more than chance.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

DRAWS = 2_000
SEED = 0


def interval(
    values: Sequence[float],
    contracts: Sequence[str],
    draws: int = DRAWS,
    seed: int = SEED,
) -> tuple[float, float, float]:
    """(average, low end, high end) of one value per question.

    `contracts[i]` is the contract question i is about. The seed is fixed so
    the same inputs always give the same interval.
    """
    if not values or len(values) != len(contracts):
        raise ValueError("need one contract for each value, and at least one value")
    if draws < 40:
        raise ValueError("too few draws to cut off 2.5% at each end")

    totals: dict[str, list[float]] = {}
    for value, contract in zip(values, contracts):
        entry = totals.setdefault(contract, [0.0, 0])
        entry[0] += value
        entry[1] += 1
    per_contract = [totals[name] for name in sorted(totals)]

    rng = random.Random(seed)
    averages = []
    for _ in range(draws):
        drawn = rng.choices(per_contract, k=len(per_contract))
        averages.append(sum(d[0] for d in drawn) / sum(d[1] for d in drawn))
    averages.sort()
    cut = int(draws * 0.025)
    return sum(values) / len(values), averages[cut], averages[draws - 1 - cut]


def excludes_zero(low: float, high: float) -> bool:
    """True when a difference's interval lies wholly on one side of zero."""
    return low > 0 or high < 0
