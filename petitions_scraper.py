"""
Scraper for the NC Supreme Court petition rulings page.

Fetches https://appellate.nccourts.org/petitions.php, identifies new
ruling dates, downloads the corresponding PDF, and parses it to find
all cases where a petition was "Allowed."
"""

import re
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup

import config
import pdf_reader

logger = logging.getLogger(__name__)

# Regex patterns for parsing the petition PDF text
SC_CASE_PATTERN = re.compile(r"\b(\d+P\d{2}(?:-\d+)?)\b")
COA_CASE_PATTERN = re.compile(r"\b(COA\d{2}-\d+)\b")
ALLOWED_PATTERN = re.compile(r"\bAllowed\b", re.IGNORECASE)

# Date formats seen in petition links
DATE_FORMATS = [
    "%d %B %Y",    # "30 January 2026"
    "%B %d, %Y",   # "January 30, 2026"
    "%m/%d/%Y",    # "01/30/2026"
]


@dataclass
class AllowedCase:
    """A case where the Supreme Court allowed a petition."""
    sc_number: str          # e.g. "5P26"
    coa_number: str         # e.g. "COA25-325"
    case_name: str          # e.g. "State v. Smith"
    ruling_date: str        # e.g. "January 30, 2026"
    ruling_date_obj: datetime | None = None
    petition_types: list[str] = field(default_factory=list)


def fetch_petition_dates() -> list[tuple[str, datetime]]:
    """
    Fetch the petitions page and extract all ruling date links.

    Returns a list of (pdf_url, date) tuples sorted newest first.
    """
    try:
        resp = requests.get(
            config.PETITIONS_PAGE_URL,
            headers=config.REQUEST_HEADERS,
            timeout=30,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.error("Failed to fetch petitions page: %s", exc)
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    dates: list[tuple[str, datetime]] = []

    for link in soup.find_all("a", href=True):
        href = link["href"]
        # Match petition PDF links like /petitions/p-01302026.pdf
        match = re.search(r"p-(\d{2})(\d{2})(\d{4})\.pdf", href)
        if match:
            month, day, year = match.groups()
            try:
                dt = datetime(int(year), int(month), int(day))
            except ValueError:
                continue

            # Build absolute URL
            if href.startswith("http"):
                pdf_url = href
            elif href.startswith("/"):
                pdf_url = f"https://appellate.nccourts.org{href}"
            else:
                pdf_url = f"{config.PETITIONS_PDF_BASE_URL}{href.split('/')[-1]}"

            dates.append((pdf_url, dt))

    dates.sort(key=lambda x: x[1], reverse=True)
    return dates


def find_new_rulings(
    lookback_days: int = config.LOOKBACK_DAYS,
    reference_date: datetime | None = None,
) -> list[tuple[str, datetime]]:
    """
    Check for ruling dates within the last `lookback_days` days.

    Returns list of (pdf_url, date) for new rulings only.
    """
    if reference_date is None:
        reference_date = datetime.now()

    cutoff = reference_date - timedelta(days=lookback_days)
    all_dates = fetch_petition_dates()

    new_rulings = [
        (url, dt) for url, dt in all_dates
        if dt >= cutoff
    ]

    if new_rulings:
        logger.info(
            "Found %d new ruling date(s) within the last %d days: %s",
            len(new_rulings),
            lookback_days,
            ", ".join(dt.strftime("%B %d, %Y") for _, dt in new_rulings),
        )
    else:
        logger.info(
            "No new rulings found within the last %d days.", lookback_days,
        )

    return new_rulings


def _parse_date_from_pdf_text(text: str) -> str | None:
    """Try to extract the ruling date from the PDF header text."""
    # Look for patterns like "30 January 2026" or "January 30, 2026"
    patterns = [
        re.compile(r"(\d{1,2}\s+\w+\s+\d{4})"),
        re.compile(r"(\w+\s+\d{1,2},?\s+\d{4})"),
    ]
    for pattern in patterns:
        match = pattern.search(text[:500])  # Check the header area
        if match:
            return match.group(1).strip()
    return None


def parse_petition_pdf(pdf_bytes: bytes, ruling_date: datetime) -> list[AllowedCase]:
    """
    Parse the petition rulings PDF and extract all cases marked "Allowed."

    The PDF is organized by petition type sections (e.g., PETITIONS FOR
    DISCRETIONARY REVIEW, PETITIONS FOR WRIT OF CERTIORARI, etc.).

    Each case entry contains:
      - Column 1: SC case number (e.g., "5P26")
      - Column 2: Case name / parties
      - Column 3: COA case number (e.g., "COA25-325")
      - Column 4: Petition type and ruling (Allowed / Denied / Dismissed)
    """
    full_text = pdf_reader.extract_text(pdf_bytes)
    if not full_text:
        logger.warning("Could not extract text from petition PDF.")
        return []

    ruling_date_str = ruling_date.strftime("%B %d, %Y")

    allowed_cases: list[AllowedCase] = []
    cases_by_sc = _extract_cases_from_text(full_text, ruling_date_str)

    # Also try table-based extraction as a supplement
    tables = pdf_reader.extract_tables(pdf_bytes)
    if tables:
        table_cases = _extract_cases_from_tables(tables, ruling_date_str)
        # Merge: prefer text-based but add any table-only cases
        existing_sc_nums = {c.sc_number for c in cases_by_sc}
        for case in table_cases:
            if case.sc_number not in existing_sc_nums:
                cases_by_sc.append(case)

    for case in cases_by_sc:
        if case.sc_number and case.coa_number:
            allowed_cases.append(case)
        elif case.sc_number:
            # Still include even without COA number (some cases may not have one)
            allowed_cases.append(case)

    logger.info(
        "Found %d allowed case(s) in the petition ruling PDF.",
        len(allowed_cases),
    )
    return allowed_cases


def _extract_cases_from_text(text: str, ruling_date_str: str) -> list[AllowedCase]:
    """
    Extract allowed cases by parsing the raw text of the petition PDF.

    Strategy:
      1. Split text into blocks by SC case number pattern.
      2. For each block, check if "Allowed" appears.
      3. If so, extract the COA case number and case name.
    """
    allowed_cases: list[AllowedCase] = []
    lines = text.split("\n")

    current_sc_num = None
    current_block_lines: list[str] = []
    case_blocks: list[tuple[str, list[str]]] = []

    for line in lines:
        sc_match = SC_CASE_PATTERN.match(line.strip())
        if sc_match:
            # Save previous block
            if current_sc_num:
                case_blocks.append((current_sc_num, current_block_lines))
            current_sc_num = sc_match.group(1)
            current_block_lines = [line]
        elif current_sc_num:
            current_block_lines.append(line)

    # Don't forget the last block
    if current_sc_num:
        case_blocks.append((current_sc_num, current_block_lines))

    for sc_num, block_lines in case_blocks:
        block_text = "\n".join(block_lines)

        if not ALLOWED_PATTERN.search(block_text):
            continue

        # Extract COA case number
        coa_match = COA_CASE_PATTERN.search(block_text)
        coa_num = coa_match.group(1) if coa_match else ""

        # Extract case name: typically on the first line after the SC number,
        # or in the same line. Look for "v." pattern.
        case_name = _extract_case_name(block_text)

        # Extract which specific petitions were allowed
        petition_types = _extract_allowed_petition_types(block_text)

        allowed_cases.append(AllowedCase(
            sc_number=sc_num,
            coa_number=coa_num,
            case_name=case_name,
            ruling_date=ruling_date_str,
            ruling_date_obj=None,
            petition_types=petition_types,
        ))

    return allowed_cases


def _extract_cases_from_tables(
    tables: list[list[list[str]]],
    ruling_date_str: str,
) -> list[AllowedCase]:
    """Extract allowed cases from table-formatted data."""
    allowed_cases: list[AllowedCase] = []

    for table in tables:
        for row in table:
            if len(row) < 4:
                continue
            # Check if any cell contains "Allowed"
            row_text = " ".join(row)
            if not ALLOWED_PATTERN.search(row_text):
                continue

            sc_match = SC_CASE_PATTERN.search(row_text)
            coa_match = COA_CASE_PATTERN.search(row_text)

            if sc_match:
                case_name = _extract_case_name(row_text)
                allowed_cases.append(AllowedCase(
                    sc_number=sc_match.group(1),
                    coa_number=coa_match.group(1) if coa_match else "",
                    case_name=case_name,
                    ruling_date=ruling_date_str,
                ))

    return allowed_cases


def _extract_case_name(text: str) -> str:
    """
    Extract the case name (e.g., 'State v. Smith') from a block of text.

    Looks for patterns like:
      - "State v. Smith"
      - "Doe v. Roe"
      - "In re Smith"
      - "In the Matter of Smith"
    """
    # Try "v." pattern first (most common)
    v_pattern = re.compile(
        r"([A-Z][A-Za-z\s.,'\-&]+?\s+v\.\s+[A-Z][A-Za-z\s.,'\-&]+?)(?:\s{2,}|\n|COA|$)"
    )
    match = v_pattern.search(text)
    if match:
        name = match.group(1).strip()
        # Clean up trailing punctuation
        name = re.sub(r"[,\s]+$", "", name)
        return name

    # Try "In re" pattern
    in_re_pattern = re.compile(
        r"(In\s+re\s+[A-Z][A-Za-z\s.,'\-&]+?)(?:\s{2,}|\n|COA|$)"
    )
    match = in_re_pattern.search(text)
    if match:
        name = match.group(1).strip()
        name = re.sub(r"[,\s]+$", "", name)
        return name

    # Try "In the Matter of" pattern
    matter_pattern = re.compile(
        r"(In\s+the\s+Matter\s+of\s+[A-Z][A-Za-z\s.,'\-&]+?)(?:\s{2,}|\n|COA|$)"
    )
    match = matter_pattern.search(text)
    if match:
        name = match.group(1).strip()
        name = re.sub(r"[,\s]+$", "", name)
        return name

    return "Unknown Case"


def _extract_allowed_petition_types(text: str) -> list[str]:
    """Extract the names of specific petitions that were 'Allowed' in a case block."""
    allowed_types: list[str] = []
    lines = text.split("\n")

    for i, line in enumerate(lines):
        if ALLOWED_PATTERN.search(line):
            # The petition type is usually on the same line or the line(s) before
            # Look for numbered entries like "1. PDR Under N.C.G.S. § 7A-31"
            numbered = re.match(r"\s*\d+\.\s*(.+?)(?:\s{2,}|Allowed)", line)
            if numbered:
                allowed_types.append(numbered.group(1).strip())
            else:
                # The type might be on the previous line
                if i > 0:
                    prev_line = lines[i - 1].strip()
                    if prev_line and not ALLOWED_PATTERN.search(prev_line):
                        allowed_types.append(prev_line)

    return allowed_types
