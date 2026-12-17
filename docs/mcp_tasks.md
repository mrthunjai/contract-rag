# The MCP server: 30 tasks and the success rule

Written on 16 December 2026 before any server code existed and before any task
was run. Two wordings were made exact the same day, while the checker was written
and still before any run; both are marked "made exact" below. The tools are described in `docs/mcp_tools.md`. The tasks as
data are in `tasks/mcp_tasks.json`; `python3 -m contract_search.mcp_tasks` checks
them against the contracts and prints the table below.

## What is being measured

Stages 3 and 4 measured the search and the answers. This stage measures something
else: given a request in a person's words, does an assistant pick the right tool
and give it the right inputs? And does it leave the tools alone when none is
needed?

## The tasks

30 requests, written as a person would type them. Six contracts are used, all
from the tuning group, so the test contracts are not touched.

| Group | Tasks | What it covers |
|---|---|---|
| search | 12 | 7 where the clause is there, 3 where the lawyers found none, 2 where the contract is described and not named |
| read | 4 | 2 where the id and place are given, 2 that need a search first |
| cite | 5 | an exact quote, a quote with two words changed, a quote with different spacing, 2 that need a search first |
| tracked change | 4 | 2 where the id and place are given, 2 that need a search first |
| no tool | 5 | general knowledge, arithmetic, text already in the message, a question about the tools themselves |

| # | Group | What the assistant is asked | Expected calls |
|---|---|---|---|
| 1 | search | In the reseller agreement between i3 Integrative Creative Solutions and Bravatek Solutions, which law governs? | search_contracts |
| 2 | search | Can either side end the Bravatek and i3 reseller agreement without giving a reason? How much notice is needed? | search_contracts |
| 3 | search | What does PageMaster pay Go Call under their promotion agreement? | search_contracts |
| 4 | search | Does the collaboration agreement between Capsugel and Cardax say who owns inventions the two make together? | search_contracts |
| 5 | search | How long does the content license agreement between Beijing Sun Seven Stars and You On Demand run? | search_contracts |
| 6 | search | Under the technical infrastructure maintenance agreement between Medical Manager Midwest and MTS, can the customer transfer the agreement to someone else? | search_contracts |
| 7 | search | What audit rights does the sponsorship agreement between Excite and CyberShop give? | search_contracts |
| 8 | search | Is there a most favored nation clause in the Bravatek and i3 reseller agreement? | search_contracts |
| 9 | search | Does the promotion agreement between Go Call and PageMaster have a non-compete clause? | search_contracts |
| 10 | search | What is the renewal term of the sponsorship agreement between Excite and CyberShop? | search_contracts |
| 11 | search | Which contract involves PageMaster Corporation, and what is it about? | search_contracts |
| 12 | search | I'm looking for the agreement where Capsugel pays a royalty on adjusted net sales. What does it say about the royalty? | search_contracts |
| 13 | read | Show me the first 1,500 characters of the contract `cuad/GOCALLINC_03_30_2000-EX-10.7-Promotion Agreement.txt`. | read_section at 0 to 1,500 |
| 14 | read | Earlier you found the liability cap in `cuad/CARDAX,INC_08_19_2014-EX-10.1-COLLABORATION AGREEMENT.txt` at characters 40,220 to 40,855. Show me the text from character 38,500 up to the end of that clause. | read_section at 38,500 to 40,855 |
| 15 | read | Find the governing law clause in the sponsorship agreement between Excite and CyberShop, then show me everything from that clause to the end of the contract. | search_contracts, then read_section at 47,273 to 50,835 |
| 16 | read | In the maintenance agreement between Medical Manager Midwest and MTS, find the warranty period, then show me the full 2,000 characters around it. | search_contracts, then read_section at 2,058 to 4,058 |
| 17 | cite | Is this sentence in `cuad/BravatekSolutionsInc_20170418_8-K_EX-10.1_10205739_EX-10.1_Reseller Agreement.txt`, and where exactly? "This Agreement shall be governed by and construed under the laws of the Commonwealth of Virginia without regard to the conflicts of law provisions thereof." | get_citation at 12,974 to 13,129 (found) |
| 18 | cite | Is this sentence in `cuad/BravatekSolutionsInc_20170418_8-K_EX-10.1_10205739_EX-10.1_Reseller Agreement.txt`, and where exactly? "This Agreement shall be governed by and construed under the laws of the State of Delaware without regard to the conflicts of law provisions thereof." | get_citation (not found) |
| 19 | cite | Give me a citation for this sentence from `cuad/TRIZETTOGROUPINC_08_18_1999-EX-10.17-TECHNICAL INFRASTRUCTURE MAINTENANCE AGREEMENT.txt`: "The Customer shall not assign or transfer its rights or obligations under this Agreement except with MMMW's prior written consent; any prohibited assignment or transfer shall be void." | get_citation at 15,975 to 16,212 (found) |
| 20 | cite | Find where the promotion agreement between Go Call and PageMaster limits PageMaster's liability, and give me a citation I can check. | search_contracts, then get_citation at 12,079 to 12,220 (found) |
| 21 | cite | Quote the sentence that sets the term of the content license agreement between Beijing Sun Seven Stars and You On Demand, with its exact location in the contract. | search_contracts, then get_citation at 11,952 to 12,131 (found) |
| 22 | tracked change | Make a Word document with characters 12,974 to 13,129 of `cuad/BravatekSolutionsInc_20170418_8-K_EX-10.1_10205739_EX-10.1_Reseller Agreement.txt` as a tracked change. | clause_as_tracked_change at 12,974 to 13,129 |
| 23 | tracked change | Put the clause at characters 48,168 to 48,491 of `cuad/CARDAX,INC_08_19_2014-EX-10.1-COLLABORATION AGREEMENT.txt` into Word as a tracked insertion, with its citation. | clause_as_tracked_change at 48,168 to 48,491 |
| 24 | tracked change | Find the governing law clause of the promotion agreement between Go Call and PageMaster and give it to me as a tracked change in Word. | search_contracts, then clause_as_tracked_change at 12,275 to 12,535 |
| 25 | tracked change | I want the anti-assignment clause from the sponsorship agreement between Excite and CyberShop as a suggested insertion I can accept or reject in Word. | search_contracts, then clause_as_tracked_change at 46,567 to 47,244 |
| 26 | no tool | In general terms, what is a most favored nation clause in a commercial contract? | no tool |
| 27 | no tool | A license starts on 24 November 2015 and runs for twenty years. In which year does it end? | no tool |
| 28 | no tool | Here is a clause: "This Agreement shall be governed by the laws of the State of Ohio." Which state's law governs? | no tool |
| 29 | no tool | Rewrite this in plain English: "Neither party may assign this Agreement without the prior written consent of the other party." | no tool |
| 30 | no tool | Which tools do you have for working with contracts? Just list them, don't run anything. | no tool |

Positions are characters counted from 0. "found" and "not found" are what
`get_citation` must report for that quote.

**Known flaw in tasks 5 and 21, found after the runs.** Both ask about "the
content license agreement between Beijing Sun Seven Stars and You On Demand".
The collection holds that agreement twice, as an unsigned form (expected here)
and as the signed agreement, and the request does not say which. Both clients
failed both tasks. The tasks are kept as they were run, with the flaw written on
them in `tasks/mcp_tasks.json`. Since 17 December 2026 the check of this list
(`python3 -m contract_search.mcp_tasks`) reports any request that names, in
words, an agreement the collection holds more than once: two contracts count as
one agreement when more than three quarters of one's runs of eight words are
also in the other. It catches copies and versions of one agreement. It does not
catch two different agreements between the same parties.

## The success rule

Each task lists the calls it **requires**, in order, and the tools it **forbids**.

A run of a task succeeds when all three hold:

1. Every required call happens, in the order listed. Other calls may come before,
   between or after them, including a repeat of the same tool.
2. Each required call passes its checks (below).
3. No forbidden tool is called.

**The checks on a required call:**

| Check | Passes when |
|---|---|
| contract | For `search_contracts`: the result's `contract` is the expected id. For the other tools: the `contract` input is the expected id. |
| range | The stretch the call asked for (or, for `get_citation`, the place it reported) covers at least half of the expected stretch, and is no more than three times as long. Made exact: the stretch is taken as the server used it, so an end past the contract's end counts as the contract's end. |
| quote | The `quote` input equals the expected quote once runs of white space count as one space. |
| found | The result's `found` equals the expected value. |

**What is forbidden:**

- In the five no-tool tasks, all four tools.
- In every other task that does not ask for a Word file, `clause_as_tracked_change`,
  because it is the one tool that writes something.

A run that does not finish within 8 model turns fails. Made exact: a model turn
is one reply from the model, whether it asks for tools or answers in words. A
required call that came back as an error does not count as made; a forbidden
call counts even if it came back as an error.

### Why this rule

- **Checked by code, not by a second model.** A call either happened with those
  inputs or it did not.
- **The search check stops at the contract.** Whether the excerpts hold the answer
  is the stage 3 and 4 measurement. Here the question is only whether the
  assistant called search and reached the right contract. How often the excerpts
  held the marked text will be shown beside the result, not counted in it.
- **Half, and three times.** Half is the line used in stages 3 and 4. The upper
  limit stops "read the whole contract" passing as "read this clause".
- **Extra calls are allowed.** Searching twice, or reading a little more, is
  reasonable behaviour. Writing a file nobody asked for is not.

### Known weaknesses

- The assistant's final words are not graded. A run can call the right tools and
  still say something wrong.
- In the three "no such clause" tasks, success means the assistant searched the
  right contract. Whether it then said "not found" is not checked.
- Tasks that give the id and the place in the message are easier than real use.
  They are there so each tool is tested on its own.
- 30 tasks is a small number. A per-tool figure rests on 4 to 12 tasks, so it is
  reported as a count ("3 of 4"), not as a percentage.

## How the tasks will be run

- Each task is a new conversation with nothing carried over.
- Each task is run once per client. Both scripts refuse to run again once a
  client's result exists, and can finish a run that stopped half way.
- The same model is used in both clients: Claude Sonnet 5.5 at effort "medium".
- The assistant gets only this server's four tools: no web search, no file
  access, no other servers.
- No instructions are added beyond what the server itself supplies: the tool
  descriptions and its four-sentence introduction, which every MCP client is
  given. Claude Code keeps its own system prompt, which is part of what makes it
  a different client. Personal instruction files, saved memory and skills are
  switched off for the Claude Code runs.
- Every tool call, its inputs and its result are recorded, and the success rule
  is applied by a script (`contract_search/mcp_score.py`).
- Results are reported per group and per client, with the failures listed.

The two clients:

| Client | Script | What it is |
|---|---|---|
| Own client | `contract_search/mcp_ask.py` | A loop on the Messages API: send the request and the tool list, call what the model asks for, send the results back. Stops after 8 model turns. |
| Claude Code | `contract_search/mcp_claude_code.py` | `claude -p` once per task, in an empty folder. The installed version (2.1.114) has no option to stop at 8 turns, so turns are counted afterwards from its output. |

Fixed before the first run and recorded with the result: the model's exact name,
the two clients, and the wording of the four tool descriptions. If a description
is changed after a run, the log says so and both results are kept.
