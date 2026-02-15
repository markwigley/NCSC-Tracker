"""
AI-powered issue summarization using the Anthropic Claude API.

Takes the raw petition and opinion text and produces:
  1. Neutral issue descriptions (column 3 of the tracker table)
  2. Issue type/category labels (column 4 of the tracker table)
"""

import logging
import config

logger = logging.getLogger(__name__)

# Only import anthropic if API key is available
_client = None


def _get_client():
    """Lazily initialize the Anthropic client."""
    global _client
    if _client is None:
        if not config.ANTHROPIC_API_KEY:
            return None
        try:
            import anthropic
            _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        except ImportError:
            logger.warning(
                "anthropic package not installed. Issue summarization will "
                "use raw petition text instead."
            )
            return None
        except Exception as exc:
            logger.error("Failed to initialize Anthropic client: %s", exc)
            return None
    return _client


ISSUE_PROMPT = """\
You are a legal analyst summarizing North Carolina appellate court cases for a \
neutral petition tracker. You will be given the text of a Petition for \
Discretionary Review filed with the NC Supreme Court, and the Court of Appeals \
opinion (or order) in the same case.

Your tasks:

1. ISSUES: Identify the legal issues in the case. Start with the "Issues to Be \
Briefed" section of the petition if it exists. Rewrite each issue using neutral, \
objective language — remove any advocacy or slanted framing from the parties. \
Each issue should be a concise, clear statement of the legal question. Format \
them as a numbered list.

2. CATEGORIES: Identify the main legal topic areas / subject matter categories \
for this case. Examples: "Criminal Law," "Constitutional Law," "Employment," \
"Real Property," "Civil Procedure," "Evidence," "Family Law," "Administrative \
Law," "Insurance," "Torts," "Contracts," etc. List the most relevant categories \
as a comma-separated list.

Output your response in exactly this format:

ISSUES:
1. [First issue in neutral language]
2. [Second issue in neutral language]
...

CATEGORIES:
[Category1], [Category2], ...

Here is the petition text:
---
{petition_text}
---

Here is the Court of Appeals opinion/order text:
---
{opinion_text}
---
"""

FALLBACK_ISSUE_PROMPT = """\
You are a legal analyst. Given the following petition text from a North Carolina \
Supreme Court case, extract the "Issues to Be Briefed" and rewrite them in \
neutral, objective language. Also identify the main legal topic categories.

Output your response in exactly this format:

ISSUES:
1. [First issue in neutral language]
2. [Second issue in neutral language]
...

CATEGORIES:
[Category1], [Category2], ...

Petition text:
---
{petition_text}
---
"""


def analyze_issues(
    petition_text: str,
    opinion_text: str,
    case_name: str = "",
) -> tuple[str, str]:
    """
    Analyze the petition and opinion to produce neutral issue descriptions
    and category labels.

    Returns:
        (issues_html, categories_html) — formatted HTML strings for the
        tracker table columns.
    """
    client = _get_client()

    if client and (petition_text or opinion_text):
        return _analyze_with_ai(client, petition_text, opinion_text, case_name)

    # Fallback: extract issues directly from petition text without AI
    if petition_text:
        return _extract_issues_fallback(petition_text)

    return ("<em>Issues pending review</em>", "<em>TBD</em>")


def _analyze_with_ai(
    client,
    petition_text: str,
    opinion_text: str,
    case_name: str,
) -> tuple[str, str]:
    """Use the Claude API to analyze and summarize issues."""
    # Choose prompt based on available text
    if petition_text and opinion_text:
        prompt = ISSUE_PROMPT.format(
            petition_text=_truncate(petition_text, 12000),
            opinion_text=_truncate(opinion_text, 12000),
        )
    elif petition_text:
        prompt = FALLBACK_ISSUE_PROMPT.format(
            petition_text=_truncate(petition_text, 20000),
        )
    else:
        prompt = FALLBACK_ISSUE_PROMPT.format(
            petition_text=_truncate(opinion_text, 20000),
        )

    try:
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1500,
            messages=[{"role": "user", "content": prompt}],
        )
        response_text = message.content[0].text
        return _parse_ai_response(response_text)
    except Exception as exc:
        logger.error("AI analysis failed for %s: %s", case_name, exc)
        if petition_text:
            return _extract_issues_fallback(petition_text)
        return ("<em>Issues pending review</em>", "<em>TBD</em>")


def _parse_ai_response(text: str) -> tuple[str, str]:
    """Parse the structured AI response into issues HTML and categories HTML."""
    issues_html = ""
    categories_html = ""

    # Split on ISSUES: and CATEGORIES:
    parts = text.split("CATEGORIES:")
    issues_part = parts[0]
    categories_part = parts[1].strip() if len(parts) > 1 else ""

    # Parse issues
    issues_part = issues_part.replace("ISSUES:", "").strip()
    issue_lines = []
    for line in issues_part.split("\n"):
        line = line.strip()
        if line and line[0].isdigit():
            # Remove the numbering prefix
            clean = line.lstrip("0123456789.").strip()
            if clean:
                issue_lines.append(clean)

    if issue_lines:
        items = "".join(f"<li>{issue}</li>" for issue in issue_lines)
        issues_html = f"<ol>{items}</ol>"
    else:
        issues_html = f"<p>{issues_part}</p>"

    # Parse categories
    if categories_part:
        cats = [c.strip() for c in categories_part.split(",") if c.strip()]
        categories_html = ", ".join(cats)
    else:
        categories_html = "<em>TBD</em>"

    return issues_html, categories_html


def _extract_issues_fallback(petition_text: str) -> tuple[str, str]:
    """
    Extract issues directly from petition text without AI.

    Looks for an "Issues to Be Briefed" section or similar heading.
    """
    import re

    issues_html = ""
    categories_html = "<em>See petition</em>"

    # Look for "Issues" section
    patterns = [
        r"(?i)issues?\s+to\s+be\s+briefed[:\s]*\n(.*?)(?:\n\s*\n|\Z)",
        r"(?i)issues?\s+presented[:\s]*\n(.*?)(?:\n\s*\n|\Z)",
        r"(?i)questions?\s+presented[:\s]*\n(.*?)(?:\n\s*\n|\Z)",
    ]

    for pattern in patterns:
        match = re.search(pattern, petition_text, re.DOTALL)
        if match:
            issues_text = match.group(1).strip()
            # Try to split into individual issues
            issue_lines = re.split(r"\n\s*\d+[.)]\s*", issues_text)
            issue_lines = [line.strip() for line in issue_lines if line.strip()]

            if issue_lines:
                items = "".join(f"<li>{issue}</li>" for issue in issue_lines)
                issues_html = f"<ol>{items}</ol>"
            else:
                issues_html = f"<p>{issues_text}</p>"
            break

    if not issues_html:
        issues_html = "<em>Issues pending review</em>"

    return issues_html, categories_html


def _truncate(text: str, max_chars: int) -> str:
    """Truncate text to a maximum character count, preserving whole words."""
    if len(text) <= max_chars:
        return text
    truncated = text[:max_chars]
    last_space = truncated.rfind(" ")
    if last_space > max_chars * 0.8:
        truncated = truncated[:last_space]
    return truncated + "\n\n[... truncated for length ...]"
