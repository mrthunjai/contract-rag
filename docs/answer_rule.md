# The answer rule and the prompt budget

Agreed 15 December 2026, and committed before any model had produced an answer.
The grading code is `contract_search/answers.py`; the hand-worked cases are
`tests/test_answers.py`.

## What is being measured

A model reads text from one contract and answers a question about it. Stage 3
measured whether the search returns the right text. This stage measures whether
the answer is right, what it costs, and whether the model admits it when the
contract has no such clause.

## The reply the model must give

Three things, as JSON:

- `found`: true if the contract has what the question asks about, false if not.
- `quotes`: the exact contract text the answer rests on, copied word for word.
- `answer`: a short answer in the model's own words.

Only `found` and `quotes` are graded. The quotes make the answer checkable without
a human or a second model judging it.

**Changed 15 December 2026, on tuning contracts, before the comparison that picks
the size:** the model now writes the three in the order `quotes`, `answer`, `found`.
A model writes its reply left to right. With `found` first and thinking off, it set
the flag before writing its answer, and in 10 of 19 made-up outcomes read by hand
the answer said "no" while the flag said found. What is graded, and how, is
unchanged.

## The grading rule

1. Each quote is looked up in the contract. Runs of white space count as one
   space; nothing else may differ. A quote under 20 characters, or one that is not
   in the contract, earns nothing and is counted as "not located".
2. A quote that appears in more than one place is credited to the place sharing
   the most characters with the marked text (a tie goes to the earliest).
3. **Recall** = marked characters inside located quotes ÷ marked characters.
   **Precision** = those same characters ÷ characters in located quotes.
4. A question that has an answer ends in one of:
   - **correct**: the model said found, and recall is at least a half;
   - **wrong text**: the model said found, and recall is under a half;
   - **wrong refusal**: the model said not found.
5. A question whose contract has no such clause ends in one of:
   - **correct refusal**: the model said not found;
   - **made up**: the model said found.
6. A reply that is not the agreed JSON is **unreadable** and counts against the
   model in either case. A reply cut off at the answer allowance is unreadable.

**Headline numbers**, each with a 95% interval from redrawing whole contracts:

| Number | Questions it is taken over |
|---|---|
| Correct rate | those with an answer |
| Wrong-refusal rate | those with an answer |
| Made-up rate | those with no answer |

Reported next to them, never as the headline: mean recall and precision, the share
of quotes not located, unreadable replies, and tokens and cost per question.

**Added 15 December 2026, after the first 22-question pilot and before any
comparison run:** a second column, the **right-place rate**, over the questions
with an answer. A reply is in the right place when the model said found and its
quotes share at least one character with the marked text. Reading the pilot's
answers showed replies that quoted the two key sentences of a clause where the
lawyers had marked the whole of it (3,419 characters), which the half-the-text line
counts as wrong text. The right-place rate separates "pointed at the right clause"
from "quoted half of everything marked". It is always at least the correct rate.
The headline numbers and the choice rule are unchanged and do not use it.

### Why this rule

- **A half, as in stage 3.** A question was a retrieval hit when half its marked
  text was returned. Using the same line means "correct" can be compared directly
  with the retrieval hit rate: the model cannot quote what it was not shown.
- **Exact quotes only.** If changed wording counted, a model could be credited for
  text that is not in the contract. A made-up quote is the failure this is meant
  to catch.
- **Twenty characters.** "the Agreement" appears hundreds of times in a contract.
  A quote that short points nowhere.
- **Two error rates, not one score.** Making a model more willing to refuse lowers
  made-up answers and raises wrong refusals. One combined number would hide that
  trade.
- **Precision is shown but does not decide "correct".** The answer allowance
  already limits how much can be quoted, and the marked text is sometimes narrower
  than a fair reader's answer.

### Known weaknesses of the rule

- A repeated quote is placed where the labels say the answer is. That favours the
  model slightly; how often it happens will be reported.
- "No answer" rests on the lawyers having found no clause. If they missed one, a
  right answer is counted as made up.
- The short answer in the model's own words is not graded at all.

## The prompt budget

Every prompt has four parts. Three are fixed; the passages are what is compared.

| Part | Allowance | Reason |
|---|---|---|
| Instructions | One fixed text, at most 400 tokens | The same for every question and every budget, so it cannot explain a difference. |
| Question | As written, at most 100 tokens | The longest benchmark question is 323 characters. |
| Contract text | **Compared: 2,000, 5,000 or 12,000 characters** | See below. |
| Answer | 1,000 tokens | 99% of marked answers are under 3,500 characters, which is about 1,000 tokens. Only half must be quoted to be correct. |

**The contract text is set in characters, not tokens.** The search and the stage 3
scorer work in characters, and a character count can be checked without any model.
The token count of every prompt is measured from the model's own usage report and
shown in the results; it is not assumed.

**The three sizes:**

- **2,000 characters** (roughly 550 tokens): the stage 3 budget, where the search
  returned 63.9% of the marked text on the test contracts.
- **5,000 characters** (roughly 1,400 tokens): the larger budget stage 3 reported
  beside it.
- **12,000 characters** (roughly 3,400 tokens): about everything the reranker
  reads, 25 passages of up to 500 characters.

**What gets dropped when the text does not fit.** Passages are taken in ranked
order until the allowance is full. Text already included is not counted twice, and
the passage that crosses the limit is cut to fit. Everything ranked lower is
dropped. This is the same rule the stage 3 scorer used, so the prompt holds exactly
the text that scorer counted. The kept text is shown to the model in contract
order, with a marker between stretches that are not next to each other.

**The whole-contract baseline.** The same instructions, question and answer
allowance, with the entire contract in place of the passages. The longest contract
is about 338,000 characters, which fits, so nothing is dropped.

## How the budget is chosen, and how the test contracts are used

1. The three sizes are compared on a sample of the tuning contracts: contracts
   drawn at random with a fixed seed until they hold about 500 questions with an
   answer, plus their no-answer questions.
2. **The choice rule, fixed now:** take the smallest size whose correct rate is not
   below the largest size's by more than chance (the 95% interval of the paired
   difference includes zero).
3. The chosen size and the whole-contract baseline are each run **once** on the
   test contracts. The size, the instructions and the model settings are committed
   before that run.

**Chosen 15 December 2026: 12,000 characters.** On 992 tuning questions, Sonnet's
correct rate at 5,000 characters was 5.3 points below 12,000 [-7.7, -2.9] and at
2,000 characters 11.7 points below [-14.2, -8.9], both by more than chance. The
choice, the models and the effort setting are in `contract_search/chosen_answers.py`.

## The questions with no answer

The benchmark holds only questions that have an answer. Questions without one come
from the original CUAD labels (`master_clauses.csv`, CC BY 4.0), which record for
each contract and each clause type what the lawyers found. A contract and clause
type with nothing found becomes a no-answer question, worded exactly like the
benchmark's question for that clause type and using the contract's own title.

A missing question in the benchmark is **not** proof of a missing clause: the
benchmark also left out any question where a label could not be matched to one
place in the text. Only the original labels can tell the two apart.

For each contract, as many no-answer questions are drawn (fixed seed) as it has
questions with an answer, so the two error rates rest on similar numbers.

## The models

- **Claude Sonnet 5.5** (`claude-sonnet-5-5`): the main model.
- **Claude Haiku 5.5** (`claude-haiku-5-5`): a second row, for the trade between
  accuracy and cost.

The same instructions and budget are used for both. The thinking and effort
settings are fixed on tuning questions before the test run and recorded with the
results; thinking tokens are billed as output and are reported separately from the
visible answer.

## Alternatives rejected

- **A second model as judge.** It would cost more, change whenever the judge
  changes, and need its own check. Quotes can be checked by a string search.
- **Grading the short answer by matching words.** "Yes, under Ohio law" and "The
  laws of Ohio govern" are both right and share almost no words.
- **Passage numbers in place of quotes.** Cheaper, but a whole 500-character
  passage would count as cited, and the whole-contract baseline has no passages.
- **A budget in tokens enforced before sending.** It would need the model's
  tokenizer for every prompt. Measuring the tokens actually used gives the same
  information.
