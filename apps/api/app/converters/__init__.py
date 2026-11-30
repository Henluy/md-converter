"""Converter strategies (Strategy pattern over BaseConverter).

Each converter takes an input file path and returns a ConversionResult.
Routing (which converter handles which format) lives in router.py.
"""

from app.converters.base import BaseConverter, ConversionResult
from app.converters.errors import (
    ConversionError,
    ConverterUnavailableError,
    FormatNotSupportedError,
)
from app.converters.export import MarkdownExportConverter, OutputFormat
from app.converters.markitdown import MarkItDownConverter
from app.converters.ocr import OcrPdfConverter
from app.converters.pandoc import PandocConverter
from app.converters.pymupdf_converter import PymuPdfConverter
from app.converters.router import (
    DEFAULT_BY_FORMAT,
    ConverterRouter,
    RoutingDecision,
    TargetFormat,
)

__all__ = [
    "DEFAULT_BY_FORMAT",
    "BaseConverter",
    "ConversionError",
    "ConversionResult",
    "ConverterRouter",
    "ConverterUnavailableError",
    "FormatNotSupportedError",
    "MarkItDownConverter",
    "MarkdownExportConverter",
    "OcrPdfConverter",
    "OutputFormat",
    "PandocConverter",
    "PymuPdfConverter",
    "RoutingDecision",
    "TargetFormat",
    "build_default_registry",
]


def build_default_registry() -> dict[str, BaseConverter]:
    """Registry of converters available today.

    The OCR converter is always registered so scanned PDFs route to it, but
    it stays inert (raising a clear ``ConverterUnavailableError``) unless
    ``ENABLE_OCR=1`` and the ocrmypdf binary is present.
    """
    from app.config import get_settings

    settings = get_settings()
    pandoc = _configured_pandoc(settings.pandoc_path)
    return {
        "pandoc": PandocConverter(binary=pandoc),
        "pymupdf": PymuPdfConverter(),
        "markitdown": MarkItDownConverter(),
        "ocr": OcrPdfConverter(
            enabled=settings.enable_ocr, language=settings.ocr_language
        ),
        # Reverse direction: markdown → PDF/DOCX/EPUB. Selected by a job's
        # target_format, not by input-format routing.
        "export-pdf": MarkdownExportConverter(
            OutputFormat.pdf, binary=pandoc, pdf_engine=settings.export_pdf_engine
        ),
        "export-docx": MarkdownExportConverter(OutputFormat.docx, binary=pandoc),
        "export-epub": MarkdownExportConverter(OutputFormat.epub, binary=pandoc),
    }


def _configured_pandoc(path: str | None) -> str | None:
    """PANDOC_PATH from settings, or None to let converters search PATH."""
    import logging
    import shutil

    if not path:
        return None
    if shutil.which(path) is None:
        logging.getLogger(__name__).warning(
            "PANDOC_PATH=%s does not exist; using the pandoc found on PATH", path
        )
        return None
    return path
