# 002 — Targets, menu, service controls, installer, browser identity

Backfilled from code (`install.py`, `dsh_config.py`, `dsh-control`,
`dsh-webapp`, `labels/`), README, and `test_install.py`. Statuses reflect what
the lead verified on 2026-12-06, not what a task file claims.

## Config model (`dsh_config.py`)

- INSTALL-001 ✅ One user-edited file, `~/.config/dsh-menu/config.json`,
  strict JSON. Unknown fields, duplicate keys, bad IDs, bad colors, and
  duplicate local ports are rejected *before* any file or service changes.
- INSTALL-002 ✅ `runtime.json` is the applied snapshot: editing the desired
  config alone never changes helper behavior until reinstall.
  Proof: `test_desired_edits_do_not_change_runtime_until_reinstall`.
- INSTALL-003 ✅ The legacy flat single-remote config migrates to
  `remotes.remote`, preserving host, ports, workdir, and npx.
- INSTALL-004 ✅ Target IDs are `[a-z][a-z0-9-]{0,47}`, `local` reserved.
  Local listener ports 1024–65535, remote ports 1–65535. Labels ≤ 80 chars,
  no control characters or square brackets.

## Menu (`install.py:menu_entries`)

- MENU-001 ✅ Root `dsh` row plus one submenu per target, each with **Open
  webapp**, **Start service**/**Start tunnel**, **Stop**, **Logs**, and
  **Enable/Disable at login** (the latter two hidden by `when`).
- MENU-002 ✅ **Update DSH** exists on `dsh.local` only.
  Proof: `test_update_entry_is_local_only`.
- MENU-003 ✅ Writing the menu preserves unrelated entries, comments, and
  strings; only `dsh`/`dsh.*` keys are managed. Proof:
  `test_jsonc_merge_preserves_unrelated_strings_and_comments`,
  `test_merge_empty_and_last_members`.
- MENU-004 ✅ Each row's `checked` mirrors `systemctl --user is-active`, so the
  checkmark reports process state, not remote health.
- MENU-005 ✅ Remote targets also get an **Enter login token** row. → AUTH-003
  (blocks nothing else; see 003-login-tokens.md).

## Service controls (`dsh-control`)

- LOCAL-001 ✅ `start` refuses to collide with a listener it does not own,
  waits for HTTP readiness (accepting 401 as "up but needs login"), and
  reports a distinct failure per cause.
- LOCAL-002 ✅ `open` for `local` reads the authenticated login URL out of the
  journal for the unit's current `InvocationID`; for a remote it opens the bare
  loopback URL.
- LOCAL-003 ✅ `status`, `logs`, `stop`, `enable`, `disable` act on exactly one
  target's unit. Proof: `test_stop_targets_only_the_named_remote`,
  `test_enable_disable_only_change_named_target_startup`.
- LOCAL-004 ✅ `update` is local-only, stops the service, refills the npx cache
  offline-safe, restarts on success, and restores the previous version on
  failure. Proof: `test_update_*`, `test_refresh_fetches_the_exact_service_package_spec`.
- TUN-001 ✅ One `dsh-tunnel-<ID>.service` per remote: `BatchMode`,
  `ExitOnForwardFailure`, bound to `127.0.0.1` only, and an `ExecStartPre` echo
  naming both ports so the Logs action is legible.
  Gaps found in review: none open.

## Installer (`install.py`)

- INSTALL-005 ✅ Idempotent: an unchanged reinstall writes nothing. Proof:
  `test_generation_is_portable_and_reinstallation_is_noop`.
- INSTALL-006 ✅ Removing a remote stops/disables/removes only its owned unit;
  ownership comes from `installed.json`, and an unmanaged unit with a colliding
  name is refused. Proof: `test_remove_one_remote_stops_only_its_service_and_keeps_backup`,
  `test_unmanaged_collision_is_rejected_without_stopping_services`.
- INSTALL-007 ✅ Every generated unit is validated with `systemd-analyze
  --user verify` before anything is written; changed-and-running units are
  restarted, stopped ones stay stopped, port swaps stop both before starting
  either. Proof: `test_port_swap_stops_both_before_starting_either`,
  `test_changed_running_remote_restarts_but_stopped_remote_stays_stopped`,
  `test_invalid_menu_is_rejected_before_any_write`.
- INSTALL-008 ✅ The local unit always sets `DSH_TELEMETRY_DISABLED=1`. Proof:
  `test_local_service_disables_dsh_telemetry`.

## Browser identity (`dsh-webapp`, `labels/`)

- UI-001 ✅ App windows run in a dedicated persistent Chromium profile with a
  generated port→label map, giving each target a colored header and a
  `[DSH · Label]` title prefix that survive navigation.
- UI-002 ✅ On first launch only DSH loopback auth cookies
  (`dsh-auth-*` on `localhost`/`127.0.0.1`) are imported from the default
  Chromium profile, plus the `os_crypt` metadata needed to read them.
- UI-003 ✅ `dsh-webapp` accepts a bare token or a full loopback URL, but only
  one whose port matches its target; everything else exits without launching.
  Proof: `test_webapp_token_uses_target_port_and_encodes_query_characters`,
  `test_webapp_rejects_invalid_inputs_without_launching`,
  `test_webapp_rejects_other_targets_url_and_accepts_its_own`.
  Gap found in review: a *full URL* keeps the copied port requirement, and
  nothing strips a `?token=` from it — see AUTH-002.

## Tests

- TEST-001 ✅ `python3 -m unittest`, `py_compile` on all four Python entry
  points, `node --check` on both label scripts. Baseline on 2026-12-06: 28
  tests OK, formatter/compiler silent.

## Secrets

- SEC-001 ✅ Failure text from `dsh-control` never includes subprocess command
  arguments, because a browser command line can carry a login token
  (`dsh-control:177-181`).
- SEC-002 ✅ The journal lookup for the local login URL is kept out of
  notifications and stdout.
