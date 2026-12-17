"""Generic browser-assisted application form filler. Never clicks Submit."""
import json
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "profile.json"
FIELD_MAP = {
    "first_name": ["first name", "firstname", "given name"],
    "last_name": ["last name", "lastname", "surname", "family name"],
    "full_name": ["full name", "your name", "candidate name", "name"],
    "email": ["email", "e-mail"], "phone": ["phone", "mobile", "telephone", "contact number"],
    "city": ["city", "current city"], "state": ["state", "province"], "country": ["country"],
    "address": ["address", "street"], "linkedin_url": ["linkedin"],
    "portfolio_url": ["portfolio", "website", "personal site"],
    "years_experience": ["years of experience", "total experience", "work experience"],
    "current_company": ["current company", "employer"], "current_title": ["current title", "current role", "job title"],
    "notice_period": ["notice period", "availability"], "current_salary": ["current salary", "current ctc"],
    "expected_salary": ["expected salary", "expected ctc", "salary expectation"],
    "work_authorization": ["work authorization", "legally authorized", "visa sponsorship"],
}

def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()

def choose_value(label, profile):
    key = norm(label)
    for field, hints in FIELD_MAP.items():
        if any(norm(hint) in key for hint in hints):
            value = profile.get(field)
            if value not in (None, ""):
                return str(value)
    return None

def main(url):
    if not url.startswith(("https://", "http://")):
        raise SystemExit("Refusing to open a non-http(s) application URL.")
    profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8")) if PROFILE_PATH.exists() else {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1500)
        is_indeed_job = "indeed." in (page.url or url).lower()
        # Indeed Easy Apply often requires opening its application flow first.
        # Click only the non-final entry buttons; never click Submit/Continue-to-submit.
        if is_indeed_job:
            for label in ("Easily apply", "Apply with Indeed", "Apply now"):
                try:
                    entry = page.get_by_role("button", name=re.compile(rf"^{re.escape(label)}$", re.I)).first
                    if entry.is_visible(timeout=700):
                        entry.click(timeout=2500)
                        page.wait_for_timeout(1200)
                        break
                except Exception:
                    continue
        fields = page.locator("input:not([type=hidden]):not([type=submit]):not([type=button]), textarea, select")
        missing = []
        for i in range(fields.count()):
            field = fields.nth(i)
            try:
                if not field.is_visible() or not field.is_enabled():
                    continue
                info = field.evaluate("el => { const id=el.id; const lab=id ? document.querySelector('label[for=\\\"'+CSS.escape(id)+'\\\"]') : null; return [lab?.innerText, el.getAttribute('aria-label'), el.getAttribute('placeholder'), el.getAttribute('name')].filter(Boolean).join(' '); }")
                typ = (field.get_attribute("type") or "text").lower()
                if typ in ("checkbox", "radio", "file", "password"):
                    continue
                value = choose_value(info, profile)
                if value:
                    if field.evaluate("el => el.tagName.toLowerCase()") == "select":
                        try:
                            field.select_option(label=value)
                        except Exception:
                            missing.append(info or f"Select field {i+1}")
                    else:
                        field.fill(value)
                else:
                    field.evaluate("el => { el.style.outline='2px solid #d97706'; el.style.backgroundColor='#fff7ed'; el.dataset.jobassistMissing='1'; }")
                    missing.append(info or f"Unlabelled field {i+1}")
            except Exception:
                continue
        report = "<h3>Job Assistant: form review</h3>"
        if "indeed." in (page.url or "").lower():
            report += "<p><b>Indeed:</b> The Easy Apply flow was opened when an entry button was available. Complete any missing steps manually.</p>"
        if missing:
            report += "<p>Fill these highlighted fields manually before submitting:</p><ul>" + "".join(f"<li>{x}</li>" for x in missing) + "</ul>"
        else:
            report += "<p>Saved profile values were filled where a clear match was found. Review every field before submitting.</p>"
        report += "<p><b>Important:</b> This assistant will not submit the application. Review the company, job, answers and consent checkboxes, then submit manually if everything is correct.</p>"
        page.evaluate("html => { const box=document.createElement('aside'); box.innerHTML=html; box.style='position:fixed;z-index:2147483647;top:8px;right:8px;max-width:380px;max-height:45vh;overflow:auto;background:#fff;border:2px solid #2457d6;border-radius:10px;padding:14px;font:14px system-ui;box-shadow:0 4px 20px #0003'; document.body.appendChild(box); }", report)
        print("Browser opened. Complete highlighted fields and submit manually only after reviewing everything.")
        print("Close the browser when finished.")
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        browser.close()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m app.browser_assist <application-url>")
    main(sys.argv[1])
