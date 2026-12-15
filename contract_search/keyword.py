"""Keyword search, written from scratch (the method is called BM25).

The idea: a passage is a good match for a question when it contains the
question's words. Three adjustments turn that into a score.

1. Rare words count for more. "the" is in almost every passage, so finding it
   says nothing; "indemnify" is in few, so finding it says a lot. This weight
   is called IDF (inverse document frequency).
2. Repeats count, but less each time. A passage that says "terminate" three
   times is a better match than one that says it once, yet not three times
   better. K1 sets how quickly extra repeats stop mattering.
3. Long passages are marked down. A long passage contains more words by
   chance. B sets how strongly length is held against it.

Score of a passage = sum, over each different word in the question, of

    idf(word) * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / average_length))

where tf is how many times the word is in the passage, and length is the
passage's word count.

To make this fast the index is "inverted": instead of storing the words of
each passage, it stores, for each word, the list of passages that contain it.
A search then only visits passages that share a word with the question.
"""

from __future__ import annotations

import heapq
import math
import re
from array import array
from bisect import bisect_left
from collections import Counter
from collections.abc import Sequence

# The usual starting values. Neither has been tuned.
K1 = 1.2
B = 0.75

_WORD = re.compile(r"[^\W_]+")


def words(text: str) -> list[str]:
    """Lower-case the text and split it into runs of letters and digits."""
    return _WORD.findall(text.casefold())


class KeywordIndex:
    """Passages prepared for keyword search. Passages are known by their position."""

    def __init__(self, passages: Sequence[str]) -> None:
        self.size = len(passages)
        lengths: list[int] = []
        # word -> (passages containing it in rising order, count in each)
        counts: dict[str, tuple[array, array]] = {}
        for number, passage in enumerate(passages):
            passage_words = words(passage)
            lengths.append(len(passage_words))
            for word, count in Counter(passage_words).items():
                if word not in counts:
                    counts[word] = (array("i"), array("i"))
                counts[word][0].append(number)
                counts[word][1].append(count)

        average = sum(lengths) / self.size if self.size else 0.0
        # word -> (passages containing it, that word's score in each passage)
        self._postings: dict[str, tuple[array, array]] = {}
        for word, (numbers, word_counts) in counts.items():
            idf = math.log(
                1 + (self.size - len(numbers) + 0.5) / (len(numbers) + 0.5)
            )
            scores = array(
                "d",
                (
                    idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * lengths[n] / average))
                    for n, tf in zip(numbers, word_counts)
                ),
            )
            self._postings[word] = (numbers, scores)

    def search(
        self, query: str, top: int, first: int = 0, last: int | None = None
    ) -> list[tuple[int, float]]:
        """The `top` best passages as (position, score), best first.

        `first` and `last` limit the search to passages first..last-1, which is
        how a search is kept inside one contract. Passages that share no word
        with the query are never returned. Equal scores go to the earlier
        passage, so the same search always gives the same answer.
        """
        if last is None:
            last = self.size
        totals: dict[int, float] = {}
        for word in sorted(set(words(query))):
            posting = self._postings.get(word)
            if posting is None:
                continue
            numbers, scores = posting
            if first > 0 or last < self.size:
                low, high = bisect_left(numbers, first), bisect_left(numbers, last)
                numbers, scores = numbers[low:high], scores[low:high]
            for number, score in zip(numbers, scores):
                totals[number] = totals.get(number, 0.0) + score
        return heapq.nlargest(top, totals.items(), key=lambda item: (item[1], -item[0]))
