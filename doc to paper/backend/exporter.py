"""DOCX generation and PDF export helpers."""

from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from .formatter import FormattedQuestion
from .utils import FINAL_DOCX_NAME, FINAL_PDF_NAME, SETTINGS


class DocumentExportError(RuntimeError):
    """Raised when the final DOCX cannot be generated."""


class PDFExportError(RuntimeError):
    """Raised when DOCX to PDF conversion fails."""


LOGGER = logging.getLogger("ai_mcq_automation.exporter")


def create_final_docx(
    questions: list[FormattedQuestion],
    output_path: Path,
    font_name: str = SETTINGS.document_font,
) -> Path:
    """Create a professionally formatted DOCX containing exact MCQ blocks."""

    if not questions:
        raise DocumentExportError("Cannot generate DOCX because no questions were formatted.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        document = Document()
        _configure_document(document, font_name)

        for index, question in enumerate(questions):
            _write_question_block(document, question, font_name)
            if index < len(questions) - 1:
                document.add_paragraph()

        document.save(str(output_path))
    except PermissionError as exc:
        raise DocumentExportError("Permission denied while writing the final DOCX.") from exc
    except Exception as exc:
        raise DocumentExportError("Failed to generate the final DOCX.") from exc

    return output_path


def convert_docx_to_pdf(docx_path: Path, pdf_path: Path) -> Path:
    """Convert a DOCX file to PDF using LibreOffice first, then docx2pdf."""

    if not docx_path.exists():
        raise PDFExportError(f"DOCX source does not exist: {docx_path}")

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    libreoffice_binary = _find_libreoffice_binary()

    if libreoffice_binary:
        try:
            return _convert_with_libreoffice(libreoffice_binary, docx_path, pdf_path)
        except PDFExportError:
            LOGGER.exception("LibreOffice PDF conversion failed.")

    if platform.system().lower() in {"windows", "darwin"}:
        return _convert_with_docx2pdf(docx_path, pdf_path)

    raise PDFExportError(
        "PDF export failed because LibreOffice was not available. "
        "Install LibreOffice headless or use the provided Docker image."
    )


def _configure_document(document: Document, font_name: str) -> None:
    section = document.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)

    style = document.styles["Normal"]
    style.font.name = font_name
    style.font.size = Pt(11)

    document.core_properties.title = "AI MCQ Question Paper"
    document.core_properties.subject = "Automated MCQ formatted question paper"


def _write_question_block(
    document: Document,
    question: FormattedQuestion,
    font_name: str,
) -> None:
    _add_paragraph(document, "Question", font_name, bold=True, space_after=0)
    document.add_paragraph()
    _add_paragraph(document, question.question_text, font_name, space_after=8)
    document.add_paragraph()
    _add_paragraph(document, "Type multiple_choice", font_name, bold=True, space_after=8)
    document.add_paragraph()

    for option_line in (
        "Option incorrect",
        "Option correct",
        "Option incorrect",
        "Option incorrect",
    ):
        _add_paragraph(document, option_line, font_name, space_after=2)

    document.add_paragraph()
    _add_paragraph(document, "Solution", font_name, bold=True, space_after=0)
    document.add_paragraph()
    _add_paragraph(document, "Marks 4", font_name, bold=True, space_after=8)


def _add_paragraph(
    document: Document,
    text: str,
    font_name: str,
    bold: bool = False,
    space_after: int = 4,
) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.line_spacing = 1.08

    run = paragraph.add_run()
    run.bold = bold
    run.font.size = Pt(11)
    _set_run_font(run, font_name)

    lines = text.splitlines() or [""]
    for index, line in enumerate(lines):
        if index > 0:
            run.add_break()
        run.add_text(line)


def _set_run_font(run, font_name: str) -> None:
    run.font.name = font_name
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.rFonts
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.append(r_fonts)

    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)
    r_fonts.set(qn("w:eastAsia"), font_name)
    r_fonts.set(qn("w:cs"), font_name)


def _find_libreoffice_binary() -> str | None:
    env_binary = os.getenv("LIBREOFFICE_BIN")
    if env_binary and Path(env_binary).exists():
        return env_binary

    candidates = [
        "soffice",
        "libreoffice",
        "lowriter",
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]

    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
        candidate_path = Path(candidate)
        if candidate_path.exists():
            return str(candidate_path)

    return None


def _convert_with_libreoffice(
    binary: str,
    docx_path: Path,
    pdf_path: Path,
) -> Path:
    with tempfile.TemporaryDirectory(prefix="lo_profile_") as profile_dir:
        command = [
            binary,
            f"-env:UserInstallation={Path(profile_dir).resolve().as_uri()}",
            "--headless",
            "--nologo",
            "--nofirststartwizard",
            "--convert-to",
            "pdf",
            "--outdir",
            str(pdf_path.parent),
            str(docx_path),
        ]

        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=SETTINGS.pdf_timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise PDFExportError("LibreOffice PDF conversion timed out.") from exc

    expected_pdf = pdf_path.parent / f"{docx_path.stem}.pdf"
    if completed.returncode != 0 or not expected_pdf.exists():
        raise PDFExportError(
            "LibreOffice conversion failed: "
            f"{completed.stderr.strip() or completed.stdout.strip()}"
        )

    if expected_pdf.resolve() != pdf_path.resolve():
        expected_pdf.replace(pdf_path)

    return pdf_path


def _convert_with_docx2pdf(docx_path: Path, pdf_path: Path) -> Path:
    try:
        from docx2pdf import convert

        convert(str(docx_path), str(pdf_path))
    except Exception as exc:
        raise PDFExportError(
            "docx2pdf conversion failed. On Windows or macOS, Microsoft Word "
            "must be installed for this fallback."
        ) from exc

    if not pdf_path.exists():
        raise PDFExportError("docx2pdf did not create a PDF file.")

    return pdf_path


def latest_output_paths(output_dir: Path = SETTINGS.output_dir) -> tuple[Path, Path]:
    """Return the required latest output filenames."""

    return output_dir / FINAL_DOCX_NAME, output_dir / FINAL_PDF_NAME
