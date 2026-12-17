import re
from bs4 import BeautifulSoup

URL_HINTS = (
    "indeed.", "naukri.", "linkedin.", "greenhouse.io", "lever.co",
    "workday", "myworkdayjobs", "jobs."
)

def clean_text(html_or_text):
    value = BeautifulSoup(html_or_text or "", "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", value).strip()

def extract_urls(text):
    urls = re.findall(r'https?://[^\s<>"\']+', text or "")
    found = []
    for url in urls:
        url = url.rstrip(".,);]")
        if any(hint in url.lower() for hint in URL_HINTS):
            found.append(url)
    return list(dict.fromkeys(found))

def extract_job(email):
    raw = email.get("body", "")
    body = clean_text(raw)
    subject = email.get("subject", "")
    combined = f"{subject}. {body}"

    title = None
    for pattern in (
        r"(?i)(?:job title|position|role)\s*[:\-]\s*([^|,.]{3,90})",
        r"(?i)(python developer|backend developer|software engineer|ai engineer|fastapi developer|genai developer)"
    ):
        match = re.search(pattern, combined)
        if match:
            title = match.group(1).strip()
            break
    title = title or (subject[:100] if subject else "Job opportunity")

    company = None
    for pattern in (
        r"(?i)(?:company|employer)\s*[:\-]\s*([A-Z0-9&.,'() -]{2,80})",
        r"(?i)\bat ([A-Z][A-Za-z0-9&.' -]{2,50})"
    ):
        match = re.search(pattern, combined)
        if match:
            company = match.group(1).strip(" .,-")
            break

    location = re.search(r"(?i)(?:location|based in)\s*[:\-]\s*([^|,.]{2,80})", combined)
    salary = re.search(
        r"(?i)(?:₹|INR|USD|\$)\s?[\d,]+(?:\s?[-–to]+\s?(?:₹|INR|USD|\$)?\s?[\d,]+)?(?:\s?(?:LPA|PA|per annum|/year))?",
        combined
    )
    urls = extract_urls(raw + " " + body)

    return {
        "email_message_id": email.get("id"),
        "title": title,
        "company": company,
        "location": location.group(1).strip() if location else None,
        "salary": salary.group(0) if salary else None,
        "description": body[:12000],
        "apply_url": urls[0] if urls else None,
        "email_subject": subject,
        "received_at": email.get("date")
    }
