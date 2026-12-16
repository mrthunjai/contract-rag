"""Write a Word file in which a clause is a tracked insertion.

A .docx file is a zip archive of XML files. The smallest one Word will open
has three:

    [Content_Types].xml   says what kind of file each part is
    _rels/.rels           says which part is the main document
    word/document.xml     the text

This module writes those three with the standard library only. No Word
library is used.

A tracked insertion is ordinary text wrapped in <w:ins>, which carries who
made the change and when. Word then shows the text as a suggestion that the
reader can accept (it becomes normal text) or reject (it is removed). Each
clause paragraph's end mark is tracked as inserted too, so rejecting leaves no
empty paragraphs behind.

The document has: one line saying where the clause comes from (normal text),
the clause (tracked insertion), and the citation (normal text).
"""

from __future__ import annotations

import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

AUTHOR = "contract-search"

CONTENT_TYPES = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\
<Default Extension="xml" ContentType="application/xml"/>\
<Override PartName="/word/document.xml" \
ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>\
</Types>"""

RELS = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\
<Relationship Id="rId1" \
Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" \
Target="word/document.xml"/>\
</Relationships>"""

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# Every file in the archive gets this date, so the same clause written twice
# differs only in the date of the tracked change itself.
_ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def paragraphs(clause: str) -> list[str]:
    """The clause as paragraphs: one per line of the contract, blank lines dropped.

    In these contracts a line break ends a paragraph: no contract of the 462
    breaks its sentences across lines. But 273 of them have runs of spaces in
    the middle of sentences, left over from how the filing was laid out, so
    inside a paragraph each run of white space becomes one space. The citation
    still gives positions in the contract text as it is.
    """
    return [" ".join(line.split()) for line in clause.split("\n") if line.strip()]


def _allowed(character: str) -> bool:
    """Whether XML 1.0 allows this character. Word refuses a file that has one it does not."""
    code = ord(character)
    return (
        code in (0x9, 0xA, 0xD)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or code >= 0x10000
    )


def _run(text: str) -> str:
    """One run of text, with spaces kept as written."""
    clean = "".join(character for character in text if _allowed(character))
    return f'<w:r><w:t xml:space="preserve">{escape(clean)}</w:t></w:r>'


def _plain(text: str) -> str:
    return f"<w:p>{_run(text)}</w:p>"


def document_xml(source: str, clause: str, citation: str, when: datetime) -> str:
    """word/document.xml: the source line, the clause as a tracked insertion, the citation."""
    lines = paragraphs(clause)
    if not lines:
        raise ValueError("the clause has no text")
    date = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Every tracked change in a document needs its own id.
    ids = iter(range(1, 2 * len(lines) + 1))

    def change() -> str:
        return f'w:id="{next(ids)}" w:author={quoteattr(AUTHOR)} w:date="{date}"'

    body = [_plain(source)]
    for line in lines:
        body.append(
            f"<w:p><w:pPr><w:rPr><w:ins {change()}/></w:rPr></w:pPr>"
            f"<w:ins {change()}>{_run(line)}</w:ins></w:p>"
        )
    body.append(_plain(citation))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:document xmlns:w="{_W}"><w:body>{"".join(body)}'
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
        'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>"
    )


def write_docx(path: Path, source: str, clause: str, citation: str, when: datetime) -> None:
    """Write the Word file. `when` is the date recorded on the tracked change."""
    parts = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": RELS,
        "word/document.xml": document_xml(source, clause, citation, when),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            entry = zipfile.ZipInfo(name, _ZIP_DATE)
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, content.encode("utf-8"))
