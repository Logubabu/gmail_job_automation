import email
import imaplib
import os
import re
from datetime import date, timedelta
from email.header import decode_header, make_header
from email.policy import default
from email.utils import parsedate_to_datetime
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")
ALL_MAIL = '"[Gmail]/All Mail"'
TRASH = '"[Gmail]/Trash"'

JOB_TERMS = re.compile(
    r"job alert|jobs for you|job recommendation|new jobs|indeed|naukri|"
    r"linkedin|foundit|monsterindia|instahyre|cutshort|hirist|iimjobs|shine|"
    r"timesjobs|glassdoor|wellfound|greenhouse|lever\.co|workday|careers|"
    r"python developer|backend developer|software engineer|"
    r"ai engineer|fastapi|genai",
    re.IGNORECASE
)

def _connect():
    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        raise RuntimeError(
            "Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in your .env file. "
            "Use a Google App Password, not your normal Gmail password."
        )
    client = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    client.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
    return client

def _decode_header(value):
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value

def _body_text(message):
    parts = []
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_maintype() == "multipart":
                continue
            if part.get_content_disposition() == "attachment":
                continue
            if part.get_content_type() in ("text/plain", "text/html"):
                try:
                    parts.append(part.get_content())
                except Exception:
                    payload = part.get_payload(decode=True) or b""
                    parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    else:
        try:
            parts.append(message.get_content())
        except Exception:
            payload = message.get_payload(decode=True) or b""
            parts.append(payload.decode(message.get_content_charset() or "utf-8", errors="replace"))

    text = "\n".join(str(p) for p in parts)
    return BeautifulSoup(text, "html.parser").get_text(" ", strip=True)

def _gmail_message_id(fetch_data):
    # Gmail exposes a stable message identifier through the X-GM-MSGID extension.
    for item in fetch_data:
        if isinstance(item, tuple):
            match = re.search(rb"X-GM-MSGID\s+(\d+)", item[0], re.IGNORECASE)
            if match:
                return match.group(1).decode("ascii")
    return None

def fetch_job_emails(skip_message_ids=None):
    skip_message_ids = {str(x) for x in (skip_message_ids or set())}
    client = _connect()
    results = []
    try:
        typ, _ = client.select(ALL_MAIL, readonly=True)
        if typ != "OK":
            raise RuntimeError("Could not open Gmail All Mail. Check that IMAP access is enabled.")

        since = (date.today() - timedelta(days=int(os.getenv("GMAIL_LOOKBACK_DAYS", "30"))))
        typ, data = client.uid("search", None, "SINCE", since.strftime("%d-%b-%Y"))
        if typ != "OK":
            raise RuntimeError("Gmail search failed.")

        # Limit each sync to the latest 500 messages for predictable runtime.
        uids = data[0].split()[-500:]
        for uid in uids:
            # Read only Gmail's stable ID first. Previously seen/applied alerts are
            # skipped before downloading their message body.
            typ, meta = client.uid("fetch", uid, "(X-GM-MSGID)")
            if typ != "OK" or not meta:
                continue
            message_id = _gmail_message_id(meta)
            if message_id and message_id in skip_message_ids:
                continue
            typ, fetched = client.uid("fetch", uid, "(X-GM-MSGID RFC822)")
            if typ != "OK" or not fetched:
                continue
            raw = next((part[1] for part in fetched if isinstance(part, tuple)), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw, policy=default)
            subject = _decode_header(msg.get("Subject", ""))
            sender = _decode_header(msg.get("From", ""))
            body = _body_text(msg)
            searchable = f"{subject} {sender} {body[:5000]}"
            if not JOB_TERMS.search(searchable):
                continue
            message_id = _gmail_message_id(fetched) or message_id
            if not message_id:
                # No stable Gmail message ID means we cannot safely trash it later.
                continue
            results.append({
                "id": message_id,
                "imap_uid": uid.decode("ascii"),
                "mailbox": ALL_MAIL,
                "subject": subject,
                "date": msg.get("Date", ""),
                "from": sender,
                "body": body
            })
    finally:
        try:
            client.logout()
        except Exception:
            pass
    return results

def move_message_to_trash(gmail_message_id):
    """Move exactly one Gmail message to Trash using its stable X-GM-MSGID."""
    if not str(gmail_message_id).isdigit():
        raise ValueError("Invalid Gmail message identifier.")
    client = _connect()
    try:
        typ, _ = client.select(ALL_MAIL, readonly=False)
        if typ != "OK":
            raise RuntimeError("Could not open Gmail All Mail.")

        typ, data = client.uid("search", None, "X-GM-MSGID", str(gmail_message_id))
        if typ != "OK" or not data or not data[0].split():
            # It may already be in Trash; treat as success only if found there.
            client.select(TRASH, readonly=True)
            typ2, data2 = client.uid("search", None, "X-GM-MSGID", str(gmail_message_id))
            if typ2 == "OK" and data2 and data2[0].split():
                return {"moved": True, "already_in_trash": True}
            raise RuntimeError("Could not find the original Gmail message. It may have been moved or deleted.")

        uid = data[0].split()[0]
        # Gmail's IMAP server supports MOVE. Do not expunge All Mail broadly.
        typ, response = client.uid("MOVE", uid, TRASH)
        if typ != "OK":
            raise RuntimeError(f"Gmail could not move the email to Trash: {response}")
        return {"moved": True, "already_in_trash": False}
    finally:
        try:
            client.logout()
        except Exception:
            pass
