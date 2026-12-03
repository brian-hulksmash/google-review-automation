# Security changes and limits

Prepared December 3, 2026 against upstream commit 7a4dec4cf2e1adedb7f82e39fce737b8b2411400.

| Finding in the upstream application | Change in this version |
| --- | --- |
| Plaintext Google passwords and TOTP seeds in imported data/database | Removed these fields and the password-login code. Sign in directly with Google in a dedicated profile. |
| Credential CSV present in the source tree | Removed from the current tree and release ZIP; examples contain no real credentials. Upstream history has not been rewritten. |
| Known/default dashboard password and predictable session configuration | Mandatory interactive password setup, password hashing, random session secret and failed-login throttling. |
| Dashboard exposed beyond the local machine | Waitress binds to 127.0.0.1 only; local trusted-host checks. |
| Missing CSRF defenses and executable interpolation in templates | CSRF tokens, origin checks, SameSite cookies, escaped templates and a restrictive self-hosted content policy. |
| Large or mixed credential imports | Size limits, explicit non-secret columns, input validation and atomic imports. |
| Unpinned packages | Exact direct versions and an 89-distribution Windows/Python 3.12 SHA-256 lock. |
| Profiles persisted after deleting an account | Profile locks, path confinement, removal of profile bytes and disabled account records. |
| Business/account retries could cause duplicate submissions | Stable Maps CID, unique business/review constraints, atomic claims and a permanent cross-account ledger. |
| Resetting a job could alter its rating | Retained saved rating and text; version checks prevent stale draft edits. |
| A crash could lead to another automatic Post | Durable submitting state before the click; uncertain outcomes require manual inspection. |
| Proxy credentials could appear in runtime artifacts | OS vault storage, private scoped authentication extension, JSON-safe credential serialization and cleanup. |
| Browser proxy defaults disabled TLS checks | SecureConfig removes certificate-error bypass flags and restores browser security settings while keeping Pure CDP. |

## Trust boundary

This is a local, single-user application, not a remotely hosted service. The dashboard uses HTTP on loopback, so its cookie is HttpOnly/SameSite Strict but is not marked Secure. Do not expose port 5000 through a tunnel, port forward or public reverse proxy.

The OS user running it can access its data and browser sessions. OS vault storage and filesystem permissions do not protect against malicious software already running as that same user. The application does not collect Google passwords, but Chrome's own session/profile data remains sensitive.

Proxy credentials are available in a protected temporary extension while Chrome runs. A forced termination can leave that file until the next cleanup. Proxy credentials are never placed in command-line arguments or database records. The extension supplies them only for the configured proxy's authentication challenge, not a website's HTTP authentication prompt.

The application rejects credential CSVs; it cannot remove credentials already published in an upstream repository, Git history or downloaded copy. Do not import or test accounts from the upstream CSV.

## Submission semantics

The application serializes jobs and profiles. It stores `submitting` before the Post click. Failure after this point is ambiguous and is not retried automatically. This prevents the common failure of blindly posting again after a timeout; it cannot guarantee exactly-once delivery across an external web interface.

A saved business has one review record across all local accounts. The app cannot inspect every past review on every Google account or reliably identify every merged/recreated listing. The owner's firsthand-experience and prior-review confirmation remains necessary.

English selectors and a visible account label are required. A layout change or inability to confirm the email, listing, stars or exact text stops the job. A Google confirmation does not establish public visibility.

## Dependency and browser limits

The locked versions were checked against PyPI's version-specific vulnerability advisory data. No listed advisories were returned on the check date. That is not a full supply-chain audit or a guarantee against undisclosed vulnerabilities.

SeleniumBase Pure CDP remains in use. Browser startup is bounded to 45 seconds and cleans up matching registered browser instances on failure. Manual Google connection allows up to five minutes. Profile removal rejects links/junctions and paths outside the account's profile location.

Actual Chrome/Google integration and a paid authenticated proxy were not successfully exercised in this environment. See VALIDATION.md for the exact test result. Revalidate after a Chrome, SeleniumBase or Google page change; do not loosen account, certificate, rating or text checks to force a submission.
