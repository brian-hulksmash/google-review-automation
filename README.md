# Personal Review Manager

A security-focused local rewrite of [mohdtalal3/google-review-automation](https://github.com/mohdtalal3/google-review-automation), for posting your own firsthand reviews. Multiple saved Google accounts are supported; each Google Maps business has one permanent review record across all accounts.

**Validation status:** the application, security checks and worker state machine have automated test coverage. Actual Chrome integration remains unverified in the development environment because the installed Chrome exits during crash-reporter startup. No real Google review, login, paid proxy or live AI request was used for testing. See [VALIDATION.md](VALIDATION.md) before relying on automatic submission.

## What is included

- SeleniumBase Pure CDP automation, preserving the upstream browser engine and separate persistent account profiles.
- Account selection, optional credential-free account CSV import, and manual sign-in directly on Google's page.
- Write or paste review text, or have Gemini edit your experience notes. You choose the star rating and approve the saved draft.
- Automatic submission after you queue the saved review.
- One business identity and one review record across all accounts, with protection against concurrent jobs and accidental retries.
- Optional HTTP(S) proxies, assigned by name to an account.
- Password-protected dashboard at http://127.0.0.1:5000 only.

“Undetected” is the upstream automation approach, not a guarantee. Google may require verification, change its page, reject a submission or withhold a review from public display.

## Start on Windows

Use Windows 11, **64-bit Python 3.12**, and a current installed Google Chrome. This release's dependency lock was resolved for Windows and Python 3.12.

1. Extract the ZIP to a private folder, such as your user Documents folder. Do not run it from inside the ZIP.
2. Open PowerShell in that extracted folder and run:

   ~~~powershell
   .\Setup.ps1
   ~~~

   Setup creates an isolated Python environment, installs the pinned dependencies with SHA-256 verification, and asks you to create a dashboard password of at least 14 characters. No default password is provided.

3. Start the application:

   ~~~powershell
   .\Start.ps1
   ~~~

4. Open http://127.0.0.1:5000 and sign in with the dashboard password. Keep the launcher running while jobs are queued. Press Ctrl+C in that window to stop the app and worker.

If PowerShell blocks local scripts, run these commands instead; this changes execution policy for that process only:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start.ps1
~~~

If `python` points to another version, first create the environment with `py -3.12 -m venv .venv`, then run Setup.

## Connect your accounts

On Dashboard, add your Google email and a label, then choose **Connect**. Sign in directly in the dedicated Chrome window. Complete any Google verification yourself. The app checks that the visible account email matches the email you selected before marking the connection successful.

Do not sign multiple Google identities into the same profile. Each app account has its own profile, separate from your everyday Chrome profile. The app never asks for your Google password, recovery address or authenticator seed.

For a list of your own accounts, use [examples/accounts.csv](examples/accounts.csv). Supported columns are `email,label,proxy_name`; password and authenticator columns are rejected. Import is all-or-nothing and limited to 100 entries per upload.

Refresh the dashboard after a connection completes. Sign-in has a five-minute window; use Connect again if needed.

## Prepare and queue a review

1. Add the business name and its Google Maps listing link. The app accepts full listing URLs or supported Google short links and resolves a stable Maps CID.
2. Select the account and rating. Write your review, or enter accurate notes about your experience.
3. Optional: add your own Gemini API key under Settings, then click **Draft from my notes with AI**. The business name, rating and notes are sent to Google for that request. Read and correct the draft.
4. Click **Save draft**. Confirm that the review describes your experience and that you have not already reviewed this business through another account.
5. Click **Queue saved review**. The worker submits the saved text and rating automatically.

Unsaved edits are not queued. The worker verifies the business, selected account, editor rating and exact text before clicking Post.

Gemini defaults to `gemini-4-hydrogen`, as listed in [Google's model documentation](https://aistudio.google.com/docs/models) when this build was prepared. API access and charges depend on your Google account. You can paste text written elsewhere and use the app without an API key. To change the model, stop the app and run:

~~~powershell
.\.venv\Scripts\python.exe manage.py model YOUR_MODEL_ID
~~~

## When a job needs attention

- **Queued:** waiting for the worker. You can cancel before it is claimed.
- **Preparing:** the worker is checking the page and entering the saved review.
- **Submitted:** Google displayed a confirmation, or you manually confirmed an uncertain outcome. Public visibility is not independently verified. The app will not queue this business again.
- **Needs action:** the worker stopped before clicking Post. Inspect the issue, save the draft and queue it again if appropriate.
- **Uncertain:** Post may have been clicked but the outcome was not confirmed. Check your Google contributions before selecting the matching outcome. There is no automatic retry.
- **Worker offline:** the launcher/worker is stopped or has not reported recently.

A crash before submission needs inspection; a crash at or after the Post boundary becomes uncertain. The app cannot discover all reviews you previously posted outside it, and Google's listings can merge or change identity. Keep the review ledger and confirm prior activity yourself.

## Data and credentials

`data/` holds the database, settings and separate Chrome profiles. Setup restricts this directory to your Windows user and SYSTEM. It contains sensitive browser sessions and review notes. Do not share it.

The dashboard stores a password hash and a random session secret. Gemini keys and proxy endpoints are stored in Windows Credential Manager through keyring. There is no plaintext credential-store fallback.

Authenticated proxies require a temporary browser extension containing their credentials while that browser runs. The extension is written inside the protected account profile, receives credentials only for that proxy's authentication challenges, and is removed on normal shutdown or the next browser start. An abrupt termination may leave this protected temporary file until cleanup.

Removing an account disables it and deletes its local Chrome profile. The business/review history remains to prevent duplicate submissions. Shared proxy entries and the Gemini key remain in Credential Manager until you remove them there. Do not delete the database to “reset” a job.

Stop the app before making a private backup of `data/`. Credential Manager entries are not included in that backup. Do not copy profiles between computers as a substitute for signing in.

To change the dashboard password, stop the app and run:

~~~powershell
.\.venv\Scripts\python.exe manage.py change-password
~~~

Then restart. Existing app sessions will be invalidated.

## Proxy support

Start with your normal connection; a proxy is not required by this app. [PROXIES.md](PROXIES.md) compares optional providers and explains setup.

The app supports HTTP(S) endpoints with or without username/password authentication. Save an endpoint under a name in Settings, then assign that name when adding the account. There is no automatic IP rotation or retry loop after a Google block. TLS certificate validation stays enabled.

## Development and provenance

[SECURITY_NOTES.md](SECURITY_NOTES.md) documents the changes and remaining limits. [UPSTREAM.md](UPSTREAM.md) records the source commit. [VALIDATION.md](VALIDATION.md) lists the checks and how to reproduce them.

The ZIP excludes the upstream credential CSV, Git history, browser profiles, databases and installed packages. It starts with empty local state. The old database and password CSV are deliberately not migrated; reconnect your own accounts.
