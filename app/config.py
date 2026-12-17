import os
from dotenv import load_dotenv
load_dotenv()

APP_NAME = os.getenv("APP_NAME", "Gmail Job Automation")
DATABASE_PATH = os.getenv("DATABASE_PATH", "data/jobs.db")
GMAIL_CREDENTIALS_FILE = os.getenv("GMAIL_CREDENTIALS_FILE", "credentials.json")
GMAIL_TOKEN_FILE = os.getenv("GMAIL_TOKEN_FILE", "token.json")
RESUME_PATH = os.getenv("RESUME_PATH", "resume/Loganathan_R_Resume.pdf")
GMAIL_LOOKBACK_DAYS = int(os.getenv("GMAIL_LOOKBACK_DAYS", "30"))
MIN_MATCH_SCORE = int(os.getenv("MIN_MATCH_SCORE", "35"))

TARGET_TITLES = [
    "python developer", "backend developer", "backend engineer",
    "fastapi developer", "software engineer", "software developer",
    "ai engineer", "genai developer", "machine learning engineer",
    "python engineer","full stack developer"
]
TARGET_SKILLS = [
    "python", "fastapi", "django", "flask", "sql", "mysql",
    "postgresql", "mongodb", "docker", "rest api", "websocket",
    "react", "redis", "aws", "azure", "rag", "llm",
    "generative ai", "selenium", "web scraping"
]
