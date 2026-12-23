# Integration of the Model Intelligence Lab

| Connection | Evidence |
|---|---|
| Provider connections and their encrypted keys are shared | Browser test: a stand-in server is connected, registered as a model and evaluated over HTTP |
| Prices and their versions are shared | Tests of the estimate, and of cost with cached tokens |
| Datasets, versions and import are shared | The dataset page shows the lab's integrity checks |
| Experiments can hold benchmarks and model evaluations, in separate tables | `test_lab.py`, experiment page |
| Roles apply | Tests: a viewer cannot start, a stranger gets 404 |
| Audit history | Start, go-ahead, cancel, resume and delete are recorded |
| Server restart | Running evaluations are marked interrupted and can be resumed |
| Old data | The migration test compares all rows before and after |

A dataset that an evaluation used cannot be deleted. Synthetic and real results are never compared.

## Not integrated

- Webhooks do not report model evaluations yet.
- The agent benchmark does not use the lab's acceptance criteria.
