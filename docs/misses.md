# Ten misses, and why each failed

Written 15 December 2026, after the test run. All ten come from the **tuning**
contracts, so the test contracts stay unread for later stages.

A miss is a question where the chosen setup returned less than half of the marked
text within 2,000 characters. On the tuning questions 915 of 2,818 are misses, and
595 of those found none of the marked text. Ten were drawn at random with a fixed
seed (`.venv/bin/python -m contract_search.misses`), not hand-picked.

Reminder of the chosen setup: keyword search finds the contract; embedding search
ranks the passages inside it (the "first search"); the reranker reads the first 25
and re-orders them; the first 2,000 characters are returned, which is about four
passages.

## The ten

| # | Question | What happened | Cause |
|---|---|---|---|
| 1 | Most favored nation clause? | The marked passage, about price increases applying equally, was 48th of 70 in the first search. The reranker never read it. | First search |
| 2 | Audit rights? | Answer in two places, 1,827 characters over five passages. Four were placed 37th to 177th of 233. One reached 6th after reranking, just outside the budget. | First search |
| 3 | Change of control? | A 249,000-character contract in 675 passages. The three marked places were 51st, 85th and beyond 200th. The contract says "Transfer ... merger or consolidation", not "change of control". | First search |
| 4 | Audit rights? | The first search placed the right passage 2nd. The reranker moved it down to 8th, outside the budget. The passage is about keeping records, and the reranker did not treat that as audit rights. | Reranker |
| 5 | Exceptions to competitive restrictions? | Both marked passages were read by the reranker (9th and 20th) and left at 6th and 19th. | Reranker |
| 6 | Minimum commitment? | The marked passages ("undertakes to order at least [***]% of the Annual Forecast") were 77th, 100th and 126th of 128: almost last. General boilerplate came first. | First search |
| 7 | Duration of warranties? | The marked passage, a 15-day period for claims about quality, was 17th and the reranker left it there. | Reranker |
| 8 | Governing law? | Found 42%. The marked clause was cut in two by a passage boundary. The first half was returned first; the second half ended up 9th. | Cut through the answer |
| 9 | Minimum commitment? | 2,731 marked characters in three places, more than the budget can hold. The passages were 41st to 108th of 128. | First search, and a long answer |
| 10 | Anti-assignment clause? | Found 38%. The main clause was returned first and in full. A second marked place, about share options not being assignable, was 32nd. | Second place missed |

Step 1 found the right contract in all ten.

## What the ten have in common

- **Five of ten failed in the first search** (1, 2, 3, 6, 9): the passage never
  reached the reranker's 25. The question names a legal idea ("most favored
  nation", "minimum commitment", "change of control") and the contract expresses
  it in other words, or in numbers and percentages.
- **Three of ten were reranker failures** (4, 5, 7): it read the right passage and
  did not move it into the budget, and in one case moved it out. This reranker
  learned from web searches, not contracts.
- **Two of ten are near misses** (8, 10): the main answer was returned first, but
  under half of everything the lawyers marked. A reader would probably be
  satisfied. The scoring rule counts them as misses and that is left as it is.

## The same question across all 915 misses

Checked for every miss, not just the ten (the first search's first 25 passages
against the marked text):

| | Misses | Share |
|---|---|---|
| Under half the marked text was in the first 25: no reranker could have saved it | 558 | 61% |
| ... of which none of it was there | 333 | 36% |
| At least half was in the first 25 but did not end up inside the budget | 357 | 39% |

So about three misses in five are first-search failures and two in five are
reranker or budget failures, close to the 5-to-3 split in the ten. Across all
tuning questions, at least half the marked text is within the first 25 passages
for 80.2%. That is the most any reranker could reach at this depth; the chosen
setup reaches a 67.5% hit rate.

Answers in several places are harder: 42% of misses have more than one marked
place, against 22% of hits. For 89 misses the marked text is longer than the whole
budget.

## A defect found while reading

Two of the ten (7 and 9) had a passage of 13 or 17 characters near the top of the
results: "he Agreement." and "ith the Contract." These are tails left when a
sentence longer than 500 characters is cut every 500 characters. 1,784 of the
69,626 passages (2.6%) are under 40 characters, and 1,168 of those start with a
lower-case letter. They cost little of the budget but they take places in the
reranker's 25 and they are noise in what a reader would see.

## What this suggests for later work

None of this was acted on: the setup was fixed before the test run, and the test
contracts cannot be used to choose anything again. Listed in the order the numbers
suggest:

1. **The first search is the bigger problem** (61% of misses). Candidates: a
   stronger or legal-domain embedding model; rewriting the question into the words
   contracts use before searching; reading deeper than 25 with a faster reranker.
2. **The reranker** (39%). A reranker tuned on contract language, taking care that
   it has not been trained on these contracts.
3. **Cutting.** Join a short tail to the passage before it, and avoid cutting
   inside a clause where possible (miss 8).

Any of these would need a fresh set of unseen contracts to be measured honestly.
