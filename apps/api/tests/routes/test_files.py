"""HTTP integration tests for /api/files/{file_id}/content."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from httpx import AsyncClient

from app.config import get_settings


@pytest.fixture
def override_data_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Path:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.mark.usefixtures("db_session_sync", "override_data_dir", "skip_if_no_pandoc")
async def test_file_content_returns_markdown(
    client: AsyncClient,
    epub_file: Path,
) -> None:
    """Upload + convert + GET content → returns text/markdown."""
    with epub_file.open("rb") as fh:
        post = await client.post(
            "/api/jobs",
            files={"files": (epub_file.name, fh.read(), "application/epub+zip")},
        )
    assert post.status_code == 201
    job = post.json()
    file_id = job["files"][0]["id"]

    response = await client.get(f"/api/files/{file_id}/content")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "Chapter One" in response.text


@pytest.mark.usefixtures("db_session_sync")
async def test_file_content_unknown_id_returns_404(client: AsyncClient) -> None:
    response = await client.get(
        "/api/files/00000000-0000-0000-0000-000000000000/content"
    )
    assert response.status_code == 404


@pytest.mark.usefixtures("db_session_sync", "override_data_dir", "skip_if_no_pandoc")
async def test_file_content_409_when_not_yet_converted(
    client: AsyncClient,
    db_session_sync,
    tmp_path: Path,
) -> None:
    """A file row without ``output_path`` returns 409."""
    from uuid import uuid4

    from app.services import NewFileSpec, create_job

    spec = NewFileSpec(
        original_filename="book.epub",
        stored_filename=f"{uuid4().hex}_book.epub",
        original_format=".epub",
        storage_path=f"input/{uuid4().hex}_book.epub",
        size_bytes=42,
    )
    job = create_job(db_session_sync, [spec])
    db_session_sync.commit()
    file_id = job.files[0].id

    response = await client.get(f"/api/files/{file_id}/content")
    assert response.status_code == 409


@pytest.mark.usefixtures("db_session_sync", "override_data_dir", "skip_if_no_pandoc")
async def test_file_download_sets_attachment_header(
    client: AsyncClient,
    epub_file: Path,
) -> None:
    with epub_file.open("rb") as fh:
        post = await client.post(
            "/api/jobs",
            files={"files": (epub_file.name, fh.read(), "application/epub+zip")},
        )
    assert post.status_code == 201
    file_id = post.json()["files"][0]["id"]

    response = await client.get(f"/api/files/{file_id}/download")
    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert 'attachment; filename="sample.md"' in disposition or "attachment" in disposition
    assert "Chapter One" in response.text


@pytest.mark.usefixtures("db_session_sync", "override_data_dir", "skip_if_no_pandoc")
async def test_job_zip_download_streams_archive(
    client: AsyncClient,
    epub_file: Path,
) -> None:
    import io
    import zipfile

    # Upload two EPUBs in the same job to verify multi-file zip
    with epub_file.open("rb") as fh:
        payload = fh.read()
    response = await client.post(
        "/api/jobs",
        files=[
            ("files", ("alpha.epub", payload, "application/epub+zip")),
            ("files", ("beta.epub", payload, "application/epub+zip")),
        ],
    )
    assert response.status_code == 201
    job_id = response.json()["id"]

    zip_response = await client.get(f"/api/jobs/{job_id}/download")
    assert zip_response.status_code == 200
    assert zip_response.headers["content-type"] == "application/zip"
    assert f'md-converter-{job_id}.zip' in zip_response.headers["content-disposition"]

    archive = zipfile.ZipFile(io.BytesIO(zip_response.content))
    names = archive.namelist()
    assert len(names) == 2
    assert {"alpha.md", "beta.md"} == set(names)


@pytest.mark.usefixtures("db_session_sync")
async def test_job_zip_unknown_returns_404(client: AsyncClient) -> None:
    response = await client.get(
        "/api/jobs/00000000-0000-0000-0000-000000000000/download"
    )
    assert response.status_code == 404


def _pdf_with_image(path: Path) -> Path:
    import pymupdf

    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 64), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    body = "The quick brown fox jumps over the lazy dog. " * 3
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i in range(30):
            page.insert_text((72, 80 + i * 14), body, fontsize=11)
        page.insert_image(pymupdf.Rect(300, 360, 540, 680), pixmap=pix)
        doc.save(str(path))
    return path


@pytest.mark.usefixtures("db_session_sync")
async def test_images_are_served_zipped_and_deleted(
    client: AsyncClient,
    override_data_dir: Path,
    tmp_path: Path,
) -> None:
    """Extracted images: reachable for the preview, shipped in the ZIP next to
    their markdown, and removed from disk when the job is deleted."""
    import io
    import re
    import zipfile

    pdf = _pdf_with_image(tmp_path / "illustrated.pdf")
    post = await client.post(
        "/api/jobs",
        files={"files": (pdf.name, pdf.read_bytes(), "application/pdf")},
    )
    assert post.status_code == 201
    job = post.json()
    file_id = job["files"][0]["id"]

    md = (await client.get(f"/api/files/{file_id}/content")).text
    match = re.search(r"\]\(([^)/]+_media)/([^)]+)\)", md)
    assert match, md[:400]
    folder, image = match.groups()

    served = await client.get(f"/api/files/{file_id}/media/{image}")
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"

    for bad in ("..%2F..%2Fsecret.png", "notes.txt"):
        assert (await client.get(f"/api/files/{file_id}/media/{bad}")).status_code in {400, 404}

    zipped = await client.get(f"/api/jobs/{job['id']}/download")
    assert zipped.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(zipped.content)).namelist()
    assert "illustrated.md" in names
    assert f"{folder}/{image}" in names

    assert (await client.delete(f"/api/jobs/{job['id']}")).status_code == 204
    assert not (override_data_dir / "output" / job["id"]).exists()
