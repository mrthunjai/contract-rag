"""Read a contract file into plain text, remembering where each page starts.

Three kinds of file are read:

- Plain text (.txt): read as UTF-8.
- Word (.docx): a zip archive of XML files (see tracked_change.py). The text
  is in word/document.xml, one <w:p> element per paragraph. Read with the
  standard library only. Text a tracked change deleted (<w:delText>) is left
  out; text it inserted is kept, so the result is the document as it would
  read with every change accepted. Headers, footers and footnotes are left out.
- PDF (.pdf): read with pypdf, page by page. A PDF made from a scan holds
  pictures of the pages and no text; it is refused rather than searched as an
  empty file. Reading text out of pictures (OCR) is not part of this project.

Every reader returns the text and the character position where each page
starts, so a citation can say which page a passage is on. A Word or text
file has no fixed pages and counts as one page.
"""

from __future__ import annotations

import bisect
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

KINDS = (".txt", ".docx", ".pdf")

# A file larger than this is not a contract this project expects; refusing it
# also stops a small zip that unpacks to something enormous.
MAX_BYTES = 50 * 2**20

# A PDF page with fewer letters than this, on average, is taken to be a picture.
LETTERS_PER_PAGE = 100

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Unreadable(ValueError):
    """The file cannot be read into text; the message says why, for a person."""


@dataclass(frozen=True)
class Read:
    text: str
    # Character position where each page starts; the first is always 0.
    page_starts: tuple[int, ...]
    kind: str

    def page_of(self, position: int) -> int:
        """The page (counted from 1) that holds the character at `position`."""
        return bisect.bisect_right(self.page_starts, position)


def _tidy(text: str) -> str:
    # One kind of line ending, every other kind of space an ordinary space, and
    # no characters that cannot be shown. The spaces must come first: Python
    # counts a non-breaking space as "not printable", and many PDFs put one
    # between every pair of words, so dropping it would run the words together.
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = "".join(" " if c.isspace() and c not in "\n\t" else c for c in text)
    return "".join(c for c in text if c in "\n\t" or c.isprintable())


# A line starting like this begins a new paragraph: a numbered clause ("1.",
# "2.3", "4)"), a lettered or roman item ("(a)", "(iv)"), a heading word, or a
# bullet. A plain number followed by a space ("2017 between") does not count.
_NEW_ITEM = re.compile(
    r"^\s*(?:\d+\.(?:\d+\.?)*\s|\d+\)\s|\([a-zA-Z]{1,2}\)\s|\([ivxlcIVXLC]{1,6}\)\s"
    r"|(?:ARTICLE|Article|SECTION|Section|EXHIBIT|Exhibit|SCHEDULE|Schedule|ANNEX|Annex)\b"
    r"|[•●▪◦‣]\s)"
)
# A line shorter than this share of the page's full-width line ends a paragraph:
# it is a paragraph's last line, a heading, or part of an address or signature.
SHORT_LINE = 0.75


def rebuild_paragraphs(page: str) -> str:
    """Join a PDF page's printed lines back into paragraphs, one per line.

    A PDF stores where each printed line goes, not where paragraphs are, so its
    text has a line break every hundred characters or so, mid-sentence. The
    search cuts text into sentences at line breaks, so those breaks are removed
    inside a paragraph. A paragraph ends at a blank line, after a short line, or
    before a line that starts a numbered item or heading.
    """
    lines = [line.strip() for line in page.split("\n")]
    widths = sorted(len(line) for line in lines if line)
    if not widths:
        return ""
    # The full-width line: most lines in a paragraph are about this long.
    full = widths[int(0.9 * (len(widths) - 1))]
    paragraphs: list[str] = []
    current: list[str] = []
    for number, line in enumerate(lines):
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if current and _NEW_ITEM.match(line):
            paragraphs.append(" ".join(current))
            current = []
        current.append(line)
        if len(line) < SHORT_LINE * full:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return "\n".join(paragraphs)


def read_txt(path: Path) -> Read:
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Unreadable(f"{path.name} is not UTF-8 text.") from error
    return Read(_tidy(text), (0,), "txt")


def _paragraph_text(paragraph: ElementTree.Element) -> str:
    parts = []
    for element in paragraph.iter():
        tag = element.tag
        if tag == _W + "t" and element.text:
            parts.append(element.text)
        elif tag == _W + "tab":
            parts.append("\t")
        elif tag in (_W + "br", _W + "cr"):
            parts.append("\n")
        # <w:delText> (deleted by a tracked change) is not <w:t>, so it is skipped.
    return "".join(parts)


def read_docx(path: Path) -> Read:
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_BYTES:
                raise Unreadable(f"{path.name} is too large to be read as a contract.")
            root = ElementTree.fromstring(archive.read(info))
    except (zipfile.BadZipFile, KeyError) as error:
        raise Unreadable(f"{path.name} is not a Word .docx file.") from error
    except ElementTree.ParseError as error:
        raise Unreadable(f"{path.name} is damaged: its text could not be read.") from error
    body = root.find(_W + "body")
    if body is None:
        raise Unreadable(f"{path.name} has no document body.")
    # Paragraphs in reading order, tables included; nested paragraphs are not
    # counted twice because a paragraph never holds another one.
    lines = [_paragraph_text(p) for p in body.iter(_W + "p")]
    return Read(_tidy("\n".join(lines)), (0,), "docx")


def read_pdf(path: Path, paragraphs: bool = True) -> Read:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as error:
        raise Unreadable(
            "Reading PDF files needs the pypdf package; see 'Your own contracts' in the README."
        ) from error
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise Unreadable(f"{path.name} is protected by a password.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except PdfReadError as error:
        raise Unreadable(f"{path.name} is damaged or not a PDF.") from error
    if not pages:
        raise Unreadable(f"{path.name} has no pages.")
    letters = sum(c.isalpha() for page in pages for c in page)
    if letters < LETTERS_PER_PAGE * len(pages):
        raise Unreadable(
            f"{path.name} looks like a scan: its {len(pages)} pages hold "
            f"{letters} letters of text. Text in pictures cannot be read here; "
            "a PDF saved from a word processor, or the Word file, can."
        )
    starts, text = [], ""
    for page in pages:
        starts.append(len(text))
        page = _tidy(page)
        text += rebuild_paragraphs(page) if paragraphs else page
        if not text.endswith("\n"):
            text += "\n"
    return Read(text, tuple(starts), "pdf")


def read_contract(path: Path, paragraphs: bool = True) -> Read:
    """Read a .txt, .docx or .pdf file; anything else, or an empty result, is refused.

    `paragraphs` False keeps a PDF's printed lines as they are (for measuring).
    """
    path = Path(path)
    if not path.is_file():
        raise Unreadable(f"There is no file at {path}.")
    if path.stat().st_size > MAX_BYTES:
        raise Unreadable(f"{path.name} is too large to be read as a contract.")
    kind = path.suffix.lower()
    readers = {".txt": read_txt, ".docx": read_docx, ".pdf": read_pdf}
    if kind not in readers:
        raise Unreadable(
            f"{path.name} is a {kind or 'file with no extension'}; "
            "only .txt, .docx and .pdf files can be added."
        )
    read = read_pdf(path, paragraphs) if kind == ".pdf" else readers[kind](path)
    if not read.text.strip():
        raise Unreadable(f"{path.name} holds no text.")
    return read
