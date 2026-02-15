"""
Scraper for the NC Appellate Courts eFiling site (ncappellatecourts.org).

Searches for cases by number, locates Opinion and Petition documents,
and constructs URLs for docket pages and document downloads.
"""

import re
import logging
from dataclasses import dataclass
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

import config
import pdf_reader

logger = logging.getLogger(__name__)


@dataclass
class CaseDocuments:
    """Documents and URLs gathered for a single case."""
    sc_number: str
    coa_number: str
    case_name: str

    # URLs for the tracker table
    sc_docket_url: str = ""
    coa_opinion_url: str = ""

    # Downloaded text content for analysis
    opinion_text: str = ""
    petition_text: str = ""


def build_sc_docket_url(sc_number: str) -> str:
    """
    Build the Supreme Court docket sheet URL from a petition case number.

    SC case numbers look like "5P26" or "3P23-7":
      - The number before P is the case number
      - The two digits after P are the year (26 -> 2026)
      - Optional suffix like -7 is the sub-docket sequence

    Docket URL format:
      https://appellate.nccourts.org/dockets.php?court=1&docket=1-{year}-{num}-{seq}
    """
    match = re.match(r"(\d+)P(\d{2})(?:-(\d+))?", sc_number)
    if not match:
        logger.warning("Could not parse SC case number: %s", sc_number)
        return ""

    case_num = int(match.group(1))
    year_short = int(match.group(2))
    seq = int(match.group(3)) if match.group(3) else 1

    year = 2000 + year_short if year_short < 50 else 1900 + year_short
    docket_id = f"1-{year}-{case_num:04d}-{seq:03d}"

    return f"{config.DOCKET_SHEET_URL}?court=1&docket={docket_id}"


def build_coa_docket_url(coa_number: str) -> str:
    """
    Build the Court of Appeals docket sheet URL from a COA case number.

    COA case numbers look like "COA25-325":
      - The two digits after COA are the year
      - The number after the dash is the case number

    Docket URL format:
      https://appellate.nccourts.org/dockets.php?court=2&docket=2-{year}-{num}-001
    """
    match = re.match(r"COA(\d{2})-(\d+)", coa_number)
    if not match:
        logger.warning("Could not parse COA case number: %s", coa_number)
        return ""

    year_short = int(match.group(1))
    case_num = int(match.group(2))

    year = 2000 + year_short if year_short < 50 else 1900 + year_short
    docket_id = f"2-{year}-{case_num:04d}-001"

    return f"{config.DOCKET_SHEET_URL}?court=2&docket={docket_id}"


def search_appellate_courts(
    case_number: str,
    court: str = "2",
    file_type: str = "",
) -> list[dict]:
    """
    Search ncappellatecourts.org for documents related to a case.

    Args:
        case_number: The case number to search for (e.g., "COA25-325" or "5P26").
        court: "1" for Supreme Court, "2" for Court of Appeals.
        file_type: Optional filter (e.g., "Opinion", "Petition").

    Returns:
        List of dicts with keys: title, url, document_id, file_type, date.
    """
    session = requests.Session()
    session.headers.update(config.REQUEST_HEADERS)

    # First, load the search page to get any CSRF tokens or session cookies
    try:
        search_page = session.get(config.APPELLATE_COURTS_SEARCH_URL, timeout=30)
        search_page.raise_for_status()
    except requests.RequestException as exc:
        logger.error("Failed to load search page: %s", exc)
        return []

    # Parse the form to find field names
    soup = BeautifulSoup(search_page.text, "lxml")
    form = soup.find("form")

    # Build POST data for the search
    form_data = {
        "case_number": case_number,
        "court": court,
    }
    if file_type:
        form_data["file_type"] = file_type

    # Add any hidden fields from the form
    if form:
        for hidden in form.find_all("input", {"type": "hidden"}):
            name = hidden.get("name")
            value = hidden.get("value", "")
            if name:
                form_data[name] = value

    # Submit the search
    try:
        # Try POST first
        result_page = session.post(
            config.APPELLATE_COURTS_SEARCH_URL,
            data=form_data,
            timeout=30,
        )
        result_page.raise_for_status()
    except requests.RequestException:
        # Fall back to GET with params
        try:
            result_page = session.get(
                config.APPELLATE_COURTS_SEARCH_URL,
                params=form_data,
                timeout=30,
            )
            result_page.raise_for_status()
        except requests.RequestException as exc:
            logger.error("Failed to search for case %s: %s", case_number, exc)
            return []

    return _parse_search_results(result_page.text)


def _parse_search_results(html: str) -> list[dict]:
    """Parse search result HTML and extract document information."""
    soup = BeautifulSoup(html, "lxml")
    results: list[dict] = []

    # Look for document links in the results page.
    # Documents typically link to show-file.php?document_id=XXXXX
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if "show-file.php" in href or "document_id" in href:
            doc_id_match = re.search(r"document_id=(\d+)", href)
            if doc_id_match:
                doc_id = doc_id_match.group(1)
                # Determine the document type from surrounding text
                row = link.find_parent("tr")
                row_text = row.get_text(" ", strip=True) if row else ""
                link_text = link.get_text(strip=True)

                results.append({
                    "title": link_text,
                    "url": f"{config.APPELLATE_COURTS_SHOW_FILE_URL}?document_id={doc_id}",
                    "document_id": doc_id,
                    "file_type": _classify_document(link_text, row_text),
                    "context": row_text,
                })

    # Also look for links on a case detail / docket page
    # These might be structured differently (e.g., tabs for Opinion, Orders, etc.)
    for heading in soup.find_all(["a", "li", "span", "div"]):
        text = heading.get_text(strip=True).lower()
        if text in ("opinion", "orders", "petition", "briefs"):
            parent_link = heading.find_parent("a") or heading.find("a")
            if parent_link and parent_link.get("href"):
                href = parent_link["href"]
                full_url = urljoin(config.APPELLATE_COURTS_SEARCH_URL, href)
                results.append({
                    "title": text.capitalize(),
                    "url": full_url,
                    "document_id": "",
                    "file_type": text,
                    "context": "",
                })

    return results


def _classify_document(title: str, context: str) -> str:
    """Classify a document by its type based on title and context text."""
    combined = f"{title} {context}".lower()
    if "opinion" in combined:
        return "opinion"
    if "petition" in combined and "discretionary" in combined:
        return "petition"
    if "petition" in combined:
        return "petition"
    if "order" in combined:
        return "order"
    if "brief" in combined:
        return "brief"
    if "record" in combined:
        return "record"
    return "unknown"


def find_coa_opinion(coa_number: str) -> tuple[str, str]:
    """
    Find the Court of Appeals opinion for a case.

    Returns (opinion_url, opinion_text).
    If no opinion exists, falls back to the most recent order.
    """
    logger.info("Searching for COA opinion: %s", coa_number)

    # Search for the case on ncappellatecourts.org
    results = search_appellate_courts(coa_number, court="2")

    opinion_url = ""
    opinion_text = ""

    # Look for an Opinion document first
    for doc in results:
        if doc["file_type"] == "opinion":
            opinion_url = doc["url"]
            break

    # Fall back to most recent Order if no Opinion
    if not opinion_url:
        for doc in results:
            if doc["file_type"] == "order":
                opinion_url = doc["url"]
                break

    # Download and extract text from the opinion/order
    if opinion_url:
        pdf_bytes = pdf_reader.download_pdf(opinion_url)
        if pdf_bytes:
            opinion_text = pdf_reader.extract_text(pdf_bytes)
            logger.info("Downloaded opinion for %s (%d chars)", coa_number, len(opinion_text))
        else:
            logger.warning("Could not download opinion PDF for %s", coa_number)
    else:
        # Try the COA docket page directly for the opinion link
        opinion_url, opinion_text = _try_docket_for_opinion(coa_number)

    return opinion_url, opinion_text


def find_sc_petition(sc_number: str) -> tuple[str, str]:
    """
    Find the Supreme Court petition for discretionary review document.

    Returns (petition_url, petition_text).
    """
    logger.info("Searching for SC petition: %s", sc_number)

    results = search_appellate_courts(sc_number, court="1")

    petition_url = ""
    petition_text = ""

    for doc in results:
        if doc["file_type"] == "petition":
            petition_url = doc["url"]
            break

    if petition_url:
        pdf_bytes = pdf_reader.download_pdf(petition_url)
        if pdf_bytes:
            petition_text = pdf_reader.extract_text(pdf_bytes)
            logger.info("Downloaded petition for %s (%d chars)", sc_number, len(petition_text))
        else:
            logger.warning("Could not download petition PDF for %s", sc_number)
    else:
        logger.warning("Could not find petition document for %s", sc_number)

    return petition_url, petition_text


def _try_docket_for_opinion(coa_number: str) -> tuple[str, str]:
    """
    As a fallback, try loading the COA docket sheet page to find an opinion link.

    The docket sheet at appellate.nccourts.org/dockets.php has links
    to opinions near the top of the page.
    """
    docket_url = build_coa_docket_url(coa_number)
    if not docket_url:
        return "", ""

    try:
        resp = requests.get(docket_url, headers=config.REQUEST_HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.error("Failed to load COA docket for %s: %s", coa_number, exc)
        return "", ""

    soup = BeautifulSoup(resp.text, "lxml")

    # Look for opinion links on the docket page
    for link in soup.find_all("a", href=True):
        link_text = link.get_text(strip=True).lower()
        if "opinion" in link_text:
            href = link["href"]
            if not href.startswith("http"):
                href = urljoin(docket_url, href)

            pdf_bytes = pdf_reader.download_pdf(href)
            if pdf_bytes:
                text = pdf_reader.extract_text(pdf_bytes)
                return href, text

    # If no opinion, try "Orders" link and get the most recent order
    for link in soup.find_all("a", href=True):
        link_text = link.get_text(strip=True).lower()
        if "order" in link_text:
            href = link["href"]
            if not href.startswith("http"):
                href = urljoin(docket_url, href)

            pdf_bytes = pdf_reader.download_pdf(href)
            if pdf_bytes:
                text = pdf_reader.extract_text(pdf_bytes)
                return href, text

    return "", ""


def gather_case_documents(
    sc_number: str,
    coa_number: str,
    case_name: str,
) -> CaseDocuments:
    """
    Gather all documents and URLs for a single allowed case.

    This performs steps 4(a) and 4(b) from the tracker requirements:
      - Find the COA opinion (or most recent order)
      - Find the SC petition for discretionary review
      - Build docket URLs for linking
    """
    docs = CaseDocuments(
        sc_number=sc_number,
        coa_number=coa_number,
        case_name=case_name,
    )

    # Build docket URLs for the table links
    docs.sc_docket_url = build_sc_docket_url(sc_number)

    # Find and download the COA opinion
    if coa_number:
        docs.coa_opinion_url, docs.opinion_text = find_coa_opinion(coa_number)

    # Find and download the SC petition
    petition_url, docs.petition_text = find_sc_petition(sc_number)

    # If we didn't get the COA opinion URL from search, use the docket URL as fallback
    if not docs.coa_opinion_url and coa_number:
        docs.coa_opinion_url = build_coa_docket_url(coa_number)

    return docs
