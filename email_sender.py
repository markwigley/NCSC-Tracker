"""
Email sender for the NC Supreme Court Petition Tracker.

Sends the generated HTML table via Gmail SMTP.
Supports configurable recipients via environment variables.
"""

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config

logger = logging.getLogger(__name__)


def send_tracker_email(
    html_content: str,
    ruling_date: str,
    recipients: list[str] | None = None,
) -> bool:
    """
    Send the petition tracker report via email.

    Args:
        html_content: The full HTML email body.
        ruling_date: The ruling date string for the subject line.
        recipients: List of email addresses. Defaults to config.EMAIL_RECIPIENTS.

    Returns:
        True if the email was sent successfully, False otherwise.
    """
    if recipients is None:
        recipients = config.EMAIL_RECIPIENTS

    if not recipients:
        logger.error("No email recipients configured.")
        return False

    if not config.EMAIL_APP_PASSWORD:
        logger.error(
            "EMAIL_APP_PASSWORD is not set. "
            "Please configure it in your .env file. "
            "See .env.example for instructions on generating a Gmail App Password."
        )
        return False

    # Build the email message
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"NC Supreme Court — Petitions Allowed ({ruling_date})"
    msg["From"] = config.EMAIL_SENDER
    msg["To"] = ", ".join(recipients)

    # Plain text fallback
    plain_text = (
        f"NC Supreme Court Petitions Allowed — {ruling_date}\n\n"
        "This email contains an HTML table. Please view it in an "
        "HTML-capable email client.\n\n"
        "Source: https://appellate.nccourts.org/petitions.php"
    )
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_content, "html"))

    # Send via Gmail SMTP
    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(config.EMAIL_SENDER, config.EMAIL_APP_PASSWORD)
            server.sendmail(
                config.EMAIL_SENDER,
                recipients,
                msg.as_string(),
            )
        logger.info(
            "Email sent successfully to %s", ", ".join(recipients),
        )
        return True
    except smtplib.SMTPAuthenticationError:
        logger.error(
            "Gmail authentication failed. Make sure you are using a "
            "Gmail App Password (not your regular password). "
            "See .env.example for setup instructions."
        )
        return False
    except smtplib.SMTPException as exc:
        logger.error("Failed to send email: %s", exc)
        return False
    except Exception as exc:
        logger.error("Unexpected error sending email: %s", exc)
        return False
