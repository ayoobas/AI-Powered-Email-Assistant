
import argparse
import logging
import os

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv
from sqlalchemy import text

from db.database import db_session
from db.email_repository import create_report, fail_report
from app.email_extractor import extract_and_store_emails
from app.email_analysis import analyse_report
from datetime import date, time


load_dotenv()

TIMEZONE = ZoneInfo("Africa/Lagos")

ACCOUNT_ID = int(os.getenv("EMAIL_ACCOUNT_ID", "1"))

REPORT_TYPES = {
    10: "morning",
    12: "midday",
    15: "afternoon"
}

logger = logging.getLogger(__name__)


# ==========================================
# EXTRACT, ANALYSE AND STORE EMAILS
# ==========================================

def process_emails(
    account_id,
    report_type,
    start_time,
    end_time
):

    print("\n==========================================")
    print("EMAIL MONITORING AUTOMATION")
    print("==========================================")

    print(f"Account ID: {account_id}")
    print(f"Report type: {report_type}")
    print(f"Start time: {start_time}")
    print(f"End time: {end_time}")

    # Prevent simultaneous reports for the same account
    with db_session() as lock_db:

        acquired = lock_db.execute(
            text("SELECT pg_try_advisory_xact_lock(:key)"),
            {"key": -account_id}
        ).scalar_one()

        if not acquired:

            raise RuntimeError(
                "Another email report is already running."
            )

        # Create report in PostgreSQL
        report = create_report(
            account_id=account_id,
            report_type=report_type,
            period_start=start_time,
            period_end=end_time
        )

        report_id = report["id"]

        print(f"Report ID: {report_id}")

        if report["status"] == "completed":

            print("This reporting period is already completed.")

            return report

        try:

            # Update report status
            with db_session() as db:

                db.execute(
                    text("""
                        UPDATE email_reports
                        SET status = 'running',
                            started_at = NOW(),
                            completed_at = NULL,
                            error_message = NULL
                        WHERE id = :report_id
                        AND account_id = :account_id
                    """),
                    {
                        "report_id": report_id,
                        "account_id": account_id
                    }
                )

            # STEP 1: EXTRACT EMAILS

            print("\nExtracting emails from Gmail...", flush=True)

            emails = extract_and_store_emails(
                account_id=account_id,
                start_time=start_time,
                end_time=end_time
            )

            print(f"Retrieved {len(emails)} emails.")

            print("Emails saved to PostgreSQL.")


            # STEP 2: AI ANALYSIS

            print("\nStarting AI email analysis...", flush=True)

            result = analyse_report(
                account_id=account_id,
                report_id=report_id,
                emails=emails,
                timezone=TIMEZONE.key
            )


            # STEP 3: DISPLAY RESULTS

            print("\n==========================================")
            print("EMAIL ANALYSIS COMPLETED")
            print("==========================================")

            print(f"Total emails: {result.get('total_emails', 0)}")

            print(f"Urgent emails: {result.get('urgent_emails', 0)}")

            print(f"Important emails: {result.get('important_emails', 0)}")

            print(f"Routine emails: {result.get('routine_emails', 0)}")

            print(f"Response required: {result.get('response_required', 0)}")

            print("\nREPORT SUMMARY:")

            print(result.get("summary", ""))

            print("\nReport saved successfully to PostgreSQL.")

            return result

        except Exception as error:

            fail_report(
                account_id=account_id,
                report_id=report_id,
                error_message=type(error).__name__
            )

            print(f"\nProcessing failed: {type(error).__name__}")

            raise


# ==========================================
# AUTOMATED REPORTING PERIOD
# ==========================================

def reporting_period(hour):

    now = datetime.now(TIMEZONE)

    end_time = now.replace(
        hour=hour,
        minute=0,
        second=0,
        microsecond=0
    )

    # Use the most recent completed reporting period
    if end_time > now:

        end_time -= timedelta(days=1)

    if hour == 10:

        # Previous day 3 PM to today 10 AM
        start_time = end_time - timedelta(hours=19)

    elif hour == 12:

        # 10 AM to 12 PM
        start_time = end_time - timedelta(hours=2)

    elif hour == 15:

        # 12 PM to 3 PM
        start_time = end_time - timedelta(hours=3)

    else:

        raise ValueError("Invalid reporting hour.")

    return start_time, end_time


# ==========================================
# SCHEDULED EMAIL MONITORING
# ==========================================

def monitor_emails(account_id, hour):

    start_time, end_time = reporting_period(hour)

    return process_emails(
        account_id=account_id,
        report_type=REPORT_TYPES[hour],
        start_time=start_time,
        end_time=end_time
    )


# ==========================================
# RUN IMMEDIATELY WITHOUT WAITING
# ==========================================

def run_immediately(account_id=ACCOUNT_ID, hours=24):

    print("\nManual email processing selected.", flush=True)

    end_time = datetime.now(TIMEZONE)

    start_time = end_time - timedelta(hours=hours)

    return process_emails(
        account_id=account_id,
        report_type="morning",
        start_time=start_time,
        end_time=end_time
    )


# ==========================================
# START AUTOMATIC SCHEDULER
# ==========================================

def start_scheduler(account_id):

    scheduler = BlockingScheduler(
        timezone=TIMEZONE
    )

    for hour in REPORT_TYPES:

        scheduler.add_job(
            monitor_emails,
            trigger="cron",
            hour=hour,
            minute=0,
            args=[account_id, hour],
            id=f"email_report_{hour}",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600
        )

    print("\nEmail monitoring automation started.")

    print("Scheduled times: 10 AM, 12 PM and 3 PM.")

    print("Timezone: Africa/Lagos")

    print("Waiting for the next scheduled execution...")

    try:

        scheduler.start()

    except (KeyboardInterrupt, SystemExit):

        if scheduler.running:

            scheduler.shutdown(wait=True)

        print("Email scheduler stopped.")
def analyse_selected_date(account_id, selected_date):

    if isinstance(selected_date, str):
        selected_date = date.fromisoformat(selected_date)

    today = datetime.now(TIMEZONE).date()

    if selected_date > today:
        raise ValueError("Cannot analyse a future date.")

    start_time = datetime.combine(
        selected_date,
        time.min,
        tzinfo=TIMEZONE
    )

    end_time = start_time + timedelta(days=1)

    # For today, retrieve emails only up to the current time
    if selected_date == today:
        end_time = datetime.now(TIMEZONE)

    print(f"Analysing emails for {selected_date}")

    return process_emails(
        account_id=account_id,
        report_type="manual",
        start_time=start_time,
        end_time=end_time
    )

# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    parser = argparse.ArgumentParser(
        description="AI Email Monitoring Automation"
    )

    parser.add_argument(
        "--account-id",
        type=int,
        default=ACCOUNT_ID
    )

    parser.add_argument(
        "--hours",
        type=int,
        default=24
    )

    mode = parser.add_mutually_exclusive_group()

    mode.add_argument(
        "--now",
        action="store_true",
        help="Extract and analyse emails immediately"
    )

    mode.add_argument(
        "--run-now",
        type=int,
        choices=[10, 12, 15],
        help="Run a specific reporting period immediately"
    )

    args = parser.parse_args()

    if args.account_id <= 0 or args.hours <= 0:

        parser.error("Account ID and hours must be positive.")

    # OPTION 1: Run immediately
    if args.now:

        run_immediately(
            account_id=args.account_id,
            hours=args.hours
        )

    # OPTION 2: Run a specific reporting period
    elif args.run_now is not None:

        monitor_emails(
            account_id=args.account_id,
            hour=args.run_now
        )

    # OPTION 3: Start automatic scheduler
    else:

        start_scheduler(
            account_id=args.account_id
        )
