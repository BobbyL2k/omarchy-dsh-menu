# Open questions

| ID | Question | Blocks | Status |
| --- | --- | --- | --- |
| — | none open | — | — |

## Resolved

### Q-001 — What prompts for the token, since the menu has no text input?

Asked and answered 2026-12-06. Resolution: **zenity secret entry, terminal
fallback, soft dependency** → D-003. Options considered: a GTK entry
(installed here by `steam`, paste-friendly, not an Omarchy base package); a
terminal `read -s` window (zero new deps, heavy for one secret); reading the
clipboard (fast, opaque). Chosen first option with the second as fallback
because the first is the least surprising interaction and the second keeps the
feature reachable on an install that lacks the package.

### Q-002 — Should a token be remembered?

Asked and answered 2026-12-06. Resolution: **use once; the browser session
remembers** → D-002. The alternative (persist in a `0600 secrets.json`, re-append
`?token=` on every Open) survives a wiped profile but stores a plaintext secret
that is stale on every remote DSH restart, so it buys little durability for a
real cost.

### Q-003 — Which targets get the row?

Asked and answered 2026-12-06. Resolution: **remote targets only** → D-005.
