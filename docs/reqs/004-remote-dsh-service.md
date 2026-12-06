# 004 — Start DSH on remote targets (managed remote services)

New work, agreed with the user on 2026-12-06. Follows 003 (login tokens):
once this menu starts the remote DSH itself, it can also read that service's
fresh login token and skip the pasting entirely.

## Problem

Today every remote target requires the user to SSH in and start DSH by hand
(tmux + `npx --offline --yes @deepseek-ai/dsh web --host 127.0.0.1 --port
3080 --no-open` with `DSH_TELEMETRY_DISABLED=1`). This menu only tunnels to a
DSH someone already started; if it isn't running, Start/Show/Open all fail at
the connection layer with no help. The user wants the menu to manage that
launch too.

ChatGPT-proposed design was reviewed and adapted (D-009): **transient** user
services via `systemd-run --user`, deliberately not persistent unit files —
the launch command churns (see git history: telemetry flag, `--offline`), and
a transient run rendered from local `config.json` at every Start can never go
stale, so no render/compare/rewrite sync machinery is needed on remote hosts.

## Requirements

### SVC-001 ✅ Remotes opt into being managed via config

A remote may carry an optional `dsh_service` block in `config.json`
(see D-009 for shape: `command` argv list, `env` map, `workdir` or null).
A remote **with** the block is *managed*; one **without** behaves exactly as
today (002's rule "remote DSH updates on its own hosts" unchanged for them).
`normalize()` validates the block (list of strings; string→string env; workdir
string or null) and `targets()` exposes it per target. Default command when
the block is present but `command` omitted:
`npx --offline --yes @deepseek-ai/dsh web --host 127.0.0.1 --port
<remote's remote_port> --no-open` with `DSH_TELEMETRY_DISABLED=1` in env
(mirrors the local unit minus `WorkingDirectory`).

### SVC-002 ✅ `start` on a managed remote starts the service, then the tunnel

`dsh-control TARGET start` for a managed remote must, in order:
1. **Prerequisite probe** in one SSH round-trip (`ssh -o BatchMode=yes
   -o ConnectTimeout=10`): `npx` resolvable via `bash -lc` (login shell so
   nvm/mise PATHs resolve), user systemd reachable
   (`systemctl --user show-environment`), linger status
   (`loginctl show-user $(id -un) -p Linger`).
2. **Linger**: if disabled, attempt `loginctl enable-linger`; if that fails
   (polkit), fail with the exact command the user must run on the remote.
   Never sudo, never silent escalation.
3. **Idempotent service start**: if `systemctl --user is-active --quiet
   dsh-<id>.service` → done; else `systemctl --user stop dsh-<id>.service`
   (ignore result, clears failed residue) then `systemd-run --user
   --unit=dsh-<id> --collect --description="DeepSeek Harness (<label>)"
   --property=Restart=on-failure --property=RestartSec=5s
   --property=KillMode=control-group` with `--setenv` for the login-shell PATH
   and configured env, `--working-directory` only when configured, then the
   command argv (D-009). A second Start on a running service never spawns a
   duplicate.
4. **Tunnel**: then the existing tunnel start/readiness (002 TUN-) so one
   menu **Start** leaves both service and tunnel up, waiting on the local
   port as today.
The remote command string is assembled by quoting every argv element
(`shlex.quote`) before handing it to SSH; no unquoted interpolation (SEC-005).
SSH failures, missing prerequisites, and systemd failures produce distinct,
actionable messages (npx path missing → say what was probed).

### SVC-003 ✅ Explicit rows for service stop and service logs; Stop stays tunnel-only

Managed remote submenus add **Stop DSH service** (`systemctl --user stop
dsh-<id>.service` over SSH) and **Service logs** (terminal running
`ssh HOST journalctl --user -u dsh-<id>.service -n 100 --no-pager -f -o cat`).
Existing **Start**/**Stop**/**Logs** keep their tunnel meaning (Stop must never
kill a service others may be using — D-010). **Enable/Disable at login** stay
tunnel-scoped; the transient service is documented as not surviving a host
reboot until Start is pressed again (D-009 accepted cost).

### SVC-004 ✅ Open webapp auto-logins a managed remote from its journal

For a managed remote, `open` = ensure started (SVC-002 cascade), then attempt
token capture: `journalctl --user -u dsh-<id>.service -n 200 -o cat` over SSH,
last line matching `dsh web: …?token=…` (same scrape as LOCAL-002, remote
twin). Token found → launch `dsh-webapp TARGET <token>` (the 003 reduction
path). Not found (service started before this feature, journal rotated) →
fall back to today's plain `http://localhost:<port>/` open and let the
browser cookie work or 401 as today. **Enter login token** (003) stays for
unmanaged remotes and as the manual fallback.

### SEC-005 ✅ SSH command assembly is quote-safe and token-safe

All remote command strings are built by quoting every argument
(`shlex.quote`); nothing interpolated raw from config into a shell string.
Tokens read from the remote journal may appear in no notification, log line,
or stderr text (extends SEC-003 to the remote journal path). SSH exec calls
carry timeouts so a hung session cannot freeze the menu action.

Two quoting regimes, deliberately different (a live defect on 2026-12-06
came from confusing them): `_ssh` embeds its argv in a `bash -lc` line, so
the joined script IS wrapped in an outer `shlex.quote` (the remote re-parses
it); a direct `ssh -t` command argument is sent by ssh verbatim to the remote
shell, so it gets only the per-argument inner quoting and must reach ssh as
shell-plaintext — an outer quote there makes the remote see one giant
command name. Exit 255 (ssh's own failure code) is indistinguishable from a
remote command returning 255, which is safe because no argv this project
runs can produce 255.

### TEST-003 ✅ Remote service lifecycle is exercised against fakes

Named scenarios: probe parsing (npx path/linger/systemd lines), linger-off
tries enable then errors actionably, is-active short-circuit, stop-before-
systemd-run on failed residue, argv quote-safety (config value with spaces /
quotes / `$()` survives as data), Start order service→tunnel, token capture
found → webapp gets token, capture missing → plain open, unmanaged remote
paths byte-identical to today (regression), Stop touches only the tunnel.

## Non-goals

- No persistent unit files, no remote config sync (D-009).
- No version pinning/updates of remote DSH beyond what the user's command
  already does; no package management on remotes.
- No health/registration model beyond "port answers + token line present".
- No management of non-DSH services.

## Known and accepted

- Transient services do not survive a remote reboot; a menu Start recreates
  them with current config (that is D-009's whole point).
- `--offline` in the default command assumes the remote's npx cache holds
  the package (true on the user's hosts today); remotes without it override
  `dsh_service.command`.
- `systemd-run --collect` unloads the unit shortly after a crash-loop gives
  up; the next Start handles `LoadState=not-found` as just another residue
  case, and `journalctl -u` keeps showing this boot's entries.
