# Component catalogue

All in `frontend/src/components`.

| Component | File | What it does |
|---|---|---|
| `Button`, `ButtonLink`, `IconButton`, `CopyButton` | `ui.tsx` | Main, second, quiet and danger styles, with a busy state |
| `Panel`, `Fact`, `Meter`, `Badge`, `Status`, `Risk` | `ui.tsx` | Surfaces and small facts |
| `Nature`, `SyntheticBadge` | `ui.tsx` | Objective check or model opinion. Synthetic data. |
| `Field`, `Input`, `Textarea`, `Select`, `Toggle`, `Checkbox`, `SearchBox` | `ui.tsx` | Fields with label, hint and error connected for screen readers |
| `Table`, `Pager`, `Tabs` | `ui.tsx` | Rows can open a page. Tabs work with the arrow keys. |
| `Dialog`, `Confirm` | `ui.tsx` | Native dialog. Focus goes to the first field, and back to the button afterwards. `Confirm` can ask for the name. |
| `Notice`, `Empty`, `ErrorState`, `Skeleton`, `Async` | `ui.tsx` | `Async` shows loading, error with retry, or the content. Old content stays while a refresh fails. |
| `ToastProvider`, `useToast` | `ui.tsx` | Short messages |
| `Code` | `ui.tsx` | Text with simple highlighting, built from React nodes, so recorded text can never become markup |
| `Shell`, `PageHeader` | `shell.tsx` | Navigation, project menu, notifications, search with Ctrl+K |
| `Globe` | `globe.tsx` | The planet with the agents |
| `MetricCard` | `metric.tsx` | The coloured figures |
| `RunTrend`, `TokensAndCost`, `RateLines`, `LatencyLines`, `FailureDonut`, `Histogram`, `ProfileRadar` | `charts.tsx` | Each chart also has its data as a hidden table |
| `IntervalPlot`, `DifferencePlot` | `charts.tsx` | Rates and differences with their intervals |
| `JsonField`, `PairsEditor`, `NumberField`, `Steps` | `inputs.tsx` | Inputs for settings |
| `AgentForm`, `EvaluatorForm`, `SchemaForm`, `PromptEditor`, `ModelForm` | own files | The larger forms |
| `ImportDialog`, `CaseDialog` | `dataset-tools.tsx` | Check a file before storing it. Edit a test case. |
| `BenchmarkView` | `results.tsx` | Results of a benchmark, also inside experiments |
| `EvaluationTable`, `SummaryView`, `ComparisonView`, `Acceptance`, `IntegrityPanel`, `Reliability`, `Confusion` | `lab-parts.tsx` | Model Lab |

Shared logic in `frontend/src/lib`: `useApi` (loading, polling, errors), `useAction` (busy state), `useQueryState` (filters in the address), `useUnsavedWarning`.
