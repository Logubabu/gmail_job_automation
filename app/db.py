import sqlite3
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
            email_subject TEXT,
            received_at TEXT,
            match_score INTEGER DEFAULT 0,
            matched_skills TEXT DEFAULT '',
            status TEXT DEFAULT 'New',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(email_message_id, apply_url)
        )""")
        db.execute("""
        CREATE TABLE IF NOT EXISTS application_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(job_id) REFERENCES jobs(id)
        )""")

def upsert_job(job):
    with connect() as db:
        db.execute("""
        INSERT OR IGNORE INTO jobs
        (email_message_id,title,company,location,salary,description,apply_url,
         email_subject,received_at,match_score,matched_skills)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (
            job.get("email_message_id"), job.get("title") or "Job opportunity",
            job.get("company"), job.get("location"), job.get("salary"),
            job.get("description"), job.get("apply_url"), job.get("email_subject"),
            job.get("received_at"), job.get("match_score", 0),
            ",".join(job.get("matched_skills", []))
        ))

def list_jobs(status=None, min_score=0):
    with connect() as db:
        if status:
            rows = db.execute(
                "SELECT * FROM jobs WHERE status=? AND match_score>=? ORDER BY match_score DESC, id DESC",
                (status, min_score)).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM jobs WHERE match_score>=? ORDER BY match_score DESC, id DESC",
                (min_score,)).fetchall()
        return [dict(r) for r in rows]

def get_job(job_id):
    with connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None

def update_status(job_id, status, details=""):
    allowed = {"New", "Review", "Ready to Apply", "Applied", "Interview", "Rejected", "Not Relevant"}
    if status not in allowed:
        raise ValueError(f"Status must be one of: {', '.join(sorted(allowed))}")
    with connect() as db:
        db.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
        db.execute("INSERT INTO application_log(job_id,action,details) VALUES(?,?,?)",
                   (job_id, status, details))
