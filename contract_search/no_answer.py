"""Build questions whose contract has no answer, from the original CUAD labels.

The benchmark holds only questions that have an answer. It cannot say which
contracts lack a clause: its generation script leaves a question out both when
the lawyers found nothing and when a label could not be matched to exactly one
place in the contract. The original labels can tell the two apart.

`master_clauses.csv` (CUAD v1, CC BY 4.0) has one row per contract. For each
clause type there is a column holding the labelled text as a list, written as
text: "['Either party may ...', '...']" or "[]". An empty list means the
lawyers found no such clause, and that contract and clause type become a
no-answer question, worded exactly like the benchmark's question for that
clause type and using the contract's own title.

The file is outside data and is read as text only: each cell is parsed as a
literal list of strings and nothing in it is ever run.
"""

from __future__ import annotations

import ast
import csv
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from contract_search.data import Question
from contract_search.inspect_data import split_query

# The benchmark's own table of clause-type column -> question wording, from
# legalbenchrag/generate/generate_cuad.py (zeroentropy-ai/legalbenchrag, MIT).
COLUMN_QUESTIONS = {
    "Expiration Date": "What is the expiration date of this contract?",
    "Renewal Term": "What is the renewal term for this contract?",
    "Notice Period To Terminate Renewal": "What is the notice period required to terminate the renewal?",
    "Governing Law": "What is the governing law for this contract?",
    "Most Favored Nation": "Is there a most favored nation clause in this contract?",
    "Competitive Restriction Exception": "Are there any exceptions to competitive restrictions in this contract?",
    "Non-Compete": "Is there a non-compete clause in this contract?",
    "Exclusivity": "Does this contract include an exclusivity agreement?",
    "No-Solicit Of Customers": "Is there a clause preventing the solicitation of customers in this contract?",
    "No-Solicit Of Employees": "Is there a clause preventing the solicitation of employees in this contract?",
    "Non-Disparagement": "Is there a non-disparagement clause in this contract?",
    "Termination For Convenience": "Can this contract be terminated for convenience, and under what conditions?",
    "Rofr/Rofo/Rofn": "Does this contract include any right of first refusal, right of first offer, or right of first negotiation?",
    "Change Of Control": "What happens in the event of a change of control of one of the parties in this contract?",
    "Anti-Assignment": "Is there an anti-assignment clause in this contract?",
    "Revenue/Profit Sharing": "Does this contract include any revenue or profit-sharing arrangements?",
    "Price Restrictions": "Are there any price restrictions or controls specified in this contract?",
    "Minimum Commitment": "Is there a minimum commitment required under this contract?",
    "Volume Restriction": "Does this contract include any volume restrictions?",
    "Ip Ownership Assignment": "How is intellectual property ownership assigned in this contract?",
    "Joint Ip Ownership": "Does this contract provide for joint intellectual property ownership?",
    "License Grant": "What licenses are granted under this contract?",
    "Non-Transferable License": "Are the licenses granted under this contract non-transferable?",
    "Affiliate License-Licensor": "Does the licensor's affiliates have any licensing rights under this contract?",
    "Affiliate License-Licensee": "Does the licensee's affiliates have any licensing rights under this contract?",
    "Unlimited/All-You-Can-Eat-License": "Does this contract include an unlimited or all-you-can-eat license?",
    "Irrevocable Or Perpetual License": "Are any of the licenses granted under this contract irrevocable or perpetual?",
    "Post-Termination Services": "Are there any services to be provided after the termination of this contract?",
    "Audit Rights": "What are the audit rights under this contract?",
    "Uncapped Liability": "Is there uncapped liability under this contract?",
    "Cap On Liability": "Is there a cap on liability under this contract?",
    "Warranty Duration": "What is the duration of any warranties provided in this contract?",
    "Insurance": "What are the insurance requirements under this contract?",
    "Covenant Not To Sue": "Is there a covenant not to sue included in this contract?",
    "Third Party Beneficiary": "Are there any third-party beneficiaries designated in this contract?",
}

SEED = 0

# contract file -> clause-type column -> number of labelled passages
Labels = dict[str, dict[str, int]]


@dataclass(frozen=True)
class NoAnswerQuestion:
    """A question about a clause the lawyers did not find in this contract."""

    query: str
    contract: str
    column: str


def contract_file(filename: str, subset: str = "cuad") -> str:
    """The corpus path for a contract named in the labels file."""
    return f"{subset}/" + filename.replace(".pdf", ".txt").replace(".PDF", ".txt")


def _count_passages(cell: str) -> int:
    """How many labelled passages a cell holds. Raises ValueError if unreadable."""
    try:
        value = ast.literal_eval(cell)
    except (SyntaxError, ValueError, MemoryError, RecursionError) as problem:
        raise ValueError(f"not a list of text: {cell[:60]!r}") from problem
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"not a list of text: {cell[:60]!r}")
    return len(value)


def load_labels(csv_path: Path) -> Labels:
    """Read the labels file: for each contract, how many passages each clause type has."""
    labels: Labels = {}
    with open(csv_path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in COLUMN_QUESTIONS if column not in (reader.fieldnames or [])]
        if "Filename" not in (reader.fieldnames or []) or missing:
            raise ValueError(f"labels file lacks columns: {['Filename', *missing][:5]}")
        for row in reader:
            labels[contract_file(row["Filename"])] = {
                column: _count_passages(row[column]) for column in COLUMN_QUESTIONS
            }
    return labels


def titles(questions: Sequence[Question]) -> dict[str, str]:
    """Each contract's title as the benchmark words it: "Consider the <title>; ..."."""
    found: dict[str, str] = {}
    for question in questions:
        title, _ = split_query(question.query)
        [contract] = question.contracts
        if title is None:
            raise ValueError(f"question does not name its contract: {question.query[:60]!r}")
        if found.setdefault(contract, title) != title:
            raise ValueError(f"two titles for one contract: {contract}")
    return found


@dataclass(frozen=True)
class Check:
    """How well the labels file agrees with the benchmark."""

    contracts: int
    contracts_without_labels: int
    asked_but_labelled_empty: int


def check(labels: Labels, questions: Sequence[Question]) -> Check:
    """Count disagreements: both numbers after the first should be zero."""
    asked = {(question.contracts[0], split_query(question.query)[1]) for question in questions}
    contracts = {contract for contract, _ in asked}
    column_of = {text: column for column, text in COLUMN_QUESTIONS.items()}
    return Check(
        contracts=len(contracts),
        contracts_without_labels=sum(contract not in labels for contract in contracts),
        asked_but_labelled_empty=sum(
            contract in labels and labels[contract][column_of[text]] == 0
            for contract, text in asked
        ),
    )


def candidates(labels: Labels, questions: Sequence[Question]) -> list[NoAnswerQuestion]:
    """Every no-answer question that can be asked about the given questions' contracts.

    One for each contract and clause type where the lawyers labelled nothing.
    A contract missing from the labels file gets none. The order is fixed:
    by contract, then by the order of COLUMN_QUESTIONS.
    """
    result: list[NoAnswerQuestion] = []
    for contract, title in sorted(titles(questions).items()):
        for column, text in COLUMN_QUESTIONS.items():
            if labels.get(contract, {}).get(column) == 0:
                result.append(
                    NoAnswerQuestion(f"Consider the {title}; {text}", contract, column)
                )
    return result


def draw(
    available: Sequence[NoAnswerQuestion],
    wanted: Mapping[str, int],
    seed: int = SEED,
) -> list[NoAnswerQuestion]:
    """Draw `wanted[contract]` questions for each contract, or all it has if fewer.

    The same seed always gives the same questions, whatever order `available`
    arrives in.
    """
    by_contract: dict[str, list[NoAnswerQuestion]] = {}
    for question in available:
        by_contract.setdefault(question.contract, []).append(question)
    generator = random.Random(seed)
    drawn: list[NoAnswerQuestion] = []
    for contract in sorted(wanted):
        pool = sorted(by_contract.get(contract, []), key=lambda question: question.column)
        drawn.extend(generator.sample(pool, min(wanted[contract], len(pool))))
    return drawn
