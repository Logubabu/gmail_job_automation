import re
from bs4 import BeautifulSoup

PORTAL_DOMAINS = {
    "Indeed": ("indeed.",),
    "Naukri": ("naukri.",),
    "LinkedIn": ("linkedin.",),
    "Foundit": ("foundit.", "monsterindia."),
    "Instahyre": ("instahyre." ,),
    "Cutshort": ("cutshort." ,),
    "Hirist": ("hirist." ,),
    "iimjobs": ("iimjobs." ,),
    "Shine": ("shine." ,),
    "TimesJobs": ("timesjobs." ,),
    "Glassdoor": ("glassdoor." ,),
    "Wellfound": ("wellfound." , "angel.co"),
    "Greenhouse": ("greenhouse.io",),
    "Lever": ("lever.co",),
    "Workday": ("myworkdayjobs.", "workday.com"),
}
URL_HINTS = tuple(domain for domains in PORTAL_DOMAINS.values() for domain in domains) + (
    "jobs.", "/careers/", "/career/", "apply.workable.com", "ashbyhq.com",
    "smartrecruiters.com", "jobvite.com", "icims.com", "successfactors.com"
)


def detect_source(text, urls):
    haystack = (text or "").lower() + " " + " ".join(urls).lower()
    for portal, domains in PORTAL_DOMAINS.items():
        if any(domain in haystack for domain in domains):
            return portal
    if any(x in haystack for x in ("workable.com", "ashbyhq.com", "smartrecruiters.com", "jobvite.com", "icims.com", "successfactors.com")):
        return "Company Careers / ATS"
    if re.search(r"(?i)\b(careers|talent acquisition|job alert)\b", haystack):
        return "Company Careers / Other"
    return "Other"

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

def _best_apply_url(raw_html, fallback_text):
    """Prefer actual job/apply links over unsubscribe, preference and tracking links."""
    soup = BeautifulSoup(raw_html or "", "html.parser")
    candidates = []
    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href", "").strip()
        label = anchor.get_text(" ", strip=True).lower()
        if not href.startswith(("http://", "https://")):
            continue
        lower = href.lower()
        if not any(h in lower for h in URL_HINTS):
            continue
        bad = any(x in lower or x in label for x in (
            "unsubscribe", "email-preferences", "preferences", "privacy", "terms", "feedback"
        ))
        if bad:
            continue
        score = 0
        if any(x in label for x in ("apply", "view job", "see job", "job details")):
            score += 10
        if "indeed." in lower:
            score += 4
        if any(x in lower for x in ("/viewjob", "/rc/clk", "jk=")):
            score += 5
        candidates.append((score, href.rstrip(".,);]")))
    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]
    urls = extract_urls(fallback_text)
    return urls[0] if urls else None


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
    source = detect_source(f"{email.get('from', '')} {subject} {body}", urls)
    # Indeed emails often render Easy Apply labels only in anchor/button HTML,
    # so inspect both visible text and the original markup.
    markup_text = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    indeed_easy_apply = bool(re.search(
        r"(?i)(easy\s*apply|easily\s*apply|indeed\s+apply|apply\s+with\s+indeed|one[- ]click\s+apply)",
        raw + " " + body + " " + markup_text
    ))
    is_indeed = source == "Indeed" or any("indeed." in u.lower() for u in urls)
    if is_indeed:
        source = "Indeed"
    # An Indeed application endpoint is a useful secondary signal when alert
    # wording is sparse. Do not infer Easy Apply from a generic job-detail URL.
    if is_indeed and re.search(r"(?i)(/applystart|/easyapply|indeed.?apply)", " ".join(urls)):
        indeed_easy_apply = True
    easy_apply_detected = indeed_easy_apply
    apply_url = _best_apply_url(raw, raw + " " + body)

    # Prefer a meaningful Indeed job-link label when the email subject is a
    # generic digest heading such as "Jobs for you".
    if is_indeed and (not title or title.lower() in {"jobs for you", "job alert", "new jobs"}):
        soup = BeautifulSoup(raw, "html.parser")
        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href", "").lower()
            label = anchor.get_text(" ", strip=True)
            if "indeed." in href and len(label) >= 5 and not re.search(r"(?i)\b(apply|view job|unsubscribe|see all jobs)\b", label):
                title = label[:100]
                break

    return {
        "email_message_id": email.get("id"),
        "title": title,
        "company": company,
        "location": location.group(1).strip() if location else None,
        "salary": salary.group(0) if salary else None,
        "description": body[:12000],
        "apply_url": apply_url,
        "source": source,
        "is_indeed": is_indeed,
        "easy_apply": easy_apply_detected,
        "application_type": f"{source} Easy Apply" if easy_apply_detected else source,
        "email_subject": subject,
        "received_at": email.get("date")
    }
