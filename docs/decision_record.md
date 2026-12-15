# Decision record: the retrieval setup

15 December 2026. One page. The measurements are in `docs/log.md`; the setup is in
`contract_search/chosen.py`.

## The problem

Given a question about one of 462 public commercial contracts, return the part of
the contract that answers it, within 2,000 characters. Judged by how much of the
text that lawyers marked as the answer is returned (recall), on contracts never
used to make any choice.

## The decision

1. Cut each contract into passages of whole sentences, at most 500 characters.
2. Find the contract with keyword search, using the whole question.
3. Rank that contract's passages with embedding search (BAAI/bge-small-en-v1.5),
   using only the actual question.
4. Re-order the first 25 with a reranker (BAAI/bge-reranker-v2-m3).

**Result on 1,224 questions about 139 unseen contracts: 63.9% recall (95% interval
60.4 to 67.4), 64.3% hit rate, about 0.65 seconds per question on a laptop.**

## Alternatives rejected, and the evidence

Gaps are in recall points on the tuning contracts (2,818 questions), with 95%
intervals from redrawing whole contracts.

| Rejected | Against the choice | Why rejected |
|---|---|---|
| One search with the whole question | 4% (keyword) and 8 to 11% (embedding) against 55%, no reranker | The contract's name in the question pulls in the cover page. |
| Fixed-size cutting with overlap | -2.6 (-4.1 to -1.1) | Worse, and it cuts mid-word. |
| Passages of 250 or 1,000 characters | -8.6 and -8.1 | Both clearly worse for embedding search. |
| Keyword search inside the contract | -18.8 | It needs the contract to use the question's words. |
| Combining keyword and embedding rankings | -6.9 at equal weight; no weight beat embedding alone | Keyword search is too far behind for its vote to help. |
| No reranker | -12.1 (-13.5 to -10.8) | The largest single gain after two-step search. |
| A small reranker (23M parameters) | -4.3 (-5.3 to -3.3), ten times faster | Kept as the option when speed matters. |
| A mid-sized reranker (149M) | not shown better than the small one | Five times slower for no proven gain. |
| Reranker depth 10 | -5.3 | Too shallow. |
| Reranker depth 50 | +0.8 for twice the time | Not worth 0.6 seconds more. |
| A reranker trained on CUAD | not measured | It has seen the test contracts; any score would be meaningless. |

## What did not hold on the test contracts

Using keyword search rather than embedding search to find the contract was +1.0 on
tuning (+0.4 to +1.7). On test it was +0.5 (-0.9 to +1.9): no measurable
difference. It stays because it costs nothing, but it is not a proven gain.

## Consequences and limits

- **Speed.** About 0.65 seconds per question, nearly all of it the reranker. Fine
  for a tool called by an AI assistant; too slow for a search box, where the small
  reranker (62.7% on tuning, 0.07 seconds) is the choice.
- **Size.** The two models need about 2.4 GB of downloads.
- **Question form.** Step 3 relies on the benchmark's fixed wording, "Consider the
  <contract>; <question>", to separate the two parts. Other wording needs another
  way to do that.
- **Answerable questions only.** Every test question has an answer in its
  contract. Behaviour when the clause is absent is not measured yet.
- **Where it fails.** About three misses in five are the first search never
  bringing the passage to the reranker; the rest are the reranker or the budget
  (`docs/misses.md`).
- **Not explored.** Other embedding models, a legal-domain reranker, tuning of the
  keyword-search settings, question rewriting.

## How the result was kept honest

- The test contracts were set aside before any search existed, by contract and not
  by question, and the list is in the repository.
- The character budget and the scoring rule were fixed before any method was
  measured.
- Every choice above was made on the tuning contracts only.
- The chosen setup was committed and pushed before the test run. The test run
  happened once, from that commit, and the script refuses to run again.
- A rehearsal on the tuning contracts reproduced every earlier number, question by
  question, before the test contracts were scored.
