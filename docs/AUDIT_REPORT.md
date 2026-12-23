# Repository audit before the work

Date: 23 December 2026.

| Question | Finding |
|---|---|
| Content of the repository | One commit with a one-line `README.md`. No code, no licence, no settings. |
| Existing work to preserve | None apart from that commit, which is still the first one in the history |
| Visibility | Public. So secrets, programs and databases must never be committed. |
| Name | `agentops` is also the name of a product and PyPI package by AgentOps-AI. The SDK uses another name. |
| Design reference | One image of an overview screen. Its numbers are examples and were not copied as data. |
| Environment | Linux container, 2 cores, Python 3.12, Node.js. Docker without a running daemon, so containers are tested on GitHub instead. |

The state before the Model Intelligence Lab was added is described in [AGENTOPS_EXTENSION_AUDIT.md](reports/AGENTOPS_EXTENSION_AUDIT.md).
