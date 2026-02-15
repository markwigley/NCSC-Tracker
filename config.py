"""
Configuration for the NC Supreme Court Petition Tracker.

Loads settings from environment variables (.env file).
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# URLs
# ---------------------------------------------------------------------------
PETITIONS_PAGE_URL = "https://appellate.nccourts.org/petitions.php"
PETITIONS_PDF_BASE_URL = "https://appellate.nccourts.org/petitions/"
APPELLATE_COURTS_SEARCH_URL = "https://www.ncappellatecourts.org/search.php"
APPELLATE_COURTS_SHOW_FILE_URL = "https://www.ncappellatecourts.org/show-file.php"
DOCKET_SHEET_URL = "https://appellate.nccourts.org/dockets.php"

# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
EMAIL_SENDER = os.getenv("EMAIL_SENDER", "4thcircuitappeals@gmail.com")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD", "")
EMAIL_RECIPIENTS = [
    addr.strip()
    for addr in os.getenv("EMAIL_RECIPIENTS", "mswigley@wardandsmith.com").split(",")
    if addr.strip()
]

# ---------------------------------------------------------------------------
# Anthropic API
# ---------------------------------------------------------------------------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------
RUN_DAY = "friday"
RUN_TIME = "18:00"  # 6 PM Eastern
TIMEZONE = "US/Eastern"
LOOKBACK_DAYS = 7

# ---------------------------------------------------------------------------
# HTTP request headers (mimic a real browser)
# ---------------------------------------------------------------------------
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# ---------------------------------------------------------------------------
# Directories
# ---------------------------------------------------------------------------
DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
