# The match rule

Decided 15 December 2026, before any retriever was written. The code is
`contract_search/scoring.py`; the hand-worked cases are `tests/test_scoring.py`.

## The rule

1. A retriever returns passages in ranked order. A passage is a stretch of one
   contract: a file and a character range.
2. Walk down the ranking and keep text until the **budget** is reached. The budget
   is a number of characters. Text already kept is not counted twice, and the
   passage that crosses the budget is cut to fit.
3. **Recall** for a question = marked characters that were kept ÷ marked characters.
4. A question is a **hit** when at least half its marked characters were kept.
5. The result for a set of questions is the average recall and the share of hits,
   each question counting once.

## Why this rule

- **Partial credit is needed.** 29% of questions have more than one marked passage,
  often thousands of characters apart. A yes-or-no "found the passage" rule cannot
  describe them.
- **Exact boundaries cannot be trusted.** 0.7% of marked passages start or end
  mid-word, so the rule counts characters and never compares boundaries.
- **A fixed budget keeps the comparison fair.** Counting "top five passages" would
  reward large passages: five passages of 5,000 characters hold ten times the text
  of five passages of 500. With a budget every method is judged on the same amount
  of text, which is also what a prompt can hold.
- **Repeated text is free.** Overlapping passages are common when contracts are cut
  with overlap. A real prompt would include the repeated text once, so the budget
  counts it once.
- **No precision figure.** With the amount of kept text fixed, precision is recall
  times a constant for each question, so it adds nothing.

## Alternatives rejected

- **Top-five hit rate.** Simple, but unfair across passage sizes (above).
- **Hit when any one marked passage is touched.** Too lenient: a single shared
  character would count, and a multi-part answer would look complete.
- **Hit only when everything is found.** Too strict for answers in 18 places.

## The budget: 2,000 characters

Decided 15 December 2026, before any real search method was measured. It is
`BUDGET` in `contract_search/scoring.py`.

- **Big enough to be fair.** The marked text is under 1,791 characters for 95% of
  questions, so a perfect search could return the whole answer for almost all of
  them.
- **Small enough to be a test.** It is about 5% of a typical contract (the median
  contract is about 37,000 characters), so the search has to choose well.

Results at 1,000 and 5,000 are printed next to it on tuning contracts, only to see
whether a conclusion depends on the limit. The headline is always 2,000.

## What is not decided yet

- **Intervals.** Stage 3 adds 95% intervals. Questions from one contract are
  related, so the resampling will draw whole contracts.

## Known limits

- The half-way threshold for a hit is a convention. Recall is the primary number.
- A hit does not mean the retrieved text is enough to answer the question; stage 4
  measures answers.
- Marked passages are what the lawyers highlighted. Text that also answers the
  question but was not highlighted scores nothing.
