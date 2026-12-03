# Validation record

Date: December 3, 2026. Platform: Windows, CPython 3.12.10 x64.

## Completed checks

- **74 automated tests passed**, with the two real-browser tests excluded from the normal unit suite.
- Tests cover login, missing/default-password behavior, rate limiting, CSRF, origin/host validation, security headers, HTML escaping, credential-CSV rejection, atomic imports, request limits, OS-vault-only secret storage, proxy parsing and safe serialization, certificate/security browser flags, profile path confinement and deletion, account/profile locking, duplicate business prevention, stale edits, atomic job claims, preserved star ratings, submission boundaries, uncertain outcomes, cancellation, AI request construction, draft preservation after AI errors and private setup.
- Python compilation passed for all application modules.
- PowerShell syntax parsing passed for Setup.ps1 and Start.ps1.
- `pip check` reported no broken requirements.
- The lock's dependency closure passed `pip install --dry-run --require-hashes -r requirements.lock` in the populated environment. This checks resolution and lock syntax; it is not a clean reinstall or a rehash of already-installed packages.
- All **89 runtime distributions** in the lock were queried against their version-specific PyPI JSON vulnerability advisory data. **No listed advisories were returned.** The checked versions and results are in `validation/dependency-advisories.json`.
- The source was checked for whitespace errors and the release ZIP was checked to exclude profiles, databases, Git history, installed dependencies and the upstream credential CSV.

## Browser integration result

Two optional tests attempted real headless Chrome against local fixtures: a cross-origin review-editor iframe and the Flask dashboard. Both failed at Chrome startup before reaching the page.

A separate minimal launch of the installed `C:\Program Files\Google\Chrome\Application\chrome.exe`, without SeleniumBase, also exited with code `4294930433`. Chrome reported that its crash server failed to launch and it was self-terminating. The documented crash-reporter testing flag did not resolve that failure.

Therefore **real browser interaction has not passed integration testing in this environment**. The code includes those local fixture tests for re-running on the destination computer. No browser security checks were disabled to force the tests to pass.

## Not exercised

- Real Google login, Google verification prompts, live review editor compatibility or actual posting.
- Public visibility of any review.
- A paid proxy connection, authenticated proxy service acceptance or IP reputation.
- A live Gemini request with a user's API key.
- A clean installation on a second computer.
- Other Python versions or operating systems.

These limitations are why this release is described as hardened source with a tested application core, rather than a verified production posting service.

## Reproduce the tests

After installing the locked environment:

~~~powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pip check
~~~

The browser smoke tests use dummy data and local HTTP fixtures only:

~~~powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
.\.venv\Scripts\python.exe -m pytest -m browser -vv
~~~

There is no test that posts to Google. Keep real credentials and reviews out of test fixtures.
