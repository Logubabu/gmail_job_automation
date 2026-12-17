from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from app.config import APP_NAME, MIN_MATCH_SCORE
from app.db import init_db, upsert_job, list_jobs, get_job, update_status
from app.gmail_service import fetch_job_emails, move_message_to_trash
from app.extractor import extract_job
from app.matcher import read_resume, score_job, build_application_notes

app = FastAPI(title=APP_NAME)

@app.on_event("startup")
def startup():
    init_db()

class StatusUpdate(BaseModel):
    status: str
    notes: str = ""

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(Path("app/dashboard.html").read_text(encoding="utf-8"))

@app.post("/api/sync-gmail")
def sync_gmail():
    try:
        emails = fetch_job_emails()
        resume = read_resume()
        inserted = 0
        for email in emails:
            job = extract_job(email)
            score, skills = score_job(job, resume)
            job["match_score"], job["matched_skills"] = score, skills
            upsert_job(job)
        return {"emails_checked": len(emails), "jobs_processed": len(emails),
                "note": "Existing jobs are ignored using the email ID and application URL."}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

@app.get("/api/jobs")
def jobs(status: str | None = None, min_score: int = MIN_MATCH_SCORE):
    return list_jobs(status, min_score)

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
