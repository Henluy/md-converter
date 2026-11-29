"""Per-file media folders: images of one file never leak into another."""

from __future__ import annotations

from pathlib import Path

from app.converters.base import media_dir_for, write_cleaned_markdown


def test_two_files_of_one_job_keep_their_own_images(tmp_path: Path) -> None:
    """Regression: both files used to be rewritten to a shared ``media/``
    folder, so the second file displayed the first file's images."""
    for name in ("aaa_first", "bbb_second"):
        output = tmp_path / f"{name}.md"
        media = media_dir_for(output)
        media.mkdir()
        (media / "img.png").write_bytes(name.encode())
        write_cleaned_markdown(output, f"![x]({media}/img.png)\n", media_dir=media)

    for name in ("aaa_first", "bbb_second"):
        md = (tmp_path / f"{name}.md").read_text(encoding="utf-8")
        ref = md.split("](", 1)[1].split(")", 1)[0]
        assert ref == f"{name}_media/img.png"
        assert (tmp_path / ref).read_bytes() == name.encode()
