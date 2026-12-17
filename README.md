# Gmail Job Automation — IMAP Assisted Edition

This version does not require `credentials.json` or Google Cloud OAuth. It connects to Gmail using IMAP over SSL and a Google App Password.

## 1. Create a Gmail App Password
1. Turn on 2-Step Verification for your Google account.
2. Open your Google Account Security settings: https://myaccount.google.com/security
3. Find **App passwords** (Google only shows this option for eligible accounts).
4. Create an app password for this local project and copy the 16-character value.
5. Never use your normal Gmail password in this project. Never share the app password.

If Google Workspace policy or your account does not offer App Passwords, this IMAP method may not be available. Use the Gmail API OAuth method instead.

## 2. Enable Gmail IMAP
Open Gmail settings → See all settings → Forwarding and POP/IMAP (or the IMAP access setting if shown) and enable IMAP access where available. Gmail account settings can vary.

## 3. Install on Windows
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```
Edit `.env`:
```env
GMAIL_ADDRESS=youraddress@gmail.com
GMAIL_APP_PASSWORD=your16characterapppassword
```
Remove spaces from the app password when entering it. Put your resume at `resumes/resume.pdf`.

## 4. Run
```powershell
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000 and click **Sync Gmail job alerts**.

## 5. Assisted application form filling
1. Copy `profile.example.json` to `profile.json` and complete your personal details. Keep this file private; it is excluded from Git.
2. Install the browser once after installing requirements: `python -m playwright install chromium`.
3. Click **Start assisted application** on a job card. A browser opens the application page and fills fields only when a clear matching value exists in your profile.
4. Missing or unclear fields are highlighted in orange and listed in a review panel. Fill those fields manually, check every answer and required consent, and submit manually only when correct.
5. The helper never clicks Submit, accepts legal declarations, chooses demographic answers, or bypasses login, MFA, CAPTCHA, or portal restrictions. Always review every filled value.

## 6. Apply and move email to Trash
1. Open the job's application link.
2. Complete and submit the application on the employer/Indeed website yourself.
3. Return to the dashboard.
4. Click **Mark Applied & Move Email to Trash**.
5. Confirm the prompt.

Only after your confirmation does the app move the matching source message to Gmail Trash and mark the job Applied. Gmail Trash is recoverable for a limited period under Google's normal retention rules. This is not permanent deletion.

The app uses Gmail's IMAP `X-GM-MSGID` identifier to locate the exact email, rather than relying on a stale mailbox UID. It uses the Gmail IMAP MOVE command; it does not expunge or empty Trash.

## 7. Indeed Easy Apply and assisted form filling
The parser checks Indeed sender details, job links, email text and HTML labels for “Easily apply”, “Easy Apply”, “Apply with Indeed” and related indicators. It extracts the Indeed job link (including common `rc/clk?jk=...` tracking links), stores the job as Indeed / Easy Apply when the alert contains a reliable signal, and displays the Easy Apply label on the dashboard.

For Indeed links, Start assisted application attempts to open the non-final Easy Apply entry flow when a matching entry button is available, then fills fields that clearly match `profile.json`. Missing or ambiguous fields are highlighted for manual completion. It never clicks the final Submit button or accepts legal/consent declarations for you. Indeed may require login, profile completion, screening answers, uploads or CAPTCHA; those steps must be completed by you.

## 8. Safety and limitations
- Email access is used to read job alerts and move the selected message to Trash after you confirm an application.
- Treat the App Password like a password. Keep `.env` private; `.gitignore` excludes it.
- Do not commit `.env`, app passwords, or database files to Git.
- Browser-assisted autofill is generic and best-effort; portal-specific questions, dropdowns, checkboxes, uploads, login, MFA and CAPTCHA may need manual handling. The helper never presses the final Submit button.
- Verify each job's company, requirements, location, remote eligibility and work authorization before applying.
- The local dashboard is not protected by login. Do not expose it to the public internet.

## 9. Troubleshooting
- **App passwords missing:** enable 2-Step Verification and check whether your Google account supports App Passwords. Some Workspace/admin or Advanced Protection accounts may block them.
- **Authentication failed:** create a new App Password; do not use your normal Gmail password.
- **IMAP unavailable:** check Gmail settings and account policy. If unsupported, use Gmail API OAuth instead.
- **No jobs found:** check recent job alert messages and increase `GMAIL_LOOKBACK_DAYS` in `.env`.


## 10. Supported job portals
The Gmail alert parser recognises Indeed, Naukri, LinkedIn, Foundit (formerly Monster India), Instahyre, Cutshort, Hirist, iimjobs, Shine, TimesJobs, Glassdoor, Wellfound, Greenhouse, Lever, Workday, and common company career/ATS links (Workable, Ashby, SmartRecruiters, Jobvite, iCIMS and SuccessFactors). It records the detected source and flags explicit Easy Apply / Easily Apply wording when present in the alert. Indeed alert HTML is inspected as well as visible text, because some alerts place the Easy Apply label in a link or button.

Portal coverage depends on the alert email containing enough source text or a recognisable link. Some portals send generic tracking links or omit job details; those messages may be classified as Other or may not yield a usable application URL. This app reads Gmail alerts; it does not scrape private portal accounts or bypass portal login/CAPTCHA.


## 11. Hide and automatically delete applied jobs
- Jobs marked **Applied** are hidden from the dashboard immediately, including from the default list and status filters.
- Applied jobs and their application-log records are retained in SQLite for seven days after the Applied confirmation, then deleted automatically. A background cleanup runs hourly while the app is running; cleanup also runs during database initialization and job-list requests.
- If the app is turned off when a job reaches its seven-day expiry, it is deleted the next time the app starts or performs a cleanup.
- A small `applied_job_history` table keeps only a fingerprint, source message ID, application URL, title/company and applied timestamp. This lets future syncs reject an already-applied job even after its full job record is deleted after seven days.
- During Gmail sync, known message IDs are checked before downloading email bodies. New alerts are checked against the applied-job history before insertion.
- Apply URLs are normalized to remove common tracking parameters. Indeed `/rc/clk` links are normalized using their stable `jk` job key, so different alert/tracking links for the same Indeed posting match the same history record.
- Existing active jobs are deduplicated on application URL and, when available, exact normalized title + company + location. Duplicate records and their audit rows are removed at startup; new duplicate alerts are skipped during sync.
- The applied-job history check is local to this app. If you applied directly on Indeed or another portal outside this app, the project cannot know that unless you record that application here; it does not inspect private portal account histories or bypass login.
- Jobs that are not marked Applied are not affected by this seven-day cleanup.
