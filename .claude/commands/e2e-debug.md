---
description: Run one Playwright spec headed with the inspector; summarize the trace on failure
argument-hint: "<spec>"
allowed-tools: Bash, Read
---

Run `cd e2e && PWDEBUG=1 npx playwright test $1 --project=chromium-desktop --headed --trace on`.
The user drives the inspector. If it fails, open the trace zip under `e2e/test-results/`,
and summarize: failing step, last actions, console errors, failed network requests.
