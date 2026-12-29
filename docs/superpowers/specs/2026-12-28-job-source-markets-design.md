# More job sources, by market

Approved by the user on 2026-12-28. LinkedIn is out of scope.

## Goal

See jobs from three markets: Ukraine, Europe and worldwide. Remote jobs must be open to someone
in the selected countries; hybrid and office jobs must be located there. Several countries can
be selected; Romania and Ukraine are the default in the Europe and Worldwide profiles.

## Approaches

- **Chosen:** one list of countries in the filter profile, plus three ready-made profiles.
  Sources stay shared and collect everything; the profile decides what each user sees.
- Rejected: a market tag on every source with a market switch. A worldwide job board also lists
  Romanian jobs, so the source doesn't tell where a job can be done.
- Rejected: narrowing by country at the source. Sources narrow by broad category only
  (`docs/SOURCES.md`), and other users have other countries.

## Behaviour

| Job (Romania and Ukraine selected)  | Result            |
| ----------------------------------- | ----------------- |
| Remote, Ukraine only                | shown             |
| Remote, Europe / EMEA / worldwide   | shown             |
| Remote, US only or Netherlands only | hidden            |
| Hybrid or office, Kyiv or Cluj      | shown             |
| Hybrid or office, Berlin            | hidden            |
| Hybrid or office, place not known   | shown, unverified |
| Bucharest, format not stated        | shown, unverified |

| Profile   | Countries                   | Accepts                |
| --------- | --------------------------- | ---------------------- |
| Ukraine   | Ukraine                     | remote, hybrid, office |
| Europe    | Romania, Ukraine (editable) | remote, hybrid, office |
| Worldwide | Romania, Ukraine (editable) | remote                 |

## Work, as four issues

1. Country support in the filter, the form and the ready-made profiles. After #29 (same files).
2. Ukraine: more DOU and Djinni coverage, Happy Monday, and no false "closed" jobs.
3. Europe: DevJob.ro, BestJobs, Hipo, Arbeitnow. After 1 and 2.
4. Worldwide: Himalayas, Jobicy, Working Nomads, Remote OK. After 1 and 2.

The checks since then ruled out most of 3 and 4: see *Checked and not used* in
[SOURCES.md](../../SOURCES.md) before picking one up.

## Not used

Checked 2026-12-28 with the app's User-Agent. Work.ua, Robota.ua and eJobs.ro answer 403;
Remotive's robots.txt disallows `/api/`. We never work around a refusal.
