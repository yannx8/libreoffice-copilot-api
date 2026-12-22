# Design

The client is an editing desk: the document lies on the left as a sheet of paper, and the review work happens in the panel on the right. It is used on a laptop and shown on a classroom projector, so it is light only.

## Principles

- The document looks like a document. The sheet uses Liberation Serif, LibreOffice's default font.
- A proposal never looks like document text. Proposals live in the panel until they are applied.
- Approve and apply are two separate actions, because the brief asks for explicit approval.
- Removed text is red and struck through. Added text is green and underlined. Colour is never the only sign.

## Tokens

All values are CSS variables at the top of `frontend/src/styles.css`.

| Token | Use |
|---|---|
| `--desk`, `--panel`, `--paper` | Page, side panel and controls, document sheet |
| `--ink`, `--ink-soft`, `--line` | Text, secondary text, borders |
| `--accent` | Main action, current tab, selection. LibreOffice Writer's blue |
| `--added`, `--removed`, `--waiting` | Difference and status colours, each with a `-soft` background |
| `--calc`, `--impress` | Format badge of spreadsheets and presentations |
| `--space-1` to `--space-7` | 4, 8, 12, 16, 24, 32, 48 px |
| `--radius` | 6 px everywhere |

Interface text uses the system font at 15 px. Sizes: 13, 15, 18, 24 px.

## Layout

- Above 960 px: sheet and panel side by side, each with its own scroll.
- Below 960 px: one at a time. "Document" becomes the first tab, and a bar at the bottom shows how many paragraphs are selected.

## States

Every list has a loading, an empty and an error state. Errors name the problem and the next step. When a provider is down the document stays readable and manual editing still works.
