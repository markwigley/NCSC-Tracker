"""
HTML table generator for the NC Supreme Court Petition Tracker.

Produces a styled HTML table matching the format of the Fox Rothschild
NC Appellate Practice Blog petitions-allowed table:
  Column 1: Date petition was granted
  Column 2: Case name with links (SC docket + COA opinion)
  Column 3: Issues (neutral language)
  Column 4: Issue types / categories
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class TrackerEntry:
    """A single row in the petition tracker table."""
    ruling_date: str          # e.g. "January 30, 2026"
    case_name: str            # e.g. "State v. Smith"
    sc_docket_url: str        # Link to SC docket page
    coa_opinion_url: str      # Link to COA opinion document
    issues_html: str          # Formatted issues (HTML)
    categories_html: str      # Issue type categories (HTML)


# ---------------------------------------------------------------------------
# Inline CSS styles for the HTML email table
# (Email clients have limited CSS support, so we use inline styles.)
# ---------------------------------------------------------------------------

TABLE_STYLE = (
    "border-collapse: collapse; width: 100%; font-family: Georgia, 'Times New Roman', "
    "serif; font-size: 14px; line-height: 1.5; margin: 20px 0;"
)

HEADER_STYLE = (
    "background-color: #1a3a5c; color: #ffffff; padding: 12px 15px; "
    "text-align: left; font-weight: bold; border: 1px solid #1a3a5c; "
    "font-size: 14px;"
)

CELL_STYLE = (
    "padding: 12px 15px; border: 1px solid #ddd; vertical-align: top;"
)

CELL_STYLE_ALT = (
    "padding: 12px 15px; border: 1px solid #ddd; vertical-align: top; "
    "background-color: #f9f9f9;"
)

LINK_STYLE = "color: #1a3a5c; text-decoration: underline;"

DATE_STYLE = "white-space: nowrap; font-weight: bold;"


def generate_html_table(entries: list[TrackerEntry]) -> str:
    """
    Generate the full HTML table for the petition tracker.

    Produces a self-contained HTML table with inline styles suitable
    for email delivery.
    """
    if not entries:
        return "<p>No new allowed petitions found this week.</p>"

    rows_html = ""
    for i, entry in enumerate(entries):
        cell_style = CELL_STYLE_ALT if i % 2 == 1 else CELL_STYLE
        rows_html += _build_row(entry, cell_style)

    return f"""\
<table style="{TABLE_STYLE}">
  <thead>
    <tr>
      <th style="{HEADER_STYLE}">Date</th>
      <th style="{HEADER_STYLE}">Case</th>
      <th style="{HEADER_STYLE}">Issues</th>
      <th style="{HEADER_STYLE}">Issue Type(s)</th>
    </tr>
  </thead>
  <tbody>
{rows_html}
  </tbody>
</table>"""


def _build_row(entry: TrackerEntry, cell_style: str) -> str:
    """Build a single table row for one tracker entry."""
    # Column 1: Date
    date_cell = f'<span style="{DATE_STYLE}">{entry.ruling_date}</span>'

    # Column 2: Case name with links
    case_cell = f"<strong>{entry.case_name}</strong>"
    links = []
    if entry.sc_docket_url:
        links.append(
            f'<a href="{entry.sc_docket_url}" style="{LINK_STYLE}">'
            f"NC Supreme Court Docket</a>"
        )
    if entry.coa_opinion_url:
        links.append(
            f'<a href="{entry.coa_opinion_url}" style="{LINK_STYLE}">'
            f"COA Opinion</a>"
        )
    if links:
        case_cell += "<br>" + "<br>".join(links)

    # Column 3: Issues
    issues_cell = entry.issues_html

    # Column 4: Categories
    categories_cell = entry.categories_html

    return f"""\
    <tr>
      <td style="{cell_style}">{date_cell}</td>
      <td style="{cell_style}">{case_cell}</td>
      <td style="{cell_style}">{issues_cell}</td>
      <td style="{cell_style}">{categories_cell}</td>
    </tr>
"""


def generate_full_email_html(
    table_html: str,
    ruling_date: str,
) -> str:
    """
    Wrap the table in a complete HTML email document with header and footer.
    """
    return f"""\
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>NC Supreme Court Petition Tracker</title>
</head>
<body style="margin: 0; padding: 20px; background-color: #f5f5f5; \
font-family: Georgia, 'Times New Roman', serif;">
  <div style="max-width: 960px; margin: 0 auto; background-color: #ffffff; \
padding: 30px; border-radius: 4px; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
    <h1 style="color: #1a3a5c; font-size: 24px; margin-top: 0; \
border-bottom: 2px solid #1a3a5c; padding-bottom: 10px;">
      NC Supreme Court &mdash; Petitions Allowed
    </h1>
    <p style="color: #555; font-size: 14px;">
      The following petitions for discretionary review were <strong>allowed</strong>
      by the North Carolina Supreme Court on <strong>{ruling_date}</strong>.
    </p>
    {table_html}
    <hr style="border: none; border-top: 1px solid #ddd; margin: 30px 0 15px;">
    <p style="color: #999; font-size: 12px; margin: 0;">
      This report was automatically generated by the NC Supreme Court Petition Tracker.
      <br>
      Source: <a href="https://appellate.nccourts.org/petitions.php" \
style="color: #999;">appellate.nccourts.org/petitions.php</a>
    </p>
  </div>
</body>
</html>"""
