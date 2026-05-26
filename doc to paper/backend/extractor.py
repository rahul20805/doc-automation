"""DOCX question extraction engine."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional
from zipfile import BadZipFile

import regex as re
from docx import Document
from docx.document import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph


class ExtractionError(RuntimeError):
    """Raised when a DOCX file cannot be read or parsed."""


class NoQuestionsFoundError(ExtractionError):
    """Raised when no serial-wise questions are detected."""


@dataclass(frozen=True)
class ExtractedQuestion:
    """A single extracted question in source order."""

    index: int
    text: str
    source_serial: str


DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")
WHITESPACE_PATTERN = re.compile(r"[ \t\f\v]+")

QUESTION_START_PATTERNS = (
    re.compile(
        r"^\s*(?:Q(?:uestion)?|Que(?:stion)?)\s*[\.\-:#]?\s*"
        r"([0-9०-९]{1,4})\s*[\.\)\]:\-]?\s*(.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:प्रश्न|सवाल)\s*([0-9०-९]{1,4})\s*[\.\)\]:\-]?\s*(.*)$",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*[\(\[]?\s*([0-9०-९]{1,4})\s*[\)\]\.\:\-]\s*(.*)$"),
)

NOISE_PATTERNS = (
    re.compile(r"^\s*$"),
    re.compile(r"^\s*[-_=]{3,}\s*$"),
    re.compile(r"^\s*page\s+[0-9०-९]+(?:\s+of\s+[0-9०-९]+)?\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:instructions?|निर्देश)\b.*$", re.IGNORECASE),
    re.compile(r"^\s*(?:section|खंड)\s+[A-Za-z0-9०-९]+\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:time\s*allowed|duration|total\s*marks|max(?:imum)?\s*marks)\b.*$", re.IGNORECASE),
)

OPTION_OR_ANSWER_PATTERNS = (
    re.compile(r"^\s*\(?[A-Da-d]\)?\s*[\.\)\:\-]\s+.+$"),
    re.compile(r"^\s*(?:option|विकल्प)\s*[A-Da-d0-9०-९]?\s*[\.\)\:\-]?\s+.+$", re.IGNORECASE),
    re.compile(r"^\s*(?:answer|ans\.?|correct\s+answer|उत्तर)\s*[\:\-].*$", re.IGNORECASE),
    re.compile(r"^\s*(?:solution|explanation|व्याख्या)\s*[\:\-]?.*$", re.IGNORECASE),
    re.compile(r"^\s*marks?\s*[0-9०-९]*\s*$", re.IGNORECASE),
)

INLINE_ANSWER_PATTERNS = (
    re.compile(r"\s+(?:answer|ans\.?|correct\s+answer)\s*[\:\-].*$", re.IGNORECASE),
    re.compile(r"\s+उत्तर\s*[\:\-].*$", re.IGNORECASE),
)


def extract_questions(docx_path: Path) -> list[ExtractedQuestion]:
    """Read a DOCX file and extract serial-wise questions in order."""

    document = _load_document(docx_path)
    lines = list(_iter_document_lines(document))
    questions = _extract_from_lines(lines)

    if not questions:
        raise NoQuestionsFoundError(
            "No serial-wise questions were found. Use numbering like 1., Q1., or Question 1."
        )

    return questions


def _load_document(docx_path: Path) -> DocxDocument:
    try:
        return Document(str(docx_path))
    except (PackageNotFoundError, BadZipFile, KeyError, ValueError) as exc:
        raise ExtractionError("The uploaded file is not a valid DOCX document.") from exc
    except PermissionError as exc:
        raise ExtractionError("The uploaded DOCX could not be read due to permissions.") from exc


def _iter_document_lines(document: DocxDocument) -> Iterator[str]:
    for block in _iter_block_items(document):
        if isinstance(block, Paragraph):
            yield from _split_text_lines(block.text)
        elif isinstance(block, Table):
            for row in block.rows:
                for cell in row.cells:
                    for nested_block in _iter_block_items(cell):
                        if isinstance(nested_block, Paragraph):
                            yield from _split_text_lines(nested_block.text)


def _iter_block_items(parent: DocxDocument | _Cell) -> Iterator[Paragraph | Table]:
    if isinstance(parent, DocxDocument):
        parent_element = parent.element.body
    elif isinstance(parent, _Cell):
        parent_element = parent._tc
    else:
        raise TypeError(f"Unsupported parent type: {type(parent)!r}")

    for child in parent_element.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, parent)
        elif isinstance(child, CT_Tbl):
            yield Table(child, parent)


def _split_text_lines(text: str) -> Iterator[str]:
    for raw_line in text.splitlines() or [text]:
        cleaned = clean_line(raw_line)
        if cleaned:
            yield cleaned


def _extract_from_lines(lines: Iterable[str]) -> list[ExtractedQuestion]:
    extracted: list[ExtractedQuestion] = []
    current_serial: Optional[str] = None
    current_lines: list[str] = []
    seen_questions: set[str] = set()

    def flush_current() -> None:
        nonlocal current_serial, current_lines

        if current_serial is None:
            return

        question_text = _build_question_text(current_lines)
        if question_text:
            duplicate_key = _question_key(question_text)
            if duplicate_key not in seen_questions:
                seen_questions.add(duplicate_key)
                extracted.append(
                    ExtractedQuestion(
                        index=len(extracted) + 1,
                        text=question_text,
                        source_serial=current_serial,
                    )
                )

        current_serial = None
        current_lines = []

    for line in lines:
        question_start = _match_question_start(line)
        if question_start:
            flush_current()
            current_serial, first_line = question_start
            if first_line and not _is_unwanted_line(first_line):
                current_lines.append(first_line)
            continue

        if current_serial is None:
            continue

        if _is_unwanted_line(line):
            continue

        current_lines.append(line)

    flush_current()
    return extracted


def _match_question_start(line: str) -> Optional[tuple[str, str]]:
    for pattern in QUESTION_START_PATTERNS:
        match = pattern.match(line)
        if match:
            serial = match.group(1).translate(DEVANAGARI_DIGITS)
            remainder = clean_line(match.group(2))
            return serial, remainder
    return None


def clean_line(text: str) -> str:
    """Normalize control characters and whitespace without losing Unicode text."""

    text = CONTROL_CHARS_PATTERN.sub("", text)
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = WHITESPACE_PATTERN.sub(" ", text)
    return text.strip()


def _build_question_text(lines: Iterable[str]) -> str:
    cleaned_lines: list[str] = []

    for line in lines:
        cleaned = clean_line(line)
        if not cleaned or _is_unwanted_line(cleaned):
            continue

        cleaned = _strip_inline_answer(cleaned)
        if cleaned:
            cleaned_lines.append(cleaned)

    return "\n".join(cleaned_lines).strip()


def _strip_inline_answer(line: str) -> str:
    stripped = line
    for pattern in INLINE_ANSWER_PATTERNS:
        stripped = pattern.sub("", stripped)
    return clean_line(stripped)


def _is_unwanted_line(line: str) -> bool:
    return _is_noise_line(line) or _is_option_or_answer_line(line)


def _is_noise_line(line: str) -> bool:
    return any(pattern.match(line) for pattern in NOISE_PATTERNS)


def _is_option_or_answer_line(line: str) -> bool:
    return any(pattern.match(line) for pattern in OPTION_OR_ANSWER_PATTERNS)


def _question_key(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text)
    return normalized.casefold().strip()

