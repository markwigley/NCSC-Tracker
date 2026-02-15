"""
PDF downloading and text extraction utilities.
"""

import io
import logging
import requests
import pdfplumber
import config

logger = logging.getLogger(__name__)


def download_pdf(url: str) -> bytes | None:
    """Download a PDF from the given URL and return its raw bytes."""
    try:
        resp = requests.get(url, headers=config.REQUEST_HEADERS, timeout=30)
        resp.raise_for_status()
        if "application/pdf" in resp.headers.get("Content-Type", ""):
            return resp.content
        # Some servers don't set the right content-type; try anyway
        if resp.content[:5] == b"%PDF-":
            return resp.content
        logger.warning("Response from %s is not a PDF (Content-Type: %s)",
                       url, resp.headers.get("Content-Type"))
        return None
    except requests.RequestException as exc:
        logger.error("Failed to download PDF from %s: %s", url, exc)
        return None


def extract_text(pdf_bytes: bytes) -> str:
    """Extract all text from a PDF, page by page."""
    text_parts: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
    except Exception as exc:
        logger.error("Failed to extract text from PDF: %s", exc)
    return "\n\n".join(text_parts)


def extract_tables(pdf_bytes: bytes) -> list[list[list[str]]]:
    """
    Extract tables from a PDF using pdfplumber's table detection.

    Returns a list of tables, where each table is a list of rows,
    and each row is a list of cell strings.
    """
    all_tables: list[list[list[str]]] = []
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                if tables:
                    for table in tables:
                        cleaned = []
                        for row in table:
                            cleaned.append([
                                (cell or "").strip() for cell in row
                            ])
                        all_tables.append(cleaned)
    except Exception as exc:
        logger.error("Failed to extract tables from PDF: %s", exc)
    return all_tables
