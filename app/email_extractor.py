"""Retrieve incoming Gmail messages and upsert them into PostgreSQL."""
import base64
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from api.agent_toolkit import api_resource
from db.email_repository import get_account, save_email

LAGOS = ZoneInfo('Africa/Lagos')


def walk_parts(part):
    yield part
    for child in part.get('parts', []):
        yield from walk_parts(child)


def decode_body(data):
    return base64.urlsafe_b64decode(data + '=' * (-len(data) % 4)).decode('utf-8', errors='replace')


def extract_body(payload, message_id):
    plain, html = [], []
    def visit(part):
        headers = {h['name'].lower(): h['value'] for h in part.get('headers', [])}
        if part.get('filename') or headers.get('content-disposition', '').lower().startswith('attachment'):
            return
        mime = part.get('mimeType', '')
        if mime in ('text/plain', 'text/html'):
            body = part.get('body', {})
            data = body.get('data')
            if not data and body.get('attachmentId'):
                data = api_resource.users().messages().attachments().get(
                    userId='me', messageId=message_id, id=body['attachmentId']
                ).execute(num_retries=3).get('data')
            if data:
                value = decode_body(data)
                if mime == 'text/plain':
                    plain.append(value)
                else:
                    soup = BeautifulSoup(value, 'html.parser')
                    for tag in soup(['script', 'style', 'head']):
                        tag.decompose()
                    html.append(soup.get_text(separator='\n', strip=True))
        for child in part.get('parts', []):
            visit(child)
    visit(payload)
    return '\n\n'.join(plain if any(x.strip() for x in plain) else html).strip().replace('\x00', '')


def extract_email(message):
    payload = message.get('payload', {})
    headers = {h['name'].lower(): h['value'] for h in payload.get('headers', [])}
    sender_name, sender_email = parseaddr(headers.get('from', ''))
    _, recipient_email = parseaddr(headers.get('to', ''))
    parts = list(walk_parts(payload))
    return {
        'gmail_message_id': message['id'],
        'gmail_thread_id': message.get('threadId'),
        'sender_name': sender_name,
        'sender_email': sender_email,
        'recipient_email': recipient_email,
        'subject': headers.get('subject', ''),
        'snippet': message.get('snippet', ''),
        'body': extract_body(payload, message['id']) or message.get('snippet', ''),
        'received_at': datetime.fromtimestamp(int(message['internalDate']) / 1000, tz=timezone.utc),
        'is_read': 'UNREAD' not in message.get('labelIds', []),
        'has_attachment': any(p.get('filename') or any(h['name'].lower() == 'content-disposition' and h['value'].lower().startswith('attachment') for h in p.get('headers', [])) for p in parts),
    }


def retrieve_emails(start_time, end_time, unread_only=False):
    """Yield incoming emails in the half-open interval [start_time, end_time)."""
    if any(t.tzinfo is None or t.utcoffset() is None for t in (start_time, end_time)):
        raise ValueError('Use timezone-aware start and end times')
    if end_time <= start_time:
        raise ValueError('end_time must be later than start_time')
    # Widen second-resolution Gmail search, then enforce exact boundaries locally.
    query = f'after:{int(start_time.timestamp()) - 1} before:{int(end_time.timestamp()) + 1} -in:sent -in:drafts'
    if unread_only:
        query += ' is:unread'
    page_token = None
    seen = set()
    while True:
        page = api_resource.users().messages().list(
            userId='me', q=query, maxResults=100, pageToken=page_token,
            includeSpamTrash=False
        ).execute(num_retries=3)
        for item in page.get('messages', []):
            if item['id'] in seen:
                continue
            seen.add(item['id'])
            message = api_resource.users().messages().get(
                userId='me', id=item['id'], format='full'
            ).execute(num_retries=3)
            received = datetime.fromtimestamp(int(message['internalDate']) / 1000, tz=timezone.utc)
            labels = set(message.get('labelIds', []))
            if not start_time <= received < end_time or labels & {'SENT', 'DRAFT', 'SPAM', 'TRASH'}:
                continue
            if unread_only and 'UNREAD' not in labels:
                continue
            yield extract_email(message)
        page_token = page.get('nextPageToken')
        if not page_token:
            break


def extract_and_store_emails(account_id, start_time, end_time, unread_only=False):
    """Verify the authenticated mailbox and return stored database rows."""
    profile = api_resource.users().getProfile(userId='me').execute(num_retries=3)
    account = get_account(profile['emailAddress'])
    if not account or account['id'] != account_id or not account.get('is_active'):
        raise ValueError('Authenticated Gmail account must match an active database account')
    return [save_email(account_id, email) for email in retrieve_emails(start_time, end_time, unread_only)]


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account-id', type=int, required=True)
    parser.add_argument('--hours', type=float, default=3)
    parser.add_argument('--unread-only', action='store_true')
    args = parser.parse_args()
    end = datetime.now(LAGOS)
    rows = extract_and_store_emails(args.account_id, end - timedelta(hours=args.hours), end, args.unread_only)
    print(f'Stored or updated {len(rows)} emails.')
