# Release readiness

**Verdict: ready to use on your own computer and to continue developing. Not ready for production with real customers.**

| Condition | State |
|---|---|
| All tests pass on two databases and on GitHub | yes |
| Starts from a clean checkout, with and without Docker | yes, on Linux |
| No secrets, programs or databases in any commit | yes, checked by `scripts/check_repository.py --history` |
| Works without an API key | yes |
| Known limits are written down | yes |
| A real provider was used | **no** |
| Tested on a Mac | **no** |
| Security review by someone else | **no** |
| Tested by other people | **no** |
| Load test, backup and restore exercise | **no** |
| A name of its own | **no**: `agentops` belongs to an established product |

## Before others rely on it

1. Connect one real provider with a small limit, run one agent and one evaluation, and compare tokens and cost with the provider's own page.
2. Run `./scripts/setup.sh` on a Mac.
3. Ask two or three people to use it without help, and watch.
4. Let someone with security experience read [SECURITY.md](../SECURITY.md) and try to break it.
5. Choose another name before a public release.

There is no claim here that the platform is complete, better than others, or new. The Model Intelligence Lab measures what its [specification](../lab/MODEL_EVALUATION_SPECIFICATION.md) lists, and nothing more.
