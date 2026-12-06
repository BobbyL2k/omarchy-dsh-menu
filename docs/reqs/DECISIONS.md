# Decisions

Append-only. Each row records what was settled, why, and what it implies.

## D-001 — A pasted URL contributes only its `token` parameter (2026-12-06)

The user copies the login URL from the remote machine, where host and port are
that machine's DSH listener (`127.0.0.1:3080`), which usually is not this
machine's tunnel port. Inferring a target from a pasted port is therefore wrong
by construction, and AUTH-003 says the input form may not be used to choose the
target either: it is already given by the menu row that asked for it.

**Implies:** `dsh-webapp` builds its own `http://localhost:<target port>/?token=…`
whenever input carries a `token` parameter, whatever URL it came from; the
existing "full URL must match the target port" rule survives only for the
no-token case (a plain URL, which is a navigation request, not a credential).

## D-002 — No token persistence (2026-12-06)

User choice. DSH mints a fresh token per process, so a persisted token is a
plaintext secret with a short, unpredictable lifetime; the dedicated Chromium
profile already carries the cookie session. Re-entry is cheap (one menu row).
Credit: user's stated preference for the least-durable option.

**Implies:** SEC-004, and no `secrets.json` anywhere in the config model.

## D-003 — `zenity --entry --hide-text` as the prompt, terminal fallback, soft dependency (2026-12-06)

Omarchy menu `action` strings run through `Quickshell.execDetached` →
`bash -lc`, i.e. no controlling terminal, so a `read` from stdin cannot work on
that path. `zenity` 4.2.2 is installed on this machine (pulled in by `steam`) but
is in neither `omarchy-base.packages` nor the hardware lists, so requiring it
would break clean installs.

**Implies:** AUTH-004's three-tier order — zenity when available, hidden
`termios`/`getpass` read when stdin is a tty, otherwise one actionable error
naming both remedies. The installer's hard dependency list stays unchanged;
`zenity` is checked at run time, not install time.

## D-004 — Login opens the target's own origin with the token in the query (2026-12-06)

The window must open at `http://localhost:<local port>/?token=…` — not the
no-token URL — so the browser lands authenticated and DSH's `Set-Cookie`
happens on the origin **Open webapp** will use later (UI-002 imports cookies for
`localhost`/`127.0.0.1`, so nothing needs to change there). Passing the token as
an argv element to `dsh-webapp` is already how the documented CLI works; we do
not invent a channel.

## D-005 — Remote targets only (2026-12-06)

User choice. `local` already reads its authenticated URL from the journal
(LOCAL-002), so a second route there would be dead weight in the menu.

**Implies:** `menu_entries` adds the row inside the existing remote branch, and
`dsh-control login` rejecting `local` is belt-and-braces, not the main gate.

## D-006 — No icon on the new row (2026-12-06)

Every sibling action row in a target submenu (**Open webapp**, **Start**,
**Stop**, **Logs**, **Update DSH**) carries no `icon`; only the `dsh` root row
does. `󰌆` (U+F0306, `key-variant`) renders in JetBrainsMono Nerd Font here, but
a lone icon among text-only rows reads as an inconsistency, not as a hint.

**Implies:** AUTH-001's row has `label` + `action` only.

## D-007 — Only a 3xx counts as token accepted (2026-12-06)

The AUTH-005a probe treats any `3xx` (DSH answers `303 See Other` +
`Set-Cookie`) as success. A `200` — which a future DSH could answer while
setting no cookie — and every `4xx`/`5xx` open no window; network failures get
the distinct "could not reach" text. Chosen as the safer reading during review:
opening a window on an ambiguous answer is exactly the blank-auth-error page
the requirement exists to prevent.

**Implies:** `login()` branches on `status // 100 == 3`; tests pin 303 → launch
and 200/401/500/URLError → no launch.

## D-008 — The token helper is deliberately duplicated, not shared (2026-12-06)

`dsh-control` and `dsh-webapp` each carry a small private reduction helper
(`_reduced_token` / `_reduced_login_url`) with the same AUTH-003 rules. They
install side by side into `~/.local/bin` with no package or shared import path,
and `dsh_config.py` is the only shared module by existing design (units +
runtime schema). A third shared module would widen the installed file set for
~30 lines of logic.

**Implies:** a rule change to token acceptance must be made in **both** files
and both comments cite AUTH-003 so the duplication is visible at the site. If
the logic ever grows a third consumer, extract a module then.


## D-009 — Transient remote services via `systemd-run`, config is local truth (2026-12-06)

User call, against the lead's initial instinct to mirror the local persistent
unit files. The launch command churns (git history: telemetry flag,
`--offline` added later), and there is no installer on the remote hosts — a
persistent unit there would silently keep whatever command line the day it was
written, and keeping it fresh needs a render/compare/rewrite/daemon-reload
loop we refused to build. A transient `systemd-run --user --collect` run,
with argv rendered fresh from local `config.json` at every Start, can never
go stale: "update the remote command" is edit-config + press Start.

**Implies:** SVC-002's start sequence (probe → linger → is-active short-
circuit → `systemctl --user stop` residue clear → fresh `systemd-run`);
`Restart=on-failure` + `RestartSec=5s` (explicit Stop stays stopped); no
remote unit files and no remote state this project owns; PATH/`npx` resolved
once via `bash -lc` so nvm/mise environments work in the non-interactive
service context; accepted costs — transient units vanish on remote reboot
(menu Start recreates) and `--collect` unloads dead units (journal keeps the
entries; `LoadState=not-found` is handled as residue).

## D-010 — Tunnel rows stay tunnel-scoped; service gets its own rows (2026-12-06)

User choice of "cascade Start, explicit service rows". **Start** on a managed
remote is the cascade (service then tunnel) because starting is additive.
**Stop** stops only the tunnel: a remote DSH may have other users, and one
accidental menu click must not kill their session. **Stop DSH service** and
**Service logs** are separate explicit rows (SVC-003). Enable/Disable at
login remain tunnel-scoped, consistent with the transient-service stance
(D-009): there is no enabled service on the remote to toggle.
