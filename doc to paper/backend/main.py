"""FastAPI application for the AI MCQ Question Paper Automation System."""

from __future__ import annotations

import os
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .exporter import (
    DocumentExportError,
    PDFExportError,
    convert_docx_to_pdf,
    create_final_docx,
    latest_output_paths,
)
from .extractor import ExtractionError, NoQuestionsFoundError, extract_questions
from .formatter import format_questions
from .utils import (
    FINAL_DOCX_NAME,
    FINAL_PDF_NAME,
    SETTINGS,
    UploadValidationError,
    build_download_url,
    configure_logging,
    ensure_directories,
    job_output_dir,
    read_latest_job_id,
    save_upload_file,
    validate_docx_filename,
    validate_job_id,
    write_latest_job_id,
)


LOGGER = configure_logging()


class FileDownload(BaseModel):
    filename: str
    download_url: str


class GeneratedFiles(BaseModel):
    docx: FileDownload
    pdf: FileDownload


class UploadResponse(BaseModel):
    status: Literal["success"] = "success"
    job_id: str
    question_count: int = Field(ge=1)
    files: GeneratedFiles


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "ai-mcq-question-paper-automation"


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_directories()
    LOGGER.info("AI MCQ Question Paper Automation API started.")
    yield
    LOGGER.info("AI MCQ Question Paper Automation API stopped.")


app = FastAPI(
    title="AI MCQ Question Paper Automation System",
    description="Upload DOCX files, extract questions, generate MCQ DOCX and PDF outputs.",
    version="1.0.0",
    lifespan=lifespan,
)

configured_origins = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
]
origins = configured_origins or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials="*" not in origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse()


@app.post("/upload", response_model=UploadResponse)
async def upload_docx(request: Request, file: UploadFile = File(...)) -> UploadResponse:
    """Accept a DOCX upload, process it, and return DOCX/PDF download links."""

    job_id = uuid.uuid4().hex
    upload_path: Optional[Path] = None

    try:
        safe_filename = validate_docx_filename(file.filename)
        output_dir = job_output_dir(job_id)
        output_dir.mkdir(parents=True, exist_ok=True)
        upload_path = SETTINGS.upload_dir / f"{job_id}_{safe_filename}"

        LOGGER.info("Upload received | job_id=%s | filename=%s", job_id, safe_filename)
        bytes_written = await save_upload_file(
            upload_file=file,
            destination=upload_path,
            max_bytes=SETTINGS.max_upload_bytes,
        )
        LOGGER.info("Upload saved | job_id=%s | bytes=%s", job_id, bytes_written)

        questions = extract_questions(upload_path)
        formatted_questions = format_questions(questions)
        LOGGER.info(
            "Questions extracted and formatted | job_id=%s | count=%s",
            job_id,
            len(formatted_questions),
        )

        final_docx_path = output_dir / FINAL_DOCX_NAME
        final_pdf_path = output_dir / FINAL_PDF_NAME

        create_final_docx(formatted_questions, final_docx_path)
        LOGGER.info("DOCX generated | job_id=%s | path=%s", job_id, final_docx_path)

        convert_docx_to_pdf(final_docx_path, final_pdf_path)
        LOGGER.info("PDF generated | job_id=%s | path=%s", job_id, final_pdf_path)

        latest_docx, latest_pdf = latest_output_paths()
        shutil.copy2(final_docx_path, latest_docx)
        shutil.copy2(final_pdf_path, latest_pdf)
        write_latest_job_id(job_id)

        request_base = str(request.base_url)
        return UploadResponse(
            job_id=job_id,
            question_count=len(formatted_questions),
            files=GeneratedFiles(
                docx=FileDownload(
                    filename=FINAL_DOCX_NAME,
                    download_url=build_download_url(request_base, "docx", job_id),
                ),
                pdf=FileDownload(
                    filename=FINAL_PDF_NAME,
                    download_url=build_download_url(request_base, "pdf", job_id),
                ),
            ),
        )

    except UploadValidationError as exc:
        LOGGER.warning("Upload rejected | job_id=%s | reason=%s", job_id, exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except NoQuestionsFoundError as exc:
        LOGGER.warning("No questions found | job_id=%s | reason=%s", job_id, exc)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ExtractionError as exc:
        LOGGER.exception("DOCX extraction failed | job_id=%s", job_id)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DocumentExportError as exc:
        LOGGER.exception("DOCX generation failed | job_id=%s", job_id)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except PDFExportError as exc:
        LOGGER.exception("PDF generation failed | job_id=%s", job_id)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except PermissionError as exc:
        LOGGER.exception("Permission error | job_id=%s", job_id)
        raise HTTPException(
            status_code=500,
            detail="The server does not have permission to read or write required files.",
        ) from exc
    except Exception as exc:
        LOGGER.exception("Unexpected processing failure | job_id=%s", job_id)
        raise HTTPException(
            status_code=500,
            detail="Unexpected server error while processing the DOCX upload.",
        ) from exc
    finally:
        await file.close()
        if upload_path:
            LOGGER.info(
                "Processing completed | job_id=%s | upload_path=%s",
                job_id,
                upload_path,
            )


@app.get("/download/docx")
async def download_docx(job_id: Optional[str] = Query(default=None)) -> FileResponse:
    path = _resolve_download_path(job_id, FINAL_DOCX_NAME)
    return FileResponse(
        str(path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=FINAL_DOCX_NAME,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/download/pdf")
async def download_pdf(job_id: Optional[str] = Query(default=None)) -> FileResponse:
    path = _resolve_download_path(job_id, FINAL_PDF_NAME)
    return FileResponse(
        str(path),
        media_type="application/pdf",
        filename=FINAL_PDF_NAME,
        headers={"Cache-Control": "no-store"},
    )


def _resolve_download_path(job_id: Optional[str], filename: str) -> Path:
    try:
        resolved_job_id = validate_job_id(job_id) if job_id else read_latest_job_id()
    except UploadValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not resolved_job_id:
        raise HTTPException(status_code=404, detail="No generated files are available yet.")

    file_path = job_output_dir(resolved_job_id) / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"{filename} is not available.")

    return file_path
