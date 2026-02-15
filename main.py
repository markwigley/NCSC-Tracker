#!/usr/bin/env python3
"""
NC Supreme Court Petition Tracker — Main Orchestrator

This program:
  1. Checks https://appellate.nccourts.org/petitions.php for new rulings
     issued in the past 7 days.
  2. Downloads the ruling PDF and identifies all "allowed" petitions.
  3. For each allowed case, looks up documents on ncappellatecourts.org:
     - The Court of Appeals opinion (or most recent order)
     - The Supreme Court petition for discretionary review
  4. Uses AI (Claude) to summarize the issues in neutral language.
  5. Generates an HTML table matching the Fox Rothschild format.
  6. Emails the table to configured recipients.

Usage:
  python main.py              # Run the tracker (check for new rulings)
  python main.py --force      # Force run even if no new rulings in 7 days
  python main.py --date MMDDYYYY  # Process a specific ruling date
  python main.py --dry-run    # Run without sending email
"""

import argparse
import logging
import sys
from datetime import datetime

import petitions_scraper
import court_docs
import issue_analyzer
import table_generator
import email_sender
import pdf_reader
import config

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("tracker")


def run_tracker(
    force: bool = False,
    specific_date: str | None = None,
    dry_run: bool = False,
) -> bool:
    """
    Main tracker workflow.

    Args:
        force: If True, process the most recent ruling regardless of date.
        specific_date: Process a specific date in MMDDYYYY format.
        dry_run: If True, generate the table but don't send email.

    Returns:
        True if the tracker ran successfully, False otherwise.
    """
    logger.info("=" * 60)
    logger.info("NC Supreme Court Petition Tracker — Starting")
    logger.info("=" * 60)

    # ------------------------------------------------------------------
    # Step 1: Check for new rulings
    # ------------------------------------------------------------------
    if specific_date:
        # Process a specific date
        month = int(specific_date[:2])
        day = int(specific_date[2:4])
        year = int(specific_date[4:])
        ruling_dt = datetime(year, month, day)
        pdf_url = f"{config.PETITIONS_PDF_BASE_URL}p-{specific_date}.pdf"
        rulings = [(pdf_url, ruling_dt)]
        logger.info("Processing specific date: %s", ruling_dt.strftime("%B %d, %Y"))
    elif force:
        # Force: use the most recent ruling
        all_dates = petitions_scraper.fetch_petition_dates()
        if not all_dates:
            logger.error("Could not fetch any petition dates.")
            return False
        rulings = [all_dates[0]]
        logger.info("Force mode: processing most recent ruling.")
    else:
        # Normal mode: check for rulings in the last 7 days
        rulings = petitions_scraper.find_new_rulings()
        if not rulings:
            logger.info("No new rulings found. Nothing to do.")
            return True

    # ------------------------------------------------------------------
    # Process each ruling date
    # ------------------------------------------------------------------
    for pdf_url, ruling_dt in rulings:
        ruling_date_str = ruling_dt.strftime("%B %d, %Y")
        logger.info("Processing rulings from %s", ruling_date_str)

        success = _process_single_ruling(
            pdf_url, ruling_dt, ruling_date_str, dry_run,
        )
        if not success:
            logger.error("Failed to process ruling from %s", ruling_date_str)

    logger.info("=" * 60)
    logger.info("Tracker run complete.")
    logger.info("=" * 60)
    return True


def _process_single_ruling(
    pdf_url: str,
    ruling_dt: datetime,
    ruling_date_str: str,
    dry_run: bool,
) -> bool:
    """Process a single ruling date: download PDF, parse, analyze, email."""

    # ------------------------------------------------------------------
    # Step 2: Download and parse the petition ruling PDF
    # ------------------------------------------------------------------
    logger.info("Downloading petition PDF: %s", pdf_url)
    pdf_bytes = pdf_reader.download_pdf(pdf_url)

    if not pdf_bytes:
        logger.error("Failed to download petition PDF from %s", pdf_url)
        return False

    allowed_cases = petitions_scraper.parse_petition_pdf(pdf_bytes, ruling_dt)

    if not allowed_cases:
        logger.info("No allowed petitions found for %s.", ruling_date_str)
        return True

    logger.info(
        "Found %d allowed petition(s) for %s:",
        len(allowed_cases),
        ruling_date_str,
    )
    for case in allowed_cases:
        logger.info(
            "  %s — %s (COA: %s)",
            case.sc_number, case.case_name, case.coa_number,
        )

    # ------------------------------------------------------------------
    # Step 3-4: Gather documents for each case
    # ------------------------------------------------------------------
    tracker_entries: list[table_generator.TrackerEntry] = []

    for case in allowed_cases:
        logger.info(
            "Gathering documents for %s — %s ...",
            case.sc_number, case.case_name,
        )

        docs = court_docs.gather_case_documents(
            sc_number=case.sc_number,
            coa_number=case.coa_number,
            case_name=case.case_name,
        )

        # ------------------------------------------------------------------
        # Step 5c-d: Analyze issues using AI
        # ------------------------------------------------------------------
        logger.info("Analyzing issues for %s ...", case.case_name)

        issues_html, categories_html = issue_analyzer.analyze_issues(
            petition_text=docs.petition_text,
            opinion_text=docs.opinion_text,
            case_name=case.case_name,
        )

        # ------------------------------------------------------------------
        # Step 5: Build tracker table entry
        # ------------------------------------------------------------------
        entry = table_generator.TrackerEntry(
            ruling_date=ruling_date_str,
            case_name=case.case_name,
            sc_docket_url=docs.sc_docket_url,
            coa_opinion_url=docs.coa_opinion_url,
            issues_html=issues_html,
            categories_html=categories_html,
        )
        tracker_entries.append(entry)

    # ------------------------------------------------------------------
    # Step 5: Generate the HTML table
    # ------------------------------------------------------------------
    logger.info("Generating HTML table with %d entries ...", len(tracker_entries))

    html_table = table_generator.generate_html_table(tracker_entries)
    full_html = table_generator.generate_full_email_html(html_table, ruling_date_str)

    if dry_run:
        logger.info("Dry run — not sending email. HTML output:")
        print("\n" + full_html + "\n")
        # Also save to file
        output_path = f"tracker_output_{ruling_dt.strftime('%Y%m%d')}.html"
        with open(output_path, "w") as f:
            f.write(full_html)
        logger.info("HTML saved to %s", output_path)
        return True

    # ------------------------------------------------------------------
    # Step 6: Send the email
    # ------------------------------------------------------------------
    logger.info("Sending email to %s ...", ", ".join(config.EMAIL_RECIPIENTS))

    success = email_sender.send_tracker_email(
        html_content=full_html,
        ruling_date=ruling_date_str,
    )

    if success:
        logger.info("Email sent successfully!")
    else:
        logger.error("Failed to send email.")
        # Save HTML to file as backup
        output_path = f"tracker_output_{ruling_dt.strftime('%Y%m%d')}.html"
        with open(output_path, "w") as f:
            f.write(full_html)
        logger.info("HTML saved to %s as backup.", output_path)

    return success


def main():
    parser = argparse.ArgumentParser(
        description="NC Supreme Court Petition Tracker",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force processing the most recent ruling regardless of date.",
    )
    parser.add_argument(
        "--date",
        type=str,
        metavar="MMDDYYYY",
        help="Process a specific ruling date (e.g., 01302026).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate the table but don't send email (print to stdout).",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging.",
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    success = run_tracker(
        force=args.force,
        specific_date=args.date,
        dry_run=args.dry_run,
    )

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
