# Design system

The reference image sets the look: near-black background, a red planet glowing in the top right corner, a thin frame from red to gold, gold for actions, and one colour for each kind of figure. The new screens use the same parts, so none of them looks added later.

![Reference look, implemented](screenshots/01-overview.webp)

All values are in `frontend/src/app/globals.css`.

## Colour

| Token | Value | Use |
|---|---|---|
| void | `#050409` | Page |
| panel, raised | dark violet greys | Surfaces |
| line, line-strong | violet greys | Borders |
| ink, soft, mute | light greys | Text, second text, notes |
| gold | `#f7b52c` | Main action, chosen tab, passes over time |
| crimson | `#ff3b52` | Current page, failures, danger |
| mint | `#2fe08a` | Success |
| azure | `#38b0ff` | Information, objective checks |
| violet | `#b06bff` | Model opinions, approvals, synthetic data |
| ember, rose | `#ff8a2b`, `#ff5c9d` | High severity, second series |

Colour never carries meaning alone. Every state has a word, errors on the timeline are striped, and judges have a dashed badge.

## Type

Inter for text and JetBrains Mono for code, both served from the app. Figures use equal-width digits. Sizes: 25 px page title, 16 px panel title, 14 to 15 px text, 13 px notes, 12 px at the smallest.

## Space and shape

A 4 px grid. Panels have 20 px inside and 16 px between them. Corners: 9 px for fields, 13 px for panels.

## Motion

| Movement | Purpose |
|---|---|
| Planet turning, agents orbiting | Shows which agents exist, and which are running |
| Page and dialog rising in about a quarter of a second | Shows what is new |
| Pulsing dot | Something is running |
| Bars filling | Draws the eye to a change |

Charts are not animated, because a page that refreshes would restart the animation and hide its lines. With reduced motion, from the device or in **Settings, Appearance**, every animation is off. A browser test checks this.

## Sizes

| Width | Layout |
|---|---|
| up to 639 px | One column, menu behind a button, less important table columns hidden |
| 640 to 1023 px | Two columns where it helps |
| 1024 px and more | Side navigation |
| 1536 px and more | The Model Lab shows its own list of pages. Below that it is a menu. |

## Words

Plain and short. Buttons say what happens. A missing value is "n/a", never 0. An error says what went wrong and what to do. Synthetic results always say so.
