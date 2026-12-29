# Release checklist

- [ ] `cd backend && .venv/bin/pytest`, on SQLite and PostgreSQL
- [ ] `cd frontend && npm run typecheck && npm run lint && npm test && npm run e2e`
- [ ] `python3 scripts/check_repository.py --history` finds nothing
- [ ] `backend/.venv/bin/agentops-server schemas docs/api` changes nothing
- [ ] CI is green, including the Docker job
- [ ] New migration: only adds, and is tested with old data
- [ ] New metric: compared with an independent library, and its version raised
- [ ] Changed a check that reads text: `scripts/measure_accuracy.py --write`, and what got worse is reported too
- [ ] Changed scoring or prompts: their version raised, so that old and new results are not compared
- [ ] Screens viewed on a desktop and a phone, and new pictures taken with `scripts/screenshots.mjs`
- [ ] README, quality report and development log are up to date
- [ ] Version raised in `backend/pyproject.toml`, `backend/agentops_server/__init__.py`, `sdk/python/pyproject.toml` and `frontend/package.json`
- [ ] Before going online: the list in [SECURITY.md](SECURITY.md#before-you-put-it-on-the-internet)
