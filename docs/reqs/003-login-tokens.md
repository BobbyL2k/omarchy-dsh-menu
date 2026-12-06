# 003 — Login tokens for remote targets

New work, agreed with the user on 2026-12-06. Settles the gap noted in
002-targets-menu-and-controls.md → UI-003.

## Problem

DSH authenticates its web UI with a token that it prints in a login URL once,
at process start (`dsh web: http://127.0.0.1:3080/?token=<43 chars>`). A tunnel
this menu manages is up and forwarding, but the dedicated browser profile has no
auth cookie for it, so **Open webapp** lands on
`401 Unauthorized — dsh web authentication required`. Today the only way in is
by hand in a terminal (`dsh-webapp umbelle 'TOKEN'`).

The URL a user copies came from the *remote* machine, so its host and port
describe the remote listener (often `127.0.0.1:3080`), which will not match this
machine's tunnel port (e.g. `3082`). **The port in a pasted URL must therefore be
treated as irrelevant noise; only the token is meaningful.** Two paste forms
must both work:

```
HUvhKfO0jM2VWHrihQAYuORmrg5K57H7AaPUEJvtreI
http://127.0.0.1:3080/?token=HUvhKfO0jM2VWHrihQAYuORmrg5K57H7AaPUEJvtreI
```

A token is per DSH process, so it goes stale whenever that DSH restarts:
re-entry must be a one-row menu operation, not a reconfiguration.

## Requirements

### AUTH-001 ✅ One menu row per remote target to supply a token

Each remote submenu gets **Enter login token**, invoking the target's `login`
control. The `local` target gets no such row (AUTH-006).

*Acceptance:* generated menu contains `dsh.<remote>.login` with an `action`
pointing at that target's `login`, for every configured remote and no others.

### AUTH-002 ✅ `dsh-control TARGET login` takes a token and opens an authenticated window

1. Refuses `local` with a message that says local needs no token.
2. Brings the target's tunnel up first (same readiness wait as **Start**), so a
   login attempt can never be spent against a dead tunnel.
3. Prompts for the secret (AUTH-004), cancels cleanly.
4. Reduces whatever was entered to a bare token (AUTH-003).
5. Validates it with one loopback request to the target before showing any
   window (AUTH-005a); a rejected token notifies and opens nothing.
6. Opens the app window authenticated as the target's own local origin
   (AUTH-005).
7. Reports success/failure by notification, with no token in any message
   (SEC-003).

*Acceptance:* mocked-prompt tests cover cancel, empty, valid bare token, and
pasted full URL; every path that does not produce a token launches nothing.

### AUTH-003 ✅ Any accepted form is reduced to a bare token

Accepted input, in both `dsh-control … login` and `dsh-webapp`:

- a bare token (no scheme, no `=`) — used as typed, minus surrounding
  whitespace;
- a URL of any port/host that carries a `token` query parameter — the parameter
  value becomes the token, and the URL's **scheme, host, and port are discarded**.

A URL with no `token` parameter is only usable when it already points at the
target's own `localhost`/`127.0.0.1` listener — the pre-existing UI-003 rule,
which must not regress. Reject: empty or whitespace-only, control characters,
embedded whitespace, non-`http` schemes, non-loopback hosts, and userinfo.

*Acceptance:* table-driven tests prove the same token reaches the browser from
both paste forms; that the launched browser URL's port is always the *target's
configured local* port whatever port was typed; and that a URL with no token
pointing at some other origin (e.g. `http://example.com:4082/`) is still refused.

### AUTH-004 ✅ The prompt is secret and needs no terminal

Menu actions run detached with no controlling terminal, so the prompt is a
graphical secret entry dialog (`zenity --entry --hide-text`, see D-003).
`zenity` is a **soft** dependency: it must not join the installer's hard
dependency list. When `zenity` cannot be used (absent, or no graphical session)
`dsh-control … login` falls back to a hidden terminal read when its stdin is a
terminal, and otherwise fails with a message naming both remedies.

*Acceptance:* with `zenity` unavailable and stdin not a tty, `login` exits with
an actionable message and launches nothing.

### AUTH-005 ✅ Login happens on the origin the window is later opened from

The authenticated window is opened at `http://localhost:<target's local port>/`
with the token in the query — the same origin **Open webapp** uses for a remote,
so the cookie DSH sets is actually sent on later opens. The browser session, not
this project, carries the login afterwards.

### AUTH-005a ✅ A wrong token is reported instead of opening an error page

Verified against a live DSH on 2026-12-06: `GET http://127.0.0.1:3080/?token=<valid>`
answers `303 See Other` with a `Set-Cookie` named `dsh-auth-<origin>`; an
invalid or absent token answers `401 text/plain`. So the control may make that
one loopback request itself and learn whether the token was accepted before a
window is opened.

- A `303`/redirect → report success.
- A `401` → notify that DSH rejected the token (typical cause: that DSH
  restarted and printed a new one), open no window.
- Any other answer, or a network error after the tunnel was confirmed up →
  notify a distinct "could not reach DSH" message, open no window.
- The response body is never echoed, logged, or notified.

Verified on 2026-12-06 that the token is **reusable**: three successive `GET`
requests with the same token each returned `303`, so the pre-check does not
consume the credential the window will then use.

The `Set-Cookie` name is `dsh-auth-<hash>` where the hash is stable per server
and **independent of the token** (one server issued the same cookie name across
three different tokens over several days), and the JWT carries an
`authority` claim of the host:port that DSH *bound to itself* (a tunneled
remote reports its own `127.0.0.1:<remote_port>`, not the local tunnel port).
See "Known and accepted" for the multi-target consequence.

*Acceptance:* with the HTTP probe stubbed, a 400/401 answer launches no browser
and notifies the rejection text; a 3xx answer launches exactly one. A 200 opens
nothing either (D-007: only a redirect is DSH's accepted-login answer).

### AUTH-006 ✅ Local keeps its journal route

`local` continues to get its login URL from the service journal (LOCAL-002); no
token prompt is offered or required there.

### TEST-002 ✅ Token handling is exercised end to end

Named scenarios (see DECISIONS D-004 for the settled call sites): both paste
forms; a pasted URL whose port belongs to another target (must still work); a
`?token=` value containing `%`, `+`, `/`, `=`; cancel/empty; non-loopback URL;
`javascript:` and other non-http input; and the negative assertions that a
rejected input launches no browser **and** emits no token in captured
stdout/stderr/notification text.

### SEC-003 ✅ The token never reaches a log or a message

No token in notifications, stderr, raised exception text, journal output this
project writes, or generated files. The only places it may appear are the
child process argv of the browser launcher and the browser profile — inherited,
already-documented behavior (UI-003).

*Acceptance:* a test asserts the token string is absent from every captured
notification/error payload from a failed login attempt.

### SEC-004 ✅ No token is persisted by this project

Nothing writes the token to `~/.config/dsh-menu`, `runtime.json`, menu JSONC,
units, or any other file. Re-authenticating after a remote DSH restart is an
intentional, deliberate re-entry (that is what AUTH-001 exists for).

## Known and accepted

- **Cookie isolation across targets.** Verified 2026-12-06: DSH names its auth
  cookie `dsh-auth-<hash>` from the `Host:` header it receives (requesting
  `localhost:3080` vs `127.0.0.1:3080` gives two different names), and Chromium
  cookies are not port-scoped, so the *host* is what separates them. Because
  every target opens at its **own distinct** loopback port under one host
  (`localhost`) and duplicate local ports are already rejected (INSTALL-004),
  and because the cookie name varies with that host:port, authenticating one
  target does not overwrite another's cookie in the shared profile. AUTH-005's
  fixed `localhost:<local port>` origin keeps this true. No extra work.
- A stale token (remote DSH restarted) now surfaces as a clear "DSH rejected
  the token" notification from AUTH-005a rather than a blank/auth-error window;
  the user reruns **Enter login token**.
- `login` opens a fresh window even if one is already open for that target.
