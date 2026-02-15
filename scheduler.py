#!/usr/bin/env python3
"""
Scheduler for the NC Supreme Court Petition Tracker.

Runs the tracker every Friday at 6:00 PM Eastern Time.

Usage:
  python scheduler.py          # Start the scheduler (runs as a daemon)
  python scheduler.py --once   # Run once immediately, then exit

For production deployment, you can also use a system cron job instead:
  # crontab -e
  # Run every Friday at 6 PM Eastern:
  # 0 18 * * 5 cd /path/to/NCSC-Tracker && /path/to/venv/bin/python main.py

Or use systemd, Docker, or any task scheduler of your choice.
"""

import argparse
import logging
import time
from datetime import datetime

import pytz
import schedule

import config
from main import run_tracker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("scheduler")

EASTERN = pytz.timezone(config.TIMEZONE)


def scheduled_job():
    """Run the tracker as a scheduled job."""
    now = datetime.now(EASTERN)
    logger.info("Scheduled run triggered at %s", now.strftime("%Y-%m-%d %H:%M:%S %Z"))

    try:
        run_tracker()
    except Exception as exc:
        logger.error("Tracker run failed with error: %s", exc, exc_info=True)


def start_scheduler():
    """Start the weekly scheduler. Runs indefinitely."""
    logger.info(
        "Starting NC Supreme Court Petition Tracker scheduler."
    )
    logger.info(
        "Configured to run every %s at %s %s.",
        config.RUN_DAY.capitalize(),
        config.RUN_TIME,
        config.TIMEZONE,
    )

    # Schedule the job
    getattr(schedule.every(), config.RUN_DAY).at(config.RUN_TIME).do(
        scheduled_job
    )

    logger.info("Scheduler is running. Press Ctrl+C to stop.")

    try:
        while True:
            # Check if we need to account for timezone
            # schedule library uses local time, so ensure system TZ is set
            # or adjust accordingly
            schedule.run_pending()
            time.sleep(60)  # Check every minute
    except KeyboardInterrupt:
        logger.info("Scheduler stopped by user.")


def main():
    parser = argparse.ArgumentParser(
        description="NC Supreme Court Petition Tracker Scheduler",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run the tracker once immediately, then exit.",
    )

    args = parser.parse_args()

    if args.once:
        logger.info("Running tracker once (--once flag).")
        run_tracker()
    else:
        start_scheduler()


if __name__ == "__main__":
    main()
