"""Format-specific parsers that normalize documents into ordered text blocks.

Each block carries the metadata citations need: page number (PDF) and the heading
path of the section it belongs to ("Expense Policy > Travel > Meals").
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag


class ParseError(ValueError):
    """Raised with a user-facing explanation when a document cannot be parsed."""


@dataclass
class Block:
    text: str
    page_number: int | None = None
    section: str | None = None


@dataclass
class ParsedDocument:
    blocks: list[Block] = field(default_factory=list)
    title: str | None = None
    page_count: int | None = None


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    return text.strip()


class HeadingTracker:
    """Keeps the current heading path as headings of various levels appear."""

    def __init__(self) -> None:
        self._stack: list[tuple[int, str]] = []

    def push(self, level: int, text: str) -> None:
        text = text.strip().rstrip(":")
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, text))

    @property
    def path(self) -> str | None:
        return " > ".join(t for _, t in self._stack) or None


_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+([A-Z][^\n]{1,80})$")
_BULLET = re.compile(r"^(?:[-*•▪]|\d+[.)])\s+")


_SMALL_WORDS = {
    "and",
    "or",
    "of",
    "the",
    "a",
    "an",
    "to",
    "in",
    "for",
    "on",
    "with",
    "at",
    "by",
    "vs",
    "per",
}


def _is_title_case(text: str) -> bool:
    words = re.findall(r"[A-Za-z][\w'&-]*", text)
    significant = [w for w in words if w.lower() not in _SMALL_WORDS]
    if not significant:
        return False
    return sum(w[0].isupper() for w in significant) / len(significant) >= 0.75


def guess_heading_level(line: str) -> int | None:
    """Heuristic heading detection for formats without structure (PDF, TXT).

    Accepts numbered Title Case lines ("4.2 Remote Work Stipend") and ALL CAPS lines.
    Rejects anything that looks like a sentence or a list item.
    """
    line = line.strip()
    if not line or len(line) > 90 or line[-1] in ".,;?!":
        return None
    if len(line.split()) > 10:
        return None
    m = _NUMBERED_HEADING.match(line)
    if m:
        if not _is_title_case(m.group(2)):
            return None
        return min(m.group(1).count(".") + 1, 4)
    if _BULLET.match(line):
        return None
    letters = [c for c in line if c.isalpha()]
    if len(letters) >= 4 and all(c.isupper() for c in letters):
        return 1
    return None


# --- PDF --------------------------------------------------------------------------------


def _furniture_key(line: str) -> str:
    # "Page 3 of 9" and "Page 4 of 9" should count as the same footer.
    return re.sub(r"\d+", "#", line.strip().lower())


def repeated_page_furniture(page_lines: list[list[str]], edge: int = 2) -> set[str]:
    """Running headers/footers: lines near the top/bottom repeated on most pages."""
    if len(page_lines) < 3:
        return set()
    counts: dict[str, int] = {}
    for lines in page_lines:
        non_empty = [ln for ln in lines if ln]
        for key in {_furniture_key(ln) for ln in non_empty[:edge] + non_empty[-edge:]}:
            counts[key] = counts.get(key, 0) + 1
    threshold = max(3, int(len(page_lines) * 0.6))
    return {k for k, c in counts.items() if c >= threshold and k}


def _flush_paragraph(
    doc: ParsedDocument, paragraph: list[str], page_number: int, headings: HeadingTracker
) -> None:
    if paragraph:
        doc.blocks.append(Block(" ".join(paragraph).strip(), page_number, headings.path))
        paragraph.clear()


def parse_pdf(data: bytes) -> ParsedDocument:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise ParseError("This PDF is password-protected.") from exc
        pages = list(reader.pages)
    except PdfReadError as exc:
        raise ParseError(f"The PDF could not be read ({exc}).") from exc

    title = None
    try:
        if reader.metadata and reader.metadata.title:
            title = str(reader.metadata.title).strip() or None
    except Exception:
        title = None

    doc = ParsedDocument(title=title, page_count=len(pages))
    headings = HeadingTracker()
    page_lines = [
        [ln.strip() for ln in normalize_text(p.extract_text() or "").split("\n")] for p in pages
    ]
    boilerplate = repeated_page_furniture(page_lines)
    for page_number, lines in enumerate(page_lines, start=1):
        paragraph: list[str] = []
        for line in (ln for ln in lines if _furniture_key(ln) not in boilerplate):
            if not line:
                _flush_paragraph(doc, paragraph, page_number, headings)
                continue
            level = guess_heading_level(line)
            if level is not None:
                _flush_paragraph(doc, paragraph, page_number, headings)
                headings.push(level, line)
                continue
            if _BULLET.match(line):
                _flush_paragraph(doc, paragraph, page_number, headings)
            paragraph.append(line)
            # A short line ending a sentence is usually the last line of a paragraph.
            if line.endswith((".", ":", "?", "!")) and len(line) < 60:
                _flush_paragraph(doc, paragraph, page_number, headings)
        _flush_paragraph(doc, paragraph, page_number, headings)

    if not any(b.text for b in doc.blocks):
        raise ParseError(
            "No extractable text found. The PDF may be scanned images; OCR is not supported yet."
        )
    return doc


# --- DOCX -------------------------------------------------------------------------------


def parse_docx(data: bytes) -> ParsedDocument:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ParseError("The Word document could not be opened.") from exc

    doc = ParsedDocument(title=(document.core_properties.title or None))
    headings = HeadingTracker()
    body = document.element.body
    for element in body.iterchildren():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(element, document)
            text = normalize_text(para.text)
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            if style == "Title":
                doc.title = doc.title or text
                headings.push(0, text)
                continue
            m = re.match(r"Heading (\d)", style)
            if m:
                headings.push(int(m.group(1)), text)
                continue
            if style.startswith("List"):
                text = f"- {text}"
            doc.blocks.append(Block(text, None, headings.path))
        elif tag == "tbl":
            table = Table(element, document)
            for row in table.rows:
                cells = [normalize_text(c.text) for c in row.cells]
                # Merged cells repeat; de-duplicate consecutive values.
                deduped = [c for i, c in enumerate(cells) if c and (i == 0 or c != cells[i - 1])]
                if deduped:
                    doc.blocks.append(Block(" | ".join(deduped), None, headings.path))

    if not doc.blocks:
        raise ParseError("The Word document contains no text.")
    return doc


# --- Markdown ---------------------------------------------------------------------------

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def _strip_md_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?<!\w)([*_])(.+?)\1(?!\w)", r"\2", text)
    return text


def parse_markdown(text: str) -> ParsedDocument:
    doc = ParsedDocument()
    headings = HeadingTracker()
    paragraph: list[str] = []
    in_fence = False

    def flush() -> None:
        if paragraph:
            block = "\n".join(paragraph).strip()
            if block:
                doc.blocks.append(Block(block, None, headings.path))
            paragraph.clear()

    for raw_line in normalize_text(text).split("\n"):
        line = raw_line.rstrip()
        if line.strip().startswith("```"):
            in_fence = not in_fence
            paragraph.append(line)
            if not in_fence:
                flush()
            continue
        if in_fence:
            paragraph.append(line)
            continue
        m = _MD_HEADING.match(line)
        if m:
            flush()
            heading = _strip_md_inline(m.group(2))
            level = len(m.group(1))
            if level == 1 and doc.title is None:
                doc.title = heading
            headings.push(level, heading)
            continue
        if not line.strip():
            flush()
            continue
        if re.match(r"^\s*(\|?\s*:?-{3,}:?\s*\|?)+\s*$", line):  # table separator row
            continue
        paragraph.append(_strip_md_inline(line.strip()))
    flush()
    if not doc.blocks:
        raise ParseError("The Markdown file contains no text.")
    return doc


# --- Plain text -------------------------------------------------------------------------


def parse_txt(text: str) -> ParsedDocument:
    doc = ParsedDocument()
    headings = HeadingTracker()
    lines = normalize_text(text).split("\n")
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            doc.blocks.append(Block(" ".join(paragraph), None, headings.path))
            paragraph.clear()

    for i, raw in enumerate(lines):
        line = raw.strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if re.fullmatch(r"[=\-~]{3,}", line):
            continue  # underline of a setext-style heading, handled below
        if not line:
            flush()
            continue
        underlined = re.fullmatch(r"[=\-~]{3,}", nxt) is not None
        level = 1 if underlined and nxt.startswith("=") else 2 if underlined else None
        if level is None and not paragraph and (not nxt or i == 0):
            level = guess_heading_level(line)
        if level is not None:
            flush()
            if doc.title is None and i < 3:
                doc.title = line
            headings.push(level, line)
            continue
        if _BULLET.match(line):
            flush()
        paragraph.append(line)
    flush()
    if not doc.blocks:
        raise ParseError("The text file contains no text.")
    return doc


# --- HTML -------------------------------------------------------------------------------

_HTML_BLOCKS = [
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "li",
    "pre",
    "blockquote",
    "tr",
    "dt",
    "dd",
]


def parse_html(text: str) -> ParsedDocument:
    soup = BeautifulSoup(text, "html.parser")
    for tag in soup(
        ["script", "style", "noscript", "template", "nav", "footer", "svg", "iframe", "form"]
    ):
        tag.decompose()

    doc = ParsedDocument()
    if soup.title and soup.title.string:
        doc.title = normalize_text(soup.title.string)

    headings = HeadingTracker()
    root = soup.body or soup
    block_set = set(_HTML_BLOCKS)
    for el in root.find_all(_HTML_BLOCKS):
        if not isinstance(el, Tag):
            continue
        name = el.name or ""
        if name.startswith("h") and len(name) == 2:
            heading = normalize_text(el.get_text(" "))
            if heading:
                if name == "h1" and doc.title is None:
                    doc.title = heading
                headings.push(int(name[1]), heading)
            continue
        # Skip containers whose nested blocks will be emitted on their own.
        if any(isinstance(d, Tag) and d.name in block_set for d in el.descendants):
            continue
        if name == "tr":
            cells = [normalize_text(c.get_text(" ")) for c in el.find_all(["td", "th"])]
            content = " | ".join(c for c in cells if c)
        else:
            content = normalize_text(el.get_text(" "))
            if name == "li":
                content = f"- {content}"
        if content:
            doc.blocks.append(Block(content, None, headings.path))

    if not doc.blocks:
        raise ParseError("The HTML file contains no readable text.")
    return doc


def decode_text(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="replace")


def parse_document(file_type: str, data: bytes) -> ParsedDocument:
    if file_type == "pdf":
        return parse_pdf(data)
    if file_type == "docx":
        return parse_docx(data)
    if file_type == "md":
        return parse_markdown(decode_text(data))
    if file_type == "html":
        return parse_html(decode_text(data))
    if file_type == "txt":
        return parse_txt(decode_text(data))
    raise ParseError(f"No parser for file type '{file_type}'.")
