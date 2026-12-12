---
description: Run Playwright (all specs or one) with trace on
argument-hint: "[spec file or grep]"
allowed-tools: Bash
---

Run `cd e2e && npx playwright test --project=chromium-desktop --project=mobile --trace on $ARGUMENTS`.
Summarize passed / failed / fixme / flaky per project. For failures, show the assertion and
the trace path (`npx playwright show-trace <path>`).
