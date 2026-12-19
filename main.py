import os
import secrets
import base64
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from email.message import EmailMessage
from email.utils import parseaddr
from fastapi import FastAPI, Request, HTTPException, Depends, Query
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import text
from dotenv import load_dotenv
import db.email_repository as repo
from db.database import db_session

from datetime import date, datetime
from zoneinfo import ZoneInfo
import logging

from fastapi import HTTPException, Depends

from app.email_scheduler import analyse_selected_date


load_dotenv()
ACCOUNT_ID = int(os.getenv('EMAIL_ACCOUNT_ID', '1'))
BASE = Path(__file__).resolve().parent
security = HTTPBasic()

def authenticate(credentials: HTTPBasicCredentials = Depends(security)):
    user, password = os.getenv('DASHBOARD_USER'), os.getenv('DASHBOARD_PASSWORD')
    if not user or not password:
        raise HTTPException(503, 'Configure dashboard credentials in .env')
    if not (secrets.compare_digest(credentials.username.encode(), user.encode()) and secrets.compare_digest(credentials.password.encode(), password.encode())):
        raise HTTPException(401, 'Invalid credentials', headers={'WWW-Authenticate': 'Basic'})

app = FastAPI(title='Mail Intelligence', dependencies=[Depends(authenticate)])
app.mount('/static', StaticFiles(directory=BASE / 'static'), name='static')
templates = Jinja2Templates(directory=BASE / 'templates')

def rows(sql, **params):
    with db_session() as db:
        return [dict(r) for r in db.execute(text(sql), {'account_id': ACCOUNT_ID, **params}).mappings()]

LATEST = ''' FROM emails e LEFT JOIN LATERAL (
    SELECT a.* FROM email_analysis a JOIN email_reports r ON r.id=a.report_id
    WHERE a.email_id=e.id AND r.account_id=e.account_id
    ORDER BY a.analysed_at DESC, a.id DESC LIMIT 1
) a ON TRUE WHERE e.account_id=:account_id '''
FIELDS = '''SELECT e.*, a.summary, a.priority, a.category, a.urgency_reason,
 a.requires_response, a.required_action, a.deadline, a.sentiment, a.language, a.is_resolved'''

def email_detail(email_id):
    result = rows(FIELDS + LATEST + ' AND e.id=:email_id', email_id=email_id)
    if not result:
        raise HTTPException(404, 'Email not found')
    return result[0]

@app.get('/')
def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name='dashboard.html')

@app.get("/api/dashboard")
def dashboard_data(report_date: date | None = None):

    day = report_date or datetime.now(
        ZoneInfo("Africa/Lagos")
    ).date()

    emails = rows(
        FIELDS + LATEST + """
        AND (
            e.received_at AT TIME ZONE 'Africa/Lagos'
        )::date = :day

        ORDER BY e.received_at DESC
        """,
        day=day
    )

    urgent = [
        e for e in emails
        if e["priority"] == "urgent"
    ]

    important = [
        e for e in emails
        if e["priority"] == "important"
    ]

    routine = [
        e for e in emails
        if e["priority"] == "routine"
    ]

    return {
        "date": day,
        "total_emails": len(emails),
        "urgent_emails": len(urgent),
        "important_emails": len(important),
        "routine_emails": len(routine),

        "response_required": sum(
            bool(e["requires_response"])
            for e in emails
        ),

        "reports": list_reports(day, 100),

        "urgent_preview": [
            e for e in urgent
            if not e["is_resolved"]
        ][:10]
    }

@app.get('/api/emails')
def list_emails(
    priority: str = "all",
    search: str = "",
    report_date: date | None = None,
    response_required: bool = False,
    unresolved_only: bool = False,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0)
):

    if priority not in (
        "all", "urgent", "important", "routine"
    ):

        raise HTTPException(
            status_code=400,
            detail="Invalid priority"
        )

    return rows(

        FIELDS + LATEST + """

        AND (
            :priority = 'all'
            OR a.priority = :priority
        )

        AND (
            CAST(:day AS date) IS NULL
            OR (
                e.received_at AT TIME ZONE 'Africa/Lagos'
            )::date = CAST(:day AS date)
        )

        AND (
            :response_required = FALSE
            OR a.requires_response = TRUE
        )

        AND (
            :unresolved_only = FALSE
            OR a.is_resolved = FALSE
        )

        AND (
            COALESCE(e.subject, '') ILIKE :search
            OR COALESCE(e.sender_email, '') ILIKE :search
            OR COALESCE(e.sender_name, '') ILIKE :search
        )

        ORDER BY e.received_at DESC, e.id DESC

        LIMIT :limit OFFSET :offset

        """,

        priority=priority,
        day=report_date,
        response_required=response_required,
        unresolved_only=unresolved_only,
        search=f"%{search}%",
        limit=limit,
        offset=offset
    )

@app.get('/api/emails/urgent')
def urgent(): return repo.get_urgent_emails(ACCOUNT_ID)

@app.get('/api/emails/important')
def important(): return repo.get_important_emails(ACCOUNT_ID)

@app.get('/api/emails/routine')
def routine(): return repo.get_routine_emails(ACCOUNT_ID)

@app.get('/api/emails/response-required')
def response_required(): return repo.get_response_required(ACCOUNT_ID)

@app.get('/api/emails/{email_id}')
def get_email(email_id: int): return email_detail(email_id)

@app.get("/api/reports")
def list_reports(
    report_date: date | None = None,
    limit: int = Query(30, ge=1, le=100)
):

    if report_date is None:

        return repo.get_reports(
            ACCOUNT_ID,
            limit
        )

    return rows(
        """
        SELECT *
        FROM email_reports
        WHERE account_id = :account_id

        AND (
            CASE
                WHEN report_type = 'manual'
                THEN period_start
                ELSE period_end
            END AT TIME ZONE 'Africa/Lagos'
        )::date = :day

        ORDER BY period_end DESC

        LIMIT :limit
        """,
        day=report_date,
        limit=limit
    )

@app.get('/api/reports/{report_id}')
def get_report(report_id: int):
    result = rows('SELECT * FROM email_reports WHERE account_id=:account_id AND id=:report_id', report_id=report_id)


@app.post("/api/emails/analyse")
def analyse_emails(selected_date: date):

    today = datetime.now(
        ZoneInfo("Africa/Lagos")
    ).date()

    if selected_date > today:

        raise HTTPException(
            status_code=400,
            detail="Cannot analyse a future date."
        )

    try:

        result = analyse_selected_date(
            account_id=ACCOUNT_ID,
            selected_date=selected_date
        )

        return {
            "status": "completed",
            "message": "Email analysis completed successfully.",
            "date": selected_date,
            "report": result
        }

    except Exception:

        logging.exception("Email analysis failed")

        raise HTTPException(
            status_code=500,
            detail="Email analysis failed. Check server logs."
        )
