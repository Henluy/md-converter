"""Job-creation endpoint.

``POST /jobs`` accepts multipart-encoded files, validates each one,
persists them to ``/data/input/{uuid}_{stem}{ext}``, creates a job row
together with one file row per upload, and dispatches a Celery task per
file. The HTTP response returns the freshly-created job for the client
to poll (ticket 13 will add ``GET /jobs/{id}``).
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from uuid import UUID

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.config import get_settings
from app.converters import OutputFormat
from app.converters.base import MEDIA_EXTENSIONS, media_dir_for, sanitise_filename
from app.db_sync import sync_session_scope
from app.models.api import FileRead, JobRead
from app.models.db import FileRow, JobRow
from app.rate_limit import limiter, write_limit
from app.security import (
    FileTooLargeError,
    FileValidationError,
    MimeTypeMismatchError,
    PathTraversalError,
    UnsupportedExtensionError,
    safe_resolve_relative,
    validate_markdown_input,
    validate_upload,
)
from app.services import (
    JobValidationError,
    NewFileSpec,
    create_job,
    delete_job,
    fail_file,
    get_job,
    list_jobs,
    recompute_job_status,
)
from app.tasks import convert_file_task

router = APIRouter(prefix="/jobs", tags=["jobs"])
logger = logging.getLogger(__name__)


def _job_to_read(job: JobRow) -> JobRead:
    """Hand-roll the response: avoids loading related FileRows lazily after
    the session closes."""
    return JobRead(
        id=job.id,
        status=job.status,
        target_format=job.target_format,
        created_at=job.created_at,
        completed_at=job.completed_at,
        error_message=job.error_message,
        total_files=job.total_files or 0,
        processed_files=job.processed_files or 0,
        files=[_file_to_read(f) for f in job.files],
    )


def _file_to_read(file: FileRow) -> FileRead:
    return FileRead(
        id=file.id,
        job_id=file.job_id,
        original_filename=file.original_filename,
        original_format=file.original_format,
        status=file.status,
        converter_used=file.converter_used,
        output_path=file.output_path,
        size_bytes=file.size_bytes,
        pages=file.pages,
        error_message=file.error_message,
        warnings=file.warnings,
        quality_score=file.quality_score,
        quality_level=file.quality_level,
        created_at=file.created_at,
    )


async def _stash_upload(
    upload: UploadFile,
    *,
    data_dir: Path,
    max_bytes: int,
) -> tuple[Path, str, int]:
    """Stream the upload to ``/data/input/{uuid}_{sanitised}`` and return
    (absolute_path, relative_path, size_bytes). The on-disk name is
    UUID-prefixed so it can never collide with a user-controlled name.
    """
    original_name = upload.filename or "upload.bin"
    suffix = Path(original_name).suffix.lower()
    safe_stem = sanitise_filename(Path(original_name).stem)
    stored_filename = f"{uuid.uuid4().hex}_{safe_stem}{suffix}"

    relative_path = f"input/{stored_filename}"
    absolute_path = safe_resolve_relative(data_dir, relative_path)
    absolute_path.parent.mkdir(parents=True, exist_ok=True)

    total = 0
    with absolute_path.open("wb") as out:
        while chunk := await upload.read(1024 * 1024):
            total += len(chunk)
            if total > max_bytes:
                # Cleanly remove the partial file before raising.
                out.close()
                absolute_path.unlink(missing_ok=True)
                raise FileTooLargeError(
                    f"file {original_name!r} is bigger than {max_bytes} bytes"
                )
            out.write(chunk)
    return absolute_path, relative_path, total


@router.post(
    "",
    response_model=JobRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a conversion job from one or more uploaded files",
)
@limiter.limit(write_limit)  # type: ignore[untyped-decorator]
async def create_job_route(
    request: Request,
    files: list[UploadFile] = File(  # noqa: B008 — FastAPI dependency-injected default
        ..., description="Up to 50 files (max 100 MB each).",
    ),
    target_format: str = Form(
        "markdown",
        description="Output format: markdown (import, default), pdf, docx or epub (export).",
    ),
) -> JobRead:
    settings = get_settings()
    if not files:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "no files provided")
    if len(files) > settings.max_files_per_job:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"too many files: {len(files)} > max_files_per_job={settings.max_files_per_job}",
        )

    valid_targets = {fmt.value for fmt in OutputFormat}
    if target_format not in valid_targets:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"invalid target_format {target_format!r}; expected one of "
            f"{sorted(valid_targets)}",
        )
    # markdown = import (document → markdown); the rest = export (markdown → X),
    # which flips the accepted input to markdown.
    is_export = target_format != OutputFormat.markdown.value
    validate = validate_markdown_input if is_export else validate_upload

    data_dir = settings.data_dir
    max_bytes_per_file = settings.max_file_size_mb * 1024 * 1024
    specs: list[NewFileSpec] = []
    staged_paths: list[Path] = []

    # ---- 1. Stash every upload + validate ------------------------------
    try:
        for upload in files:
            absolute, relative, size_bytes = await _stash_upload(
                upload, data_dir=data_dir, max_bytes=max_bytes_per_file
            )
            staged_paths.append(absolute)
            try:
                detected = validate(absolute, max_file_size_mb=settings.max_file_size_mb)
            except (
                UnsupportedExtensionError,
                MimeTypeMismatchError,
                FileTooLargeError,
                FileValidationError,
            ) as exc:
                # Don't leave the streamed-to-disk file behind on rejection.
                for p in staged_paths:
                    p.unlink(missing_ok=True)
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    f"{upload.filename}: {exc}",
                ) from exc

            specs.append(
                NewFileSpec(
                    original_filename=upload.filename or absolute.name,
                    stored_filename=absolute.name,
                    original_format=detected.extension,
                    storage_path=relative,
                    size_bytes=size_bytes,
                )
            )
    except (FileTooLargeError, PathTraversalError) as exc:
        # Clean any partial files staged before the failure surfaced.
        for p in staged_paths:
            p.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    # ---- 2. Persist the job row ----------------------------------------
    def _persist() -> tuple[UUID, JobRead, list[UUID]]:
        with sync_session_scope() as session:
            job = create_job(session, specs, target_format=target_format)
            return job.id, _job_to_read(job), [f.id for f in job.files]

    try:
        # Sync SQLAlchemy: run it in the threadpool, not on the event loop.
        job_id, response, file_ids = await run_in_threadpool(_persist)
    except JobValidationError as exc:
        for p in staged_paths:
            p.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    # ---- 3. Dispatch one task per file ---------------------------------
    def _dispatch() -> None:
        for index, file_id in enumerate(file_ids):
            try:
                convert_file_task.delay(file_id=str(file_id))
            except Exception:
                # Redis down: the job row exists but no task will ever run.
                # Fail the files not yet queued so the job ends, then 503.
                with sync_session_scope() as session:
                    for pending in file_ids[index:]:
                        fail_file(
                            session,
                            pending,
                            error_message="QueueUnavailable: task broker unreachable",
                        )
                    recompute_job_status(session, job_id)
                raise
            logger.info("dispatched file_id=%s for job_id=%s", file_id, job_id)

    await run_in_threadpool(_dispatch)
    return response


@router.get(
    "",
    response_model=list[JobRead],
    summary="List recent jobs (newest first)",
)
def list_jobs_route(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[JobRead]:
    with sync_session_scope() as session:
        return [_job_to_read(j) for j in list_jobs(session, limit=limit, offset=offset)]


@router.get(
    "/{job_id}",
    response_model=JobRead,
    summary="Fetch a job and its files",
)
def get_job_route(job_id: UUID) -> JobRead:
    with sync_session_scope() as session:
        job = get_job(session, job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
        return _job_to_read(job)


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a job, its files rows, and the files on disk",
)
@limiter.limit(write_limit)  # type: ignore[untyped-decorator]
def delete_job_route(request: Request, job_id: UUID) -> None:
    del request  # consumed by the rate limiter
    settings = get_settings()
    try:
        with sync_session_scope() as session:
            relative_paths = delete_job(session, job_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    # Best-effort filesystem cleanup AFTER the DB commit so we never orphan
    # rows; any path-traversal in storage is filtered by safe_resolve_relative.
    for rel in relative_paths:
        try:
            absolute = safe_resolve_relative(settings.data_dir, rel)
        except PathTraversalError:
            logger.warning(
                "skipped suspicious path during delete job_id=%s path=%s",
                job_id, rel,
            )
            continue
        if absolute.is_file():
            try:
                absolute.unlink()
            except OSError as exc:
                logger.warning(
                    "could not delete %s for job_id=%s: %s", absolute, job_id, exc
                )

    # Drop the whole per-job output directory: it also holds the per-file
    # ``<stem>_media/`` image folders, which the loop above does not list.
    # Leaving them behind made the data dir grow without end.
    try:
        output_dir = safe_resolve_relative(
            settings.data_dir, f"output/{job_id}"
        )
        if output_dir.is_dir():
            shutil.rmtree(output_dir)
    except (PathTraversalError, OSError) as exc:
        logger.warning("could not remove output dir for job_id=%s: %s", job_id, exc)


@router.get(
    "/{job_id}/download",
    summary="Download every produced file (and its images) as a single .zip",
)
def download_job_zip_route(job_id: UUID) -> FileResponse:
    """Builds the ZIP in a temporary file (not in RAM), then streams it.

    Each markdown keeps its ``<stem>_media/`` folder next to it, so the image
    references inside the archive resolve.
    """
    settings = get_settings()
    with sync_session_scope() as session:
        job = get_job(session, job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
        ready_files = [
            (f.original_filename, f.output_path) for f in job.files if f.output_path
        ]
    if not ready_files:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "no converted file is available yet"
        )

    # Resolve every path — guards against tampered DB rows and dead files.
    resolved: list[tuple[str, Path]] = []
    seen_names: set[str] = set()
    for original_filename, output_path in ready_files:
        try:
            absolute = safe_resolve_relative(settings.data_dir, output_path)
        except PathTraversalError:
            continue
        if not absolute.is_file():
            continue
        stem = sanitise_filename(Path(original_filename).stem)
        # Use the real output extension so exports zip as .pdf/.docx/.epub.
        ext = absolute.suffix or ".md"
        name = f"{stem}{ext}"
        n = 1
        while name.lower() in seen_names:
            n += 1
            name = f"{stem}-{n}{ext}"
        seen_names.add(name.lower())
        resolved.append((name, absolute))
        media_dir = media_dir_for(absolute)
        if media_dir.is_dir():
            for image in sorted(media_dir.iterdir()):
                if image.is_file() and image.suffix.lower() in MEDIA_EXTENSIONS:
                    resolved.append((f"{media_dir.name}/{image.name}", image))

    if not resolved:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "all output files are missing on disk"
        )

    tmp = tempfile.NamedTemporaryFile(  # noqa: SIM115 — closed + removed by the background task
        prefix="md-converter-", suffix=".zip", delete=False
    )
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for arcname, abspath in resolved:
                zf.write(abspath, arcname=arcname)
    finally:
        tmp.close()

    archive_name = f"md-converter-{job_id}.zip"
    return FileResponse(
        path=tmp.name,
        media_type="application/zip",
        filename=archive_name,
        headers={"Cache-Control": "private, max-age=0, must-revalidate"},
        background=BackgroundTask(os.unlink, tmp.name),
    )
