# Architecture decisions

**ADR-001: One server instead of several services.** One person can run and understand it, and a result is stored in one transaction. The cost: parts cannot be scaled separately.

**ADR-002: SQLite by default, PostgreSQL when needed.** A new user needs no database server. The same tests run on both. JSON columns are used only in ways both support.

**ADR-003: Background work in threads of the same process.** No queue server to install. After a crash, unfinished work is marked and can be resumed. The cost: only one server process may use a database. A queue would be the next step for larger use.

**ADR-004: Versions never change.** Editing an agent, dataset, prompt, evaluator, price table or threshold creates a new version. Old results keep pointing to what produced them.

**ADR-005: The simulator is a provider like any other.** It goes through the same code as a real model, so tests and the demo exercise the real path. Its results carry a synthetic flag that no setting removes.

**ADR-006: Tasks are the unit for statistics.** Trials of one task are correlated. Counting them as independent gives intervals that are too narrow: in our simulation, 85% to 90% coverage instead of 95% when tasks differ in difficulty. See the [statistical report](reports/STATISTICAL_VALIDATION_REPORT.md).

**ADR-007: No total score for models.** Capabilities use different tasks and scoring. Any average depends on weights that cannot be justified. The coverage table shows each result, and what was not measured.

**ADR-008: Objective checks and judges never mix.** A run passes or fails by objective checks. A judge's score is shown beside it, with a different badge, and with its agreement with people.

**ADR-009: Money needs a person.** An evaluation shows an estimate first. If the price is unknown or above the limit, the server refuses to start without a token that belongs to exactly that estimate.

**ADR-010: Our own SDK name.** `agentops` on PyPI is another product. The import is `agentops_sdk`, so that both can be installed together.

**ADR-011: The browser talks only to the web app.** Next.js forwards `/api`. The cookie stays first-party, and there is no CORS set-up. The cost: the API's address is fixed at build time.

**ADR-012: Migrations only add.** Migration 0002 adds tables and columns. A test upgrades a filled database and compares it. That test found that SQLite's way of changing tables could delete dependent rows. Foreign keys are now off during migrations and checked afterwards.

**ADR-013: Three answers, not two.** The quality gate says passed, failed or not enough evidence. A gate that turns uncertainty into a pass hides problems, and one that turns it into a fail blocks good changes by chance.

**ADR-014: Fewer false alarms for invented figures.** The check flags a figure only when it is clearly in neither the task nor a tool result. On unseen data 81% of its flags are right, up from 32%, and it finds 47% of the answers with invented details, down from 61%. A check that is usually wrong is soon ignored.
