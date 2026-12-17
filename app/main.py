from pathlib import Path
import asyncio
import os
import subprocess
import sys
from contextlib import suppress
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from app.config import APP_NAME, MIN_MATCH_SCORE
from app.db import init_db, upsert_job, list_jobs, get_job, get_job_counts, update_status, cleanup_expired_applied_jobs, get_known_message_ids, was_already_applied
from app.gmail_service import fetch_job_emails, move_message_to_trash
from app.extractor import extract_job
from app.matcher import read_resume, score_job, build_application_notes

app = FastAPI(title=APP_NAME)

async def applied_job_cleanup_loop():
    """Run retention cleanup periodically even when the dashboard is idle."""
    while True:
        cleanup_expired_applied_jobs()
        await asyncio.sleep(60 * 60)  # once per hour

@app.on_event("startup")
async def startup():
    init_db()
    app.state.cleanup_task = asyncio.create_task(applied_job_cleanup_loop())

@app.on_event("shutdown")
async def shutdown():
    task = getattr(app.state, "cleanup_task", None)
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

class StatusUpdate(BaseModel):
    status: str
    notes: str = ""

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(Path("app/dashboard.html").read_text(encoding="utf-8"))

@app.post("/api/sync-gmail")
def sync_gmail():
    try:
        known_ids = get_known_message_ids()
        emails = fetch_job_emails(skip_message_ids=known_ids)
        resume = read_resume()
        inserted = 0
        already_applied = 0
        duplicates_skipped = 0
        for email in emails:
            job = extract_job(email)
            if was_already_applied(job):
                already_applied += 1
                continue
            score, skills = score_job(job, resume)
            job["match_score"], job["matched_skills"] = score, skills
            if upsert_job(job):
                inserted += 1
            else:
                duplicates_skipped += 1
        return {"emails_checked": len(emails), "new_jobs_added": inserted,
                "already_applied_skipped": already_applied,
                "duplicate_jobs_skipped": duplicates_skipped,
                "note": "Previously seen Gmail messages are skipped before downloading their bodies. Canonical apply URLs are checked against applied history and active jobs before insertion. Indeed Easy Apply labels are detected from alert text and links."}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

@app.get("/api/jobs")
def jobs(status: str | None = None, min_score: int = MIN_MATCH_SCORE):
    return list_jobs(status, min_score)

@app.get("/api/job-counts")
def job_counts():
    return get_job_counts()

@app.get("/api/jobs/{job_id}")
def job_detail(job_id: int):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job

@app.patch("/api/jobs/{job_id}/status")
def set_status(job_id: int, payload: StatusUpdate):
    if not get_job(job_id):
        raise HTTPException(404, "Job not found")
    try:
        update_status(job_id, payload.status, payload.notes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "status": payload.status}

@app.post("/api/jobs/{job_id}/start-assisted-apply")
def start_assisted_apply(job_id: int):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if not job.get("apply_url"):
        raise HTTPException(400, "No application URL was found for this job.")
    try:
        command = [sys.executable, "-m", "app.browser_assist", job["apply_url"]]
        kwargs = {"cwd": str(Path(__file__).resolve().parent.parent)}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        subprocess.Popen(command, **kwargs)
        return {"ok": True, "message": "Assisted application browser started. Missing fields are highlighted for manual entry; review and submit yourself."}
    except Exception as exc:
        raise HTTPException(500, f"Could not start browser assistance: {exc}")

@app.get("/api/jobs/{job_id}/application-notes")
def application_notes(job_id: int):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {"notes": build_application_notes(job, read_resume())}


@app.post("/api/jobs/{job_id}/mark-applied-and-trash")
def mark_applied_and_trash(job_id: int):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    message_id = job.get("email_message_id")
    if not message_id:
        raise HTTPException(400, "This job has no linked Gmail message, so its email cannot be moved.")
    try:
        result = move_message_to_trash(message_id)
        update_status(job_id, "Applied", "User confirmed application submission; source email moved to Gmail Trash.")
        return {"ok": True, "status": "Applied", **result}
    except Exception as exc:
        raise HTTPException(502, f"Could not move email to Trash. Job was not marked Applied. Details: {exc}")
