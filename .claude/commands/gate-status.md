---
description: Show which gates passed for the current staged tree and HEAD
allowed-tools: Bash
---

Run and summarize as a small table (gate → passed/missing/FAIL, tree or sha):
`tree=$(git write-tree); head=$(git rev-parse HEAD); ls .gates/passed/ 2>/dev/null | grep -E "$tree|$head"; ls .gates/reviews/ 2>/dev/null | grep -E "$tree|$head"; python3 scripts/gates/review.py check code security; python3 scripts/gates/review.py check branch`.
Mention that any restage changes the tree hash and invalidates earlier results.
