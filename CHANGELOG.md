# Changes

## Multi-account review flexibility and submission pacing

- Removed the one-review-per-business restriction. Each account may review each business once; any number of accounts may review the same business.
- Added per-proxy randomized 15-90 minute submission cooldowns, 3 reviews per proxy per day, 2 reviews per account per day, and an 08:00-22:00 local posting window, all configurable in data/settings.json.
- Added proxy exit-country verification before each proxied submission: only the configured country (default US) may submit; non-matching or unverifiable exits flag the review for attention.
- Added per-business review text similarity rejection, human-like character-by-character typing, and jittered waits throughout the browser flow.
- Unexpected pre-click failures now auto-retry up to 2 attempts; post-click ambiguity still never auto-retries.
- Existing databases are migrated automatically; all historical review records are preserved.

## 2026-12-03: local security rewrite

- Preserved SeleniumBase Pure CDP and separate persistent profiles for multiple user-owned accounts.
- Replaced stored Google passwords and TOTP seeds with direct manual Google sign-in.
- Added local-only password-protected dashboard, CSRF/origin/host defenses, escaped templates and strict content policy.
- Added immutable business identity, permanent cross-account review ledger, optimistic draft versions, atomic queue claims and conservative crash recovery.
- Added user-controlled star ratings, saved review text and optional AI editing of firsthand notes.
- Added OS-vault API/proxy storage, scoped temporary proxy authentication and certificate validation with proxies.
- Added dependency pins/hashes, PowerShell setup/start scripts and automated security/workflow tests.
- Removed the exposed source CSV from the release tree and removed the alternate insecure bot.
- Chrome integration validation remains pending because the development environment's Chrome fails during startup. See VALIDATION.md.
