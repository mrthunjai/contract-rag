"""Build the prompt for one question. docs/answer_rule.md has the reasons.

Every prompt has the same instructions, then the contract text, then the
question. Only the contract text changes: either the search's passages cut to
a character allowance, or the whole contract.
"""

from __future__ import annotations

from collections.abc import Sequence

from contract_search.data import Span
from contract_search.scoring import keep_within_budget

# Characters of contract text to compare. WHOLE means the entire contract.
SIZES = (2_000, 5_000, 12_000)
WHOLE = "whole"

# Tokens the model may write. With thinking off, this is the visible answer.
ANSWER_TOKENS = 1_000

MARKER = "[...]"

INSTRUCTIONS = f"""\
You answer questions about one commercial contract, using only the contract text you are given.

The text may be the whole contract or only excerpts from it. Excerpts are separated by a line containing only {MARKER}

Reply with three things, in this order.

quotes: the exact passages of the text that your answer rests on, copied word for word, with nothing added, removed or replaced. Quote whole sentences or clauses. Quote every passage that answers the question and nothing that does not. Never join text from two excerpts into one quote. Leave the list empty when the text does not contain what the question asks about.

answer: one or two plain sentences that answer the question, or that say the text you were given does not cover it. Do not guess from what contracts usually say.

found: decide this last, from the answer you just wrote. true only if the text you were given actually contains the clause, term or right the question asks about. If your answer is "no", or says the text does not contain or does not say it, found is false, even when you quoted text that shows why."""

# The reply's shape, enforced by the API. The order matters: a model writes its
# reply from left to right, and with thinking off it has nothing but what it
# has already written to go on. With `found` first it committed to the flag
# before writing its answer, and the two disagreed in about half of the
# made-up outcomes (docs/log.md, 15 December 2026). So `found` comes last.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "quotes": {"type": "array", "items": {"type": "string"}},
        "answer": {"type": "string"},
        "found": {"type": "boolean"},
    },
    "required": ["quotes", "answer", "found"],
    "additionalProperties": False,
}


def excerpts(text: str, ranked: Sequence[Span], size: int) -> str:
    """The contract text the model sees when given `size` characters.

    Passages are taken in ranked order until `size` characters are kept:
    text already kept is not counted twice, the passage that crosses the limit
    is cut to fit, and everything ranked lower is dropped. This is the stage 3
    scoring rule, so the prompt holds exactly the text that scorer counted.
    The kept stretches are then shown in contract order, with a marker line
    between stretches that are not next to each other.
    """
    if not ranked:
        return ""
    kept = keep_within_budget(ranked, size)
    if len(kept) != 1:
        raise ValueError("passages must all come from one contract")
    [stretches] = kept.values()
    return f"\n{MARKER}\n".join(text[start:end].strip() for start, end in stretches)


def user_blocks(contract_text: str, query: str, cache: bool = False) -> list[dict]:
    """The user message: the contract text, then the question.

    With `cache`, the text is marked so the next question about the same
    contract re-reads it at the cached price. Used for whole contracts.
    """
    text_block: dict = {
        "type": "text",
        "text": f"<contract_text>\n{contract_text}\n</contract_text>",
    }
    if cache:
        text_block["cache_control"] = {"type": "ephemeral"}
    return [text_block, {"type": "text", "text": f"Question: {query}"}]
