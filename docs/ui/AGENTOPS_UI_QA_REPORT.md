# UI test report

23 December 2026, repeated on 29 December 2026 with the new screens. Chrome on Linux, production build, with a simulator project.

| Check | How | Result |
|---|---|---|
| Every screen opens without an error in the console or a server error | 66 addresses in four sizes | passed |
| Nothing is wider than the window | 390, 820, 1280 and 1920 px | passed |
| WCAG 2.0, 2.1 and 2.2, levels A and AA, automatic rules | axe-core on 66 addresses | no violations left |
| Keyboard | Skip link, dialog focus, Escape, focus returns | passed |
| Reduced motion | No running animation | passed |
| Look | Every screen viewed by eye at 1440 px, six of them on a phone and one on a tablet | defects below were fixed |

## Defects found and fixed

| Defect | Found by |
|---|---|
| Chart lines, bars and the radar stayed empty, because a refresh restarted their animation | looking at screenshots |
| The radar chart scaled itself and exaggerated small differences | looking at screenshots |
| The logo was not painted on phones: its colours belonged to a hidden copy | looking at screenshots |
| Dialogs put the focus on Close, and lost it when they closed | keyboard test |
| Three screens were wider than a phone | size test |
| Focusable elements inside hidden charts, a menu whose name differed from its text, small touch targets, a link without underline | axe-core |
| A second file was ignored while the first one was still being checked | browser test that failed only sometimes |
| The name of a rejected file was kept for the next one | browser test |
| A new demo project opened while it was still being filled | browser test |
| Keywords were coloured inside ordinary sentences | looking at screenshots |
| On a phone, the bars with 95% intervals had no width left | looking at screenshots, 29 December |
| Two runs of different models shared no steps, because the model name is part of the step name | looking at screenshots, 29 December |
| The page selector of the lab ran under the search and notification buttons | looking at screenshots, 29 December |
| Tasks in the list of traces pushed the last columns out of view | looking at screenshots, 29 December |

## Not checked

- Safari, Firefox and real phones
- A screen reader with a person. Automatic rules find only part of all problems.
- High contrast mode and 200% zoom
- Translation: the interface is in English only
