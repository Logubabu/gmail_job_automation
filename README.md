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

## 5. Apply and move email to Trash
1. Open the job's application link.
2. Complete and submit the application on the employer/Indeed website yourself.
3. Return to the dashboard.
4. Click **Mark Applied & Move Email to Trash**.
5. Confirm the prompt.

Only after your confirmation does the app move the matching source message to Gmail Trash and mark the job Applied. Gmail Trash is recoverable for a limited period under Google's normal retention rules. This is not permanent deletion.

The app uses Gmail's IMAP `X-GM-MSGID` identifier to locate the exact email, rather than relying on a stale mailbox UID. It uses the Gmail IMAP MOVE command; it does not expunge or empty Trash.

## 6. Safety and limitations
- Email access is used to read job alerts and move the selected message to Trash after you confirm an application.
- Treat the App Password like a password. Keep `.env` private; `.gitignore` excludes it.
- Do not commit `.env`, app passwords, or database files to Git.
- The app does not log into Indeed, scrape Indeed pages, bypass CAPTCHA, auto-fill third-party forms, or press the final Submit button.
- Verify each job's company, requirements, location, remote eligibility and work authorization before applying.
- The local dashboard is not protected by login. Do not expose it to the public internet.

## 7. Troubleshooting
- **App passwords missing:** enable 2-Step Verification and check whether your Google account supports App Passwords. Some Workspace/admin or Advanced Protection accounts may block them.
- **Authentication failed:** create a new App Password; do not use your normal Gmail password.
- **IMAP unavailable:** check Gmail settings and account policy. If unsupported, use Gmail API OAuth instead.
- **No jobs found:** check recent job alert messages and increase `GMAIL_LOOKBACK_DAYS` in `.env`.
