from pathlib import Path
from pypdf import PdfReader
from docx import Document
from app.config import RESUME_PATH, TARGET_SKILLS, TARGET_TITLES

def read_resume(path=None):
    path = Path(path or RESUME_PATH)
    if not path.exists():
        return ""
    if path.suffix.lower() == ".pdf":
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if path.suffix.lower() == ".docx":
        return "\n".join(p.text for p in Document(str(path)).paragraphs)
    if path.suffix.lower() == ".txt":
        return path.read_text(encoding="utf-8", errors="ignore")
    raise ValueError("Resume must be PDF, DOCX, or TXT")

def score_job(job, resume_text):
    text = " ".join([job.get("title") or "", job.get("description") or "",
                     job.get("location") or ""]).lower()
    resume = (resume_text or "").lower()
    found = [s for s in TARGET_SKILLS if s in text and s in resume]
    title_hit = any(t in (job.get("title") or "").lower() for t in TARGET_TITLES)
    score = min(85, len(found) * 8) + (15 if title_hit else 0)
    if any(x in text for x in ["remote", "work from home", "india", "pan india"]):
        score = min(100, score + 5)
    return score, found

def build_application_notes(job, resume_text):
    score, skills = score_job(job, resume_text)
    skills_text = ", ".join(skills) if skills else "Python and backend development"
    company = job.get("company") or "your team"
    title = job.get("title") or "this position"
    return f"""Application preparation — {title} at {company}

Relevant matching skills: {skills_text}
Resume match score: {score}/100

Suggested short introduction:
I am a Software Engineer with experience building Python backend applications and REST APIs.
I have worked with FastAPI, SQL, MongoDB, Docker and real-time dashboards. I am interested
in discussing how my backend development experience can contribute to your team.

Review this text and edit it to match the actual job description before using it.
"""
