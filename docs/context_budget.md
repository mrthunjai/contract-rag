# The context budget: what is dropped, and what that costs

16 December 2026. One page. The rule and the budget were fixed in
`docs/answer_rule.md` before any answer existed; the measurements are in
`docs/log.md`; the settings are in `contract_search/chosen_answers.py`.

## The problem

A model answers a question about one contract. It can be shown the whole contract,
or a part of it picked by the search. Showing less costs less per question. The
risk is that the part left out held the answer.

## What the model is shown

| Part | Size |
|---|---|
| Instructions | one fixed text, the same for every question |
| Contract text | **12,000 characters**, picked by the search |
| Question | as the benchmark words it |
| Reply | at most 1,000 tokens |

Together about 4,800 tokens read and 210 written per question. 12,000 characters
is a third of the median test contract (36,275 characters). 17 of the 139 test
contracts are shorter than that and fit inside it.

The size was picked on tuning contracts by a rule written beforehand: the smallest
size not below the largest by more than chance. 5,000 characters was 5.3 points
lower on the correct rate [-7.7, -2.9] and 2,000 was 11.7 lower, so 12,000 stayed.

## What is dropped on overflow

- **Contract text.** Passages are taken in the search's ranked order until 12,000
  characters are kept. The passage that crosses the limit is cut to fit.
  Everything ranked lower is dropped: not summarised, not sent. The model sees
  the kept stretches in contract order with a `[...]` line where text is missing.
- **The reply.** A reply still unfinished at 1,000 tokens is cut off and counted
  as a failed answer. That was 7 of Sonnet's 2,415 test answers.
- **Nothing else overflows.** The longest contract (338,000 characters) fits the
  model whole, so the whole-contract baseline drops nothing.

**How often the dropped text held the answer** (1,224 test questions that have an
answer, Sonnet 5.5):

| The 12,000 characters shown | Questions | Correct from excerpts | Correct from the whole contract |
|---|---|---|---|
| held at least half the marked answer | 975 (79.7%) | 73.8% | 74.5% |
| did not | 249 (20.3%) | 3.2% | 39.8% |

When the search kept the answer, the excerpts did as well as the whole contract.
The loss is the 249 questions where the search dropped it. There the model either
refused (48.6%, the honest reply to what it saw, but graded a wrong refusal) or
quoted other text (47.8%). A better search is the only way to win those back;
a better prompt cannot.

## The trade, measured once on the test contracts

139 contracts never used for any choice; 1,224 questions with an answer and 1,191
whose contract has no such clause. Prices are list prices on 15 December 2026.

| Setup | Correct | Wrong refusal | Made up | Cost per question |
|---|---|---|---|---|
| Sonnet 5.5, 12,000 characters | 59.5% [56.1, 62.9] | 21.4% | 16.3% | $0.0117 |
| Sonnet 5.5, whole contract | 67.4% [64.2, 70.5] | 15.4% | 19.8% | $0.0523 sent fresh; $0.0079 as run |
| Haiku 5.5, 12,000 characters | 54.6% [50.9, 58.6] | 26.5% | 14.9% | $0.0006 |
| Haiku 5.5, whole contract | 63.1% [59.6, 66.5] | 18.5% | 22.7% | $0.0026 sent fresh; $0.0005 as run |

"Sent fresh" is the same questions with every one paying full price for its
contract. "As run" is the test run, where about 17 questions per contract were
asked back to back and the contract was re-read from the cache at a small
fraction of the price.

**The trade recorded.** With Sonnet, excerpts give up 7.9 points of correct
answers [+5.7, +10.1] and cost $0.0117 a question where the whole contract sent
fresh costs $0.0523: a little over a fifth of the price. That is the choice
when questions arrive one at a time or are spread over many contracts.

**When there is no trade.** From about 7 questions on a contract of average
length, asked within the cache's five minutes, the whole contract is both cheaper
and more accurate. Longer contracts need more questions to get there.

**More text also means more made-up answers.** The whole contract raises the
made-up rate by 3.5 points on Sonnet [+2.2, +4.8] and 7.8 on Haiku. Where a false
"found" is the costly mistake, that counts against it.

**The cheaper model with more text.** Haiku with the whole contract is correct 3.6
points more often than Sonnet with excerpts [+1.0, +6.2] at a fifth of the fresh
price, but makes up 6.4 points more [+4.2, +8.5]. This was seen on tuning before
the test run; the interval was worked out after it and was not a planned
comparison.

## Limits

- **One contract per question.** Every question names its contract. Questions
  across many contracts cannot use the whole-contract route at all.
- **The search's own mistakes are inside these numbers.** It picked the wrong
  contract for 59 of the 2,415 test questions; both setups then answered from it.
- **The grading is strict.** "Correct" needs quotes covering half the text the
  lawyers marked. With excerpts, Sonnet quoted from the right place on 72.8% of
  the questions that have an answer, and quoted enough of it on 59.5%.
- **"Made up" rests on the labels.** It includes answers that quote a related
  clause the lawyers filed under another clause type. Not checked by hand on the
  test contracts.
- **Public contracts.** The models may have seen these SEC filings in training.
- **Not measured.** Thinking switched on, other models, other sizes on the test
  contracts, and the batch price (half, for answers that can wait).
