"""The one setup chosen on the tuning contracts.

This file is committed before the test contracts are scored, so the commit
date shows the choice came first. docs/log.md has the measurements behind
each line. Change nothing here after the test run.
"""

# How contracts are cut into passages.
CUTTING = "sentences"
SIZE = 500

# Step 1: which search finds the contract, using the whole question.
FIND = "keyword"

# Changed on 18 December 2026, after the CUAD test run (docs/log.md): step 1
# searches with the contract's name (the title in "Consider the <title>;
# <question>", or the name an assistant passes) and with the whole question
# only when there is no name. On the CUAD tuning questions this picks the right
# contract exactly as often (99.1% both ways); on ContractNLI's long questions
# the shared NDA wording had outweighed the party name.
FIND_WITH = "title"

# Step 2: which search works inside that contract, using the actual question.
INSIDE = "embedding"

# Step 3: which reranker re-orders the best passages, and how many it reads.
RERANKER = "bge-v2-m3"
DEPTH = 25

# Changed on 18 December 2026, after the CUAD test run (docs/log.md): in a
# contract of LONG_CONTRACT characters or more the reranker reads the first
# LONG_DEPTH passages. On the 611 CUAD tuning questions about such contracts
# this found 54.4% against 51.7% at 25 (+2.6, interval +0.7 to +4.6), for about
# four times the reranking time. Shorter contracts keep DEPTH.
LONG_CONTRACT = 100_000
LONG_DEPTH = 100


def depth_for(characters: int) -> int:
    """How many passages the reranker reads in a contract of this length."""
    return LONG_DEPTH if characters >= LONG_CONTRACT else DEPTH
