# Security & Privacy

See `specs/architecture.md` and `AGENTS.md` for security requirements.

- **No auto-send** — Gmail drafts only: the code never calls a send method.
  The `gmail.compose` scope itself [would allow sending](https://developers.google.com/workspace/gmail/api/auth/scopes),
  so the OAuth token must be protected accordingly.
- **Allowlist + roles** — only allowlisted emails get access. No public access.
- **Data minimization** — structured fields only; no raw photos persisted.
- **EU region** (`europe-west9`, Paris) as processing target (GDPR).
- **Secrets** in env vars only.
