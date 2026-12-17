"""Stage 7b: how much does search lose when a contract arrives as a PDF?

    .venv/bin/python -m contract_search.pdf_loss --split tuning
    .venv/bin/python -m contract_search.pdf_loss --split test      # once, at the end

CUAD publishes each contract twice: as the original PDF filed with the SEC, and
as clean text. The benchmark's lawyer-marked answers point into the clean text.
This reads every PDF with the project's own reader (readers.py) and asks two
questions on the same benchmark questions:

1. How much of each marked answer is still there in the text read from the PDF?
   The PDF text and the clean text are lined up word by word (difflib finds the
   longest runs of words the two share). A marked character counts as still
   there if its word lines up with a word in the PDF text.

2. How much of the marked answer does the chosen search find in 2,000
   characters when it searches the PDF text instead of the clean text? Found
   characters are counted against the whole marked answer in the clean text,
   so whatever PDF reading lost counts as not found. A PDF the reader refuses
   (a scan) counts as nothing found: a person could not add it.

The clean-text figure for the same questions comes from the rehearsal run of
final_run.py (cache/tuning_run.json), made with the same search and scorer.

Needs the PDFs (see the README) in data/cuad_pdfs/ and pypdf. No model is
asked; the run takes about half an hour, most of it the reranker.
"""

from __future__ import annotations

import argparse
import bisect
import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from contract_search.data import Question, Span

PDF_DIR = Path("data/cuad_pdfs")
TEXT_DIR = Path("cache/pdf_text")
RESULT = {"tuning": Path("cache/pdf_loss_tuning_{variant}.json"), "test": Path("results/pdf_loss_test.json")}
REHEARSAL = Path("cache/tuning_run.json")
_WORD = re.compile(r"\S+")


def _key(name: str) -> str:
    # The same name can be stored with its accents composed or decomposed, and
    # one PDF ends in ".PDF": compare names in one form, case ignored.
    return unicodedata.normalize("NFC", name).casefold()


def pair_pdfs(contracts: Sequence[str], pdf_names: Sequence[str]) -> dict[str, str]:
    """Benchmark contract ("cuad/<name>.txt") -> the PDF file name of the same contract.

    Matched by name; a PDF whose name only adds to the contract's name is taken
    when it is the only one. Contracts with no such PDF are left out.
    """
    by_stem = {_key(Path(name).stem): name for name in pdf_names}
    paired = {}
    for contract in contracts:
        stem = _key(Path(contract).stem)
        if stem in by_stem:
            paired[contract] = by_stem[stem]
            continue
        longer = [name for key, name in by_stem.items() if key.startswith(stem)]
        if len(longer) == 1:
            paired[contract] = longer[0]
    return paired


@dataclass(frozen=True)
class Alignment:
    """Which words of the clean text line up with which words of the PDF text."""

    clean_starts: list[int]
    clean_ends: list[int]
    pdf_starts: list[int]
    pdf_ends: list[int]
    # clean word number -> PDF word number, for words that line up
    to_pdf: dict[int, int]


def align(clean: str, pdf: str) -> Alignment:
    a = [(m.start(), m.end(), m.group()) for m in _WORD.finditer(clean)]
    b = [(m.start(), m.end(), m.group()) for m in _WORD.finditer(pdf)]
    # autojunk off: in contract text the common words are not noise.
    matcher = SequenceMatcher(None, [w for *_, w in a], [w for *_, w in b], autojunk=False)
    to_pdf = {}
    for i, j, n in matcher.get_matching_blocks():
        for k in range(n):
            to_pdf[i + k] = j + k
    return Alignment(
        [s for s, _, _ in a], [e for _, e, _ in a], [s for s, _, _ in b], [e for _, e, _ in b], to_pdf
    )


def map_span(alignment: Alignment, start: int, end: int) -> tuple[int, list[tuple[int, int]]]:
    """Characters of clean text [start, end) that survive, and where they are in the PDF text.

    A character inside a word that lines up survives. The space between two
    surviving words survives too when the two words are also next to each other
    in the PDF text.
    """
    first = bisect.bisect_right(alignment.clean_ends, start)
    last = bisect.bisect_left(alignment.clean_starts, end)
    kept = 0
    pieces: list[tuple[int, int]] = []
    previous = None  # (clean word, pdf word) of the last surviving word
    for word in range(first, last):
        if word not in alignment.to_pdf:
            previous = None
            continue
        other = alignment.to_pdf[word]
        lo = max(start, alignment.clean_starts[word])
        hi = min(end, alignment.clean_ends[word])
        offset = alignment.pdf_starts[other] - alignment.clean_starts[word]
        piece = (lo + offset, hi + offset)
        kept += hi - lo
        if previous == (word - 1, other - 1) and pieces:
            gap = alignment.clean_starts[word] - alignment.clean_ends[word - 1]
            kept += min(gap, max(0, alignment.clean_starts[word] - start))
            pieces[-1] = (pieces[-1][0], piece[1])
        else:
            pieces.append(piece)
        previous = (word, other)
    return kept, pieces


def marked_chars(question: Question) -> int:
    from contract_search.scoring import score_question

    return score_question(question, [], 1).marked_chars


def pdf_question(question: Question, alignments: dict[str, Alignment]) -> tuple[Question | None, int]:
    """The question with its marked spans moved into PDF text, and how many marked characters survive.

    None when nothing of the answer survives (or the PDF was refused).
    """
    spans, kept = [], 0
    for span in question.spans:
        alignment = alignments.get(span.file_path)
        if alignment is None:
            continue
        count, pieces = map_span(alignment, span.start, span.end)
        kept += count
        spans.extend(Span(span.file_path, s, e) for s, e in pieces if e > s)
    if not spans:
        return None, 0
    return Question(question.query, tuple(spans)), kept


def read_pdfs(
    pairs: dict[str, str], pdf_dir: Path, text_dir: Path, paragraphs: bool = True
) -> tuple[dict[str, str], dict[str, str]]:
    """Read each PDF (or reuse the text saved last time). Returns texts and refusals by contract."""
    from contract_search.readers import Unreadable, read_contract

    texts, refused = {}, {}
    for contract, pdf_name in sorted(pairs.items()):
        saved = text_dir / contract
        if saved.exists():
            texts[contract] = saved.read_text(encoding="utf-8")
            continue
        refusal = text_dir / (contract + ".refused")
        if refusal.exists():
            refused[contract] = refusal.read_text(encoding="utf-8")
            continue
        saved.parent.mkdir(parents=True, exist_ok=True)
        try:
            text = read_contract(pdf_dir / pdf_name, paragraphs).text
        except Unreadable as reason:
            refused[contract] = str(reason)
            refusal.write_text(str(reason), encoding="utf-8")
            continue
        # Written with newline="" so reading it back gives exactly this text.
        with open(saved, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        texts[contract] = text
    return texts, refused


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--split", choices=("tuning", "test"), required=True)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--survival-only", action="store_true", help="skip the search; part 1 only")
    parser.add_argument(
        "--printed-lines",
        action="store_true",
        help="keep each PDF's printed lines instead of rebuilding paragraphs (the first version)",
    )
    args = parser.parse_args()
    variant = "lines" if args.printed_lines else "paragraphs"
    text_dir = TEXT_DIR.with_name(f"{TEXT_DIR.name}_{variant}")

    import statistics

    from contract_search.data import load_questions, read_contract
    from contract_search.intervals import interval
    from contract_search.split import contracts_in, load_test_contracts, split_questions

    if args.split == "test" and RESULT["test"].exists():
        raise SystemExit("The PDF test run has happened; its result is in results/pdf_loss_test.json.")
    questions = load_questions(args.data / "benchmarks" / "cuad.json")
    tuning, test = split_questions(questions, load_test_contracts())
    group = tuning if args.split == "tuning" else test
    every = contracts_in(questions)
    group_contracts = sorted({q.spans[0].file_path for q in group})

    pdf_dir = args.data / "cuad_pdfs"
    pairs = pair_pdfs(every, sorted(p.name for p in pdf_dir.glob("*") if p.suffix.lower() == ".pdf"))
    texts, refused = read_pdfs(pairs, pdf_dir, text_dir, not args.printed_lines)
    alignments = {
        contract: align(read_contract(args.data / "corpus", contract), texts[contract])
        for contract in group_contracts
        if contract in texts
    }

    moved, kept_share, whole = [], [], []
    for question in group:
        marked = marked_chars(question)
        q, kept = pdf_question(question, alignments)
        moved.append(q)
        kept_share.append(kept / marked)
        whole.append(marked)
    contracts = [q.spans[0].file_path for q in group]
    share, low, high = interval(kept_share, contracts)

    print(f"{args.split} contracts: {len(group_contracts)}, questions: {len(group):,}")
    print(f"PDFs paired: {sum(c in pairs for c in group_contracts)}; refused as unreadable: "
          f"{sum(c in refused for c in group_contracts)}")
    for contract in group_contracts:
        if contract in refused:
            print(f"  refused: {contract[5:70]} | {refused[contract][:90]}")
    print(f"Marked answer text still there in the PDF text: {share:.1%} [{low:.1%}, {high:.1%}]")
    print(f"  questions with all of it: {sum(s >= 0.999 for s in kept_share) / len(group):.1%}; "
          f"with none of it: {sum(s == 0 for s in kept_share) / len(group):.1%}")
    result = {
        "split": args.split,
        "pdf_text": variant,
        "questions": len(group),
        "contracts": len(group_contracts),
        "refused": {c: refused[c] for c in group_contracts if c in refused},
        "survives": [share, low, high],
        "per_question_survives": kept_share,
    }

    if not args.survival_only:
        from contract_search import chosen
        from contract_search.choose import Searcher
        from contract_search.compare import Corpus
        from contract_search.embedding import EmbeddingIndex, Model, passage_vectors
        from contract_search.final_run import evaluate
        from contract_search.rerank import Reranker
        from contract_search.scoring import BUDGET, BUDGETS

        readable = [c for c in every if c in texts]
        model = Model()
        corpus = Corpus(text_dir, readable, chosen.CUTTING, chosen.SIZE, "keyword")
        vectors = passage_vectors(
            corpus.texts, model.passages, Path("cache") / f"pdf-{variant}-{chosen.CUTTING}-{chosen.SIZE}.npz"
        )
        searcher = Searcher(corpus, EmbeddingIndex(vectors, model.queries))
        reranker = Reranker(chosen.RERANKER)
        answerable = [(n, q) for n, q in enumerate(moved) if q is not None]
        rows = evaluate([q for _, q in answerable], searcher, reranker.scores, chosen.DEPTH)
        at = BUDGETS.index(BUDGET)
        found = [0.0] * len(group)
        by_method = {}
        for name, method_rows in rows.items():
            values = [0.0] * len(group)
            for (n, _), row in zip(answerable, method_rows):
                values[n] = row[at][0] / whole[n]
            by_method[name] = values
        print()
        print(f"Marked text found within {BUDGET:,} characters, counted against the whole clean answer:")
        result["found_from_pdf"] = {}
        for name, values in by_method.items():
            rate, lo, hi = interval(values, contracts)
            result["found_from_pdf"][name] = [rate, lo, hi]
            print(f"  {name:<10} from PDF text: {rate:.1%} [{lo:.1%}, {hi:.1%}]")
        found = by_method["Reranked"]
        result["per_question_found_from_pdf"] = found
        if args.split == "tuning":
            with open(REHEARSAL, encoding="utf-8") as handle:
                saved = json.load(handle)
            clean_rows = saved["per_question"]["found_and_marked"]["Reranked"]
            if len(clean_rows) != len(group):
                raise SystemExit("The saved clean-text run does not cover these questions.")
            clean = [row[at][0] / row[at][1] for row in clean_rows]
            gaps = [c - p for c, p in zip(clean, found)]
            gap, lo, hi = interval(gaps, contracts)
            print(f"  Reranked from clean text (saved run, commit {saved['commit'][:7]}): "
                  f"{statistics.mean(clean):.1%}")
            print(f"  Clean minus PDF: {100 * gap:+.1f} points [{100 * lo:+.1f}, {100 * hi:+.1f}]")
            result["clean_minus_pdf"] = [gap, lo, hi]

    target = Path(str(RESULT[args.split]).format(variant=variant))
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(result, handle)


if __name__ == "__main__":
    main()
