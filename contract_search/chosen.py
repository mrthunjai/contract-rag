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

# Step 2: which search works inside that contract, using the actual question.
INSIDE = "embedding"

# Step 3: which reranker re-orders the best passages, and how many it reads.
RERANKER = "bge-v2-m3"
DEPTH = 25
