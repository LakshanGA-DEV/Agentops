# Architectural changes for the Model Intelligence Lab

The lab is a module of the same program. It reuses accounts, roles, projects, provider connections, prices, dataset versions, background jobs and the audit history.

| Change | Where | Effect on existing data |
|---|---|---|
| Tables `model_profiles`, `model_evaluations`, `model_responses` | `models.py`, migration `0002_model_lab` | none |
| Columns `datasets.governance`, `evaluations.self_judged` | same | filled with a default |
| Requests may carry images, token probabilities and streaming | `adapters/base.py` | existing calls unchanged |
| Cached tokens, currency and date in prices | `pricing.py` | old entries stay valid |
| Package `lab/` with suites, scoring, metrics, harness, analysis and importers | new | none |
| 25 routes below `/projects/{id}/lab` | `api/lab.py` | none |
| Limits for model evaluations in project settings | `api/projects.py` | old projects get the defaults |
| 14 pages below `/lab` and a menu entry | `frontend/src/app/(app)/lab` | none |

No existing route, column or test was removed. A test fills a database, applies the migration, and compares every row. Going back a version is supported and removes only the lab's data.
