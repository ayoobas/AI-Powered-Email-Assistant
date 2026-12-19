"""PostgreSQL repository for the email automation application."""
from sqlalchemy import text
from db.database import db_session


def _one(sql, **params):
    with db_session() as db:
        row = db.execute(text(sql), params).mappings().first()
        return dict(row) if row is not None else None


def _all(sql, **params):
    with db_session() as db:
        return [dict(row) for row in db.execute(text(sql), params).mappings()]


def get_account(email_address):
    return _one('SELECT * FROM email_accounts WHERE email_address=:email AND is_active IS TRUE', email=email_address)


def save_email(account_id, email):
    """Return the stored email, preserving its processing status on updates."""
    fields = ('gmail_message_id', 'gmail_thread_id', 'sender_name', 'sender_email',
              'recipient_email', 'subject', 'snippet', 'body', 'received_at',
              'is_read', 'has_attachment')
    params = {key: email.get(key) for key in fields}
    for key in ('is_read', 'has_attachment'):
        params[key] = email.get(key, False)
    if not params['gmail_message_id'] or not params['received_at']:
        raise ValueError('gmail_message_id and received_at are required')
    columns = ', '.join(fields)
    values = ', '.join(':'+key for key in fields)
    updates = ', '.join(f'{key}=COALESCE(EXCLUDED.{key}, emails.{key})' for key in fields if key != 'gmail_message_id')
    return _one(f'''INSERT INTO emails (account_id, {columns})
        VALUES (:account_id, {values})
        ON CONFLICT (account_id, gmail_message_id) DO UPDATE SET {updates}
        RETURNING *''', account_id=account_id, **params)


def get_emails(account_id, limit=100, offset=0):
    return _all('''SELECT * FROM emails WHERE account_id=:account_id
        ORDER BY received_at DESC, id DESC LIMIT :limit OFFSET :offset''',
        account_id=account_id, limit=limit, offset=offset)


def get_unprocessed_emails(account_id, limit=100):
    return _all('''SELECT * FROM emails WHERE account_id=:account_id
        AND is_processed IS NOT TRUE ORDER BY received_at, id LIMIT :limit''',
        account_id=account_id, limit=limit)


def save_email_analysis(account_id, email_id, report_id, analysis):
    fields = ('summary', 'priority', 'category', 'urgency_reason', 'requires_response',
              'required_action', 'deadline', 'sentiment', 'language')
    params = {key: analysis.get(key) for key in fields}
    params['requires_response'] = analysis.get('requires_response', False)
    if not params['summary'] or params['priority'] not in ('urgent','important','routine'):
        raise ValueError('A summary and valid priority are required')
    columns = ', '.join(fields)
    values = ', '.join(':'+key for key in fields)
    updates = ', '.join(f'{key}=EXCLUDED.{key}' for key in fields)
    with db_session() as db:
        row = db.execute(text(f'''INSERT INTO email_analysis (email_id, report_id, {columns})
            SELECT e.id, r.id, {values} FROM emails e CROSS JOIN email_reports r
            WHERE e.id=:email_id AND r.id=:report_id
            AND e.account_id=:account_id AND r.account_id=:account_id
            ON CONFLICT (email_id, report_id) DO UPDATE SET {updates}, analysed_at=NOW()
            RETURNING *'''), dict(params, account_id=account_id, email_id=email_id, report_id=report_id)).mappings().first()
        if row is None:
            raise ValueError('Email or report does not belong to this account')
        db.execute(text('UPDATE emails SET is_processed=TRUE WHERE id=:id AND account_id=:account_id'), {'id':email_id,'account_id':account_id})
        return dict(row)


# Select the latest analysis per email before applying dashboard filters.
_LATEST = '''WITH latest AS (
    SELECT DISTINCT ON (a.email_id) a.* FROM email_analysis a
    JOIN emails e ON e.id=a.email_id WHERE e.account_id=:account_id
    ORDER BY a.email_id, a.analysed_at DESC, a.id DESC
) SELECT e.id AS email_id, e.sender_name, e.sender_email, e.subject,
    e.received_at, a.summary, a.priority, a.urgency_reason, a.required_action,
    a.requires_response, a.deadline, a.is_resolved, a.id AS analysis_id
    FROM latest a JOIN emails e ON e.id=a.email_id WHERE e.account_id=:account_id'''


def _priority(account_id, priority):
    return _all(_LATEST + ' AND a.priority=:priority AND a.is_resolved IS NOT TRUE ORDER BY e.received_at DESC', account_id=account_id, priority=priority)


def get_urgent_emails(account_id):
    return _priority(account_id, 'urgent')


def get_important_emails(account_id):
    return _priority(account_id, 'important')


def get_routine_emails(account_id):
    return _priority(account_id, 'routine')


def get_response_required(account_id):
    return _all(_LATEST + ' AND a.requires_response IS TRUE AND a.is_resolved IS NOT TRUE ORDER BY e.received_at DESC', account_id=account_id)


def resolve_email(account_id, email_id):
    return _all('''UPDATE email_analysis a SET is_resolved=TRUE, resolved_at=NOW()
        FROM emails e WHERE a.email_id=e.id AND e.id=:email_id
        AND e.account_id=:account_id RETURNING a.id''', account_id=account_id, email_id=email_id)


def create_report(account_id, report_type, period_start, period_end):
    """Register a period; return existing report unchanged on retry."""
    return _one('''INSERT INTO email_reports (account_id, report_type, period_start, period_end, status, started_at)
        VALUES (:account_id,:report_type,:period_start,:period_end,'running',NOW())
        ON CONFLICT (account_id, period_start, period_end) DO UPDATE SET account_id=EXCLUDED.account_id
        RETURNING *''', account_id=account_id, report_type=report_type, period_start=period_start, period_end=period_end)


def complete_report(account_id, report_id, summary):
    """Derive counts from saved analyses, not from LLM-generated totals."""
    return _one('''UPDATE email_reports r SET summary=:summary, status='completed',
        completed_at=NOW(), error_message=NULL, total_emails=s.total,
        urgent_emails=s.urgent, important_emails=s.important, routine_emails=s.routine,
        response_required=s.responses FROM (
            SELECT COUNT(*) AS total,
            COUNT(*) FILTER (WHERE priority='urgent') AS urgent,
            COUNT(*) FILTER (WHERE priority='important') AS important,
            COUNT(*) FILTER (WHERE priority='routine') AS routine,
            COUNT(*) FILTER (WHERE requires_response IS TRUE) AS responses
            FROM email_analysis WHERE report_id=:report_id
        ) s WHERE r.id=:report_id AND r.account_id=:account_id RETURNING r.*''',
        account_id=account_id, report_id=report_id, summary=summary)


def fail_report(account_id, report_id, error_message):
    return _one('''UPDATE email_reports SET status='failed', error_message=:error,
        completed_at=NOW() WHERE id=:report_id AND account_id=:account_id
        AND status <> 'completed' RETURNING *''', account_id=account_id, report_id=report_id, error=error_message)


def get_reports(account_id, limit=30):
    return _all('''SELECT * FROM email_reports WHERE account_id=:account_id
        ORDER BY period_end DESC LIMIT :limit''', account_id=account_id, limit=limit)


def save_draft(account_id, gmail_draft_id, recipient_email, subject, body, email_id=None):
    """Record a draft already created in Gmail; never send an email."""
    if not gmail_draft_id:
        raise ValueError('Gmail draft ID is required')
    row = _one('''INSERT INTO email_drafts (account_id,email_id,gmail_draft_id,recipient_email,subject,body)
        SELECT :account_id,:email_id,:gmail_draft_id,:recipient_email,:subject,:body
        WHERE CAST(:email_id AS BIGINT) IS NULL OR EXISTS (
            SELECT 1 FROM emails WHERE id=:email_id AND account_id=:account_id)
        ON CONFLICT (account_id,gmail_draft_id) DO UPDATE SET
            recipient_email=EXCLUDED.recipient_email, subject=EXCLUDED.subject, body=EXCLUDED.body
        RETURNING *''', account_id=account_id, email_id=email_id, gmail_draft_id=gmail_draft_id,
        recipient_email=recipient_email, subject=subject, body=body)
    if row is None:
        raise ValueError('Email does not belong to this account')
    return row


def get_pending_drafts(account_id):
    return _all('''SELECT * FROM email_drafts WHERE account_id=:account_id
        AND status='pending' ORDER BY created_at DESC''', account_id=account_id)
