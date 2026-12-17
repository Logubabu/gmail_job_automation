import sqlite3
import hashlib
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, unquote
from pathlib import Path
from app.config import DATABASE_PATH

def connect():
    Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL DEFAULT 'Gmail',
            email_message_id TEXT,
            title TEXT NOT NULL,
            company TEXT,
            location TEXT,
            salary TEXT,
            description TEXT,
            apply_url TEXT,
            is_indeed INTEGER DEFAULT 0,
            easy_apply INTEGER DEFAULT 0,
            application_type TEXT DEFAULT 'External / Other',
            email_subject TEXT,
            received_at TEXT,
            match_score INTEGER DEFAULT 0,
            matched_skills TEXT DEFAULT '',
            status TEXT DEFAULT 'New',
            applied_at TEXT,
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(email_message_id, apply_url)
        )""")
        # Backward-compatible migration for databases created by earlier versions.
        columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)").fetchall()}
        for name, declaration in (
            ("source", "TEXT NOT NULL DEFAULT 'Gmail'"),
            ("is_indeed", "INTEGER DEFAULT 0"),
            ("easy_apply", "INTEGER DEFAULT 0"),
            ("application_type", "TEXT DEFAULT 'External / Other'"),
            ("applied_at", "TEXT"),
        ):
            if name not in columns:
                db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {declaration}")
        # Preserve a seven-day retention window for jobs already marked Applied
        # by older versions that did not have an applied_at column.
        db.execute("UPDATE jobs SET applied_at=created_at WHERE status='Applied' AND applied_at IS NULL")
        db.execute("""
        CREATE TABLE IF NOT EXISTS applied_job_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email_message_id TEXT UNIQUE,
            apply_url TEXT,
            job_fingerprint TEXT NOT NULL UNIQUE,
            title TEXT,
            company TEXT,
            location TEXT,
            applied_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        history_columns = {row[1] for row in db.execute("PRAGMA table_info(applied_job_history)").fetchall()}
        if "location" not in history_columns:
            db.execute("ALTER TABLE applied_job_history ADD COLUMN location TEXT")
        # Backfill existing Applied rows into the compact dedupe ledger before
        # their full job records expire under the seven-day retention policy.
        for row in db.execute("SELECT email_message_id,apply_url,title,company,location FROM jobs WHERE status='Applied'").fetchall():
            job = dict(row)
            db.execute(
                "INSERT OR IGNORE INTO applied_job_history(email_message_id,apply_url,job_fingerprint,title,company,location) VALUES(?,?,?,?,?,?)",
                (job.get("email_message_id"), _canonical_url(job.get("apply_url")), _job_fingerprint(job), job.get("title"), job.get("company"), job.get("location"))
            )
        db.execute("""
        CREATE TABLE IF NOT EXISTS application_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(job_id) REFERENCES jobs(id)
        )""")
    deduplicate_existing_jobs()

def cleanup_expired_applied_jobs():
    """Delete Applied jobs and their audit rows seven days after confirmation."""
    with connect() as db:
        expired = [row[0] for row in db.execute(
            "SELECT id FROM jobs WHERE status='Applied' AND applied_at IS NOT NULL "
            "AND applied_at <= datetime('now', '-7 days')"
        ).fetchall()]
        if expired:
            placeholders = ",".join("?" for _ in expired)
            db.execute(f"DELETE FROM application_log WHERE job_id IN ({placeholders})", expired)
            db.execute(f"DELETE FROM jobs WHERE id IN ({placeholders})", expired)
        return len(expired)


def _canonical_url(value):
    """Normalize portal tracking links to a stable job/application identity."""
    if not value:
        return ""
    try:
        raw = unquote(value.strip())
        parts = urlsplit(raw)
        host = (parts.netloc or "").lower().removeprefix("www.")
        path = re.sub(r"/+", "/", parts.path or "/").rstrip("/") or "/"
        params = parse_qsl(parts.query, keep_blank_values=False)
        query_map = {k.lower(): v for k, v in params}

        # Unwrap common email redirect parameters when they contain a real URL.
        for wrapper_key in ("url", "url2", "dest", "destination", "redirect"):
            wrapped = query_map.get(wrapper_key, "")
            if wrapped.startswith(("https://", "http://")):
                return _canonical_url(wrapped)

        # Indeed alert links commonly wrap the real job in /rc/clk and carry
        # a stable jk value alongside many per-email tracking parameters.
        indeed_job_key = query_map.get("jk") or query_map.get("vjk")
        if "indeed." in host and indeed_job_key:
            return "https://indeed.com/viewjob?jk=" + indeed_job_key

        # Keep known job identifiers; discard click IDs, campaign data and
        # other parameters that change every time the same alert is sent.
        stable_keys = {
            "jk", "vjk", "currentjobid", "jobid", "job_id", "joblistingid",
            "gh_jid", "lever-source", "jid", "reqid", "requisitionid"
        }
        ignored = {
            "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
            "trk", "ref", "from", "fromage", "advn", "bb", "fccid", "vjs",
            "campaignid", "trackingid", "src", "source", "mcid", "cid"
        }
        kept = [(k, v) for k, v in params if k.lower() in stable_keys or k.lower() not in ignored]
        query = urlencode(sorted(kept))
        return urlunsplit(("https" if parts.scheme.lower() in ("", "http", "https") else parts.scheme.lower(), host, path, query, ""))
    except Exception:
        return value.strip().lower()


def _job_fingerprint(job):
    url = _canonical_url(job.get("apply_url"))
    if url:
        raw = "url:" + url
    else:
        title = re.sub(r"\s+", " ", (job.get("title") or "").strip().lower())
        company = re.sub(r"\s+", " ", (job.get("company") or "").strip().lower())
        if title and company and title not in {"job opportunity", "jobs for you", "job alert"}:
            location = re.sub(r"\s+", " ", (job.get("location") or "").strip().lower())
            raw = "title-company-location:" + title + "|" + company + "|" + location
        else:
            raw = "message:" + str(job.get("email_message_id") or "unknown")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _job_dedupe_key(job):
    url = _canonical_url(job.get("apply_url"))
    if url:
        return "url:" + url
    title = re.sub(r"\s+", " ", (job.get("title") or "").strip().lower())
    company = re.sub(r"\s+", " ", (job.get("company") or "").strip().lower())
    if title and company and title not in {"job opportunity", "jobs for you", "job alert"}:
        location = re.sub(r"\s+", " ", (job.get("location") or "").strip().lower())
        return "title-company-location:" + title + "|" + company + "|" + location
    return ""



def _semantic_job_key(job):
    title = re.sub(r"\s+", " ", (job.get("title") or "").strip().lower())
    company = re.sub(r"\s+", " ", (job.get("company") or "").strip().lower())
    location = re.sub(r"\s+", " ", (job.get("location") or "").strip().lower())
    if title and company and title not in {"job opportunity", "jobs for you", "job alert"}:
        return "semantic:" + "|".join((title, company, location))
    return ""

def deduplicate_existing_jobs():
    """Remove duplicate active rows, preserving the most progressed record."""
    priority = {"Applied": 7, "Interview": 6, "Ready to Apply": 5, "Review": 4,
                "Rejected": 3, "Not Relevant": 2, "New": 1}
    with connect() as db:
        rows = [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY id DESC").fetchall()]
        groups = {}
        for row in rows:
            keys = {_job_dedupe_key(row), _semantic_job_key(row)} - {""}
            for key in keys:
                groups.setdefault(key, []).append(row)
        removed_ids = set()
        for group in groups.values():
            group = [row for row in group if row["id"] not in removed_ids]
            if len(group) < 2:
                continue
            # Prefer Applied / Interview / progressed statuses; then newest row.
            group.sort(key=lambda row: (priority.get(row.get("status"), 0), row.get("id", 0)), reverse=True)
            keep_id = group[0]["id"]
            remove_ids = [row["id"] for row in group[1:] if row["id"] != keep_id]
            if remove_ids:
                marks = ",".join("?" for _ in remove_ids)
                db.execute(f"DELETE FROM application_log WHERE job_id IN ({marks})", remove_ids)
                db.execute(f"DELETE FROM jobs WHERE id IN ({marks})", remove_ids)
                removed_ids.update(remove_ids)
        return len(removed_ids)

def get_known_message_ids():
    with connect() as db:
        rows = db.execute("SELECT email_message_id FROM jobs WHERE email_message_id IS NOT NULL UNION SELECT email_message_id FROM applied_job_history WHERE email_message_id IS NOT NULL").fetchall()
    return {str(row[0]) for row in rows}

def was_already_applied(job):
    fingerprint = _job_fingerprint(job)
    url = _canonical_url(job.get("apply_url"))
    with connect() as db:
        found = db.execute(
            "SELECT 1 FROM applied_job_history WHERE job_fingerprint=? "
            "OR (? <> '' AND apply_url=?) "
            "OR (lower(trim(coalesce(title,'')))=lower(trim(coalesce(?,''))) "
            "AND lower(trim(coalesce(company,'')))=lower(trim(coalesce(?,''))) "
            "AND (coalesce(location,'')='' OR coalesce(?,'')='' OR lower(trim(location))=lower(trim(?))) "
            "AND trim(coalesce(title,''))<>'' AND trim(coalesce(company,''))<>'') LIMIT 1",
            (fingerprint, url, url, job.get("title"), job.get("company"), job.get("location"), job.get("location"))
        ).fetchone()
        if found:
            semantic_key = _semantic_job_key(job)
            stale_ids = []
            for row in db.execute("SELECT id,apply_url,title,company,location FROM jobs").fetchall():
                existing = dict(row)
                same_url = bool(url and _canonical_url(existing.get("apply_url")) == url)
                same_job = bool(semantic_key and _semantic_job_key(existing) == semantic_key)
                if same_url or same_job:
                    stale_ids.append(existing["id"])
            if stale_ids:
                marks = ",".join("?" for _ in stale_ids)
                db.execute(f"DELETE FROM application_log WHERE job_id IN ({marks})", stale_ids)
                db.execute(f"DELETE FROM jobs WHERE id IN ({marks})", stale_ids)
            return True
    return False


def upsert_job(job):
    # Applied history is checked before any active-job duplicate check.
    if was_already_applied(job):
        return False
    key = _job_dedupe_key(job)
    semantic_key = _semantic_job_key(job)
    if key or semantic_key:
        with connect() as db:
            for row in db.execute("SELECT apply_url,title,company,location FROM jobs").fetchall():
                existing = dict(row)
                if (key and _job_dedupe_key(existing) == key) or (semantic_key and _semantic_job_key(existing) == semantic_key):
                    return False
    with connect() as db:
        cur = db.execute("""
        INSERT OR IGNORE INTO jobs
        (source,email_message_id,title,company,location,salary,description,apply_url,
         email_subject,received_at,match_score,matched_skills,is_indeed,easy_apply,application_type)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            job.get("source", "Other"), job.get("email_message_id"), job.get("title") or "Job opportunity",
            job.get("company"), job.get("location"), job.get("salary"),
            job.get("description"), job.get("apply_url"), job.get("email_subject"),
            job.get("received_at"), job.get("match_score", 0),
            ",".join(job.get("matched_skills", [])), int(bool(job.get("is_indeed"))),
            int(bool(job.get("easy_apply"))), job.get("application_type", "External / Other")
        ))
        return cur.rowcount > 0

def list_jobs(status=None, min_score=0):
    cleanup_expired_applied_jobs()
    with connect() as db:
        # Applied jobs remain in the database for seven days, but are never
        # included in the normal job dashboard.
        if status == "Applied":
            return []
        if status:
            rows = db.execute(
                "SELECT * FROM jobs WHERE status=? AND status!='Applied' AND match_score>=? ORDER BY match_score DESC, id DESC",
                (status, min_score)).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM jobs WHERE status!='Applied' AND match_score>=? ORDER BY match_score DESC, id DESC",
                (min_score,)).fetchall()
        return [dict(r) for r in rows]

def get_job_counts():
    cleanup_expired_applied_jobs()
    with connect() as db:
        applied = db.execute("SELECT COUNT(*) FROM jobs WHERE status='Applied'").fetchone()[0]
        yet_to_apply = db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('New', 'Review', 'Ready to Apply', 'Interview')"
        ).fetchone()[0]
        return {"applied": applied, "yet_to_apply": yet_to_apply}

def get_job(job_id):
    with connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None

def update_status(job_id, status, details=""):
    allowed = {"New", "Review", "Ready to Apply", "Applied", "Interview", "Rejected", "Not Relevant"}
    if status not in allowed:
        raise ValueError(f"Status must be one of: {', '.join(sorted(allowed))}")
    with connect() as db:
        if status == "Applied":
            row = db.execute("SELECT email_message_id,apply_url,title,company,location FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row:
                job = dict(row)
                fingerprint = _job_fingerprint(job)
                canonical_url = _canonical_url(job.get("apply_url"))
                db.execute("INSERT OR IGNORE INTO applied_job_history(email_message_id,apply_url,job_fingerprint,title,company,location) VALUES(?,?,?,?,?,?)",
                           (job.get("email_message_id"), canonical_url, fingerprint, job.get("title"), job.get("company"), job.get("location")))
            db.execute("UPDATE jobs SET status=?, applied_at=CURRENT_TIMESTAMP WHERE id=?", (status, job_id))
        else:
            db.execute("UPDATE jobs SET status=?, applied_at=NULL WHERE id=?", (status, job_id))
        db.execute("INSERT INTO application_log(job_id,action,details) VALUES(?,?,?)",
                   (job_id, status, details))
    cleanup_expired_applied_jobs()
