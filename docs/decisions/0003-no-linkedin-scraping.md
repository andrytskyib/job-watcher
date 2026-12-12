# 0003. No LinkedIn scraping

- Status: Accepted
- Date: 2026-12-12

## Context

LinkedIn has many relevant vacancies. Its Terms of Service forbid scraping, and it actively
blocks bots (login walls, rate limits, account restrictions). Scraping would risk the user's
account and break constantly.

## Decision

Never scrape LinkedIn. The sanctioned path is LinkedIn job-alert emails: LinkedIn sends them
to the user, and we read them over IMAP (`IMAP_HOST`, `IMAP_USER`, `IMAP_PASSWORD`,
`IMAP_FOLDER` in `.env`). Implemented as `LinkedInEmailScraper` (`name = "linkedin_email"`),
disabled by default in `config/sources.yaml`.

## Consequences

- Coverage is limited to what alerts contain (title, company, location, link; usually no full
  description → `description_is_full = false`).
- Latency follows LinkedIn's alert schedule, not ours.
- Requires IMAP credentials (app password) in `.env`, and a sanitized email fixture before
  the parser is written.
- No HTTP request is ever made to linkedin.com by the app.
