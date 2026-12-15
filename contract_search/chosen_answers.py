"""The settings chosen on the tuning contracts for answering questions (stage 4).

This file is committed before any model answers a question about a test
contract, so the commit date shows the choice came first. docs/log.md has the
measurements behind each line. Change nothing here after the test run.

Two more things are fixed by the same commit and live where they are used:
the instructions and the reply's shape (prompt.py), and thinking switched off
with a 1,000-token answer allowance (ask.py, prompt.py).
"""

# Characters of contract text the model is shown. Picked by the rule in
# docs/answer_rule.md on 992 tuning questions: 5,000 characters was 5.3 points
# lower on the correct rate [-7.7, -2.9] and 2,000 was 11.7 lower
# [-14.2, -8.9], both by more than chance.
SIZE = 12_000

# The main model, and the cheaper one reported beside it.
MAIN_MODEL = "claude-sonnet-5-5"
SECOND_MODEL = "claude-haiku-5-5"

# With thinking off, low and high effort gave the same tokens and outcomes
# (pilot, 15 December 2026).
EFFORT = "low"
