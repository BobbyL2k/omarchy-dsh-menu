# 001 — Overview

## Purpose

Give an Omarchy desktop user one place — the Quickshell **Go** menu
(`Win + Space`) and a matching terminal command — to start, stop, watch, and
open a local DeepSeek Harness (DSH) web service plus any number of SSH tunnels
to remote DSH instances, each opening in its own labelled Chromium app window.

## Actors

| Actor | Role |
| --- | --- |
| Desktop user | Installs, configures, clicks the menu, pastes login tokens |
| Local DSH service | `dsh web` run by user systemd on this machine |
| Remote DSH instance | `dsh web` on another host, reached through an SSH tunnel |
| Omarchy shell | Renders menu rows and runs their shell `action` strings |
| DSH itself | Owns authentication: prints a per-process login URL containing a token |

## In scope

- OVL-001 ✅ Generate and keep in sync: menu rows, user systemd units, a
  shared config, a browser label extension, and two helper commands
  (`dsh-control`, `dsh-webapp`) from one JSON config file.
- OVL-002 ✅ Manage only local artifacts. Never install, start, stop, or
  update DSH on a remote host; never touch unrelated menu entries, units, or
  browser profiles.
- OVL-003 ✅ Standard library only (Python 3.9+), no build step, no vendored
  dependencies, no root.

## Out of scope

- OVL-010 ⛔ Managing DSH conversations, model/provider credentials, or npm
  package pinning/rollback.
- OVL-011 ⛔ Non-loopback exposure of DSH (everything binds `127.0.0.1`).
- OVL-012 ⛔ Any prompt/UI owned by the Omarchy shell. The shell's menu JSONC
  has no text-input primitive, so this project must supply its own prompt when
  it needs one (see D-004).

## Terminology

- **target** — one connection end users act on: `local`, or a remote ID.
- **unit** — the user systemd service backing a target
  (`dsh-local.service`, `dsh-tunnel-<ID>.service`).
- **local port** — the loopback port this machine listens on for a target
  (`local.port`, `remotes.<ID>.local_port`). The tunnel's local end.
- **remote port** — the port DSH listens on as `localhost` on the remote host.
- **login token** — the secret in the `?token=` query of the login URL DSH
  prints at startup. Fresh per DSH process, so it goes stale on every restart
  of that DSH.
- **dedicated profile** — `~/.local/share/dsh-webapps`, the Chromium profile
  all DSH app windows share.
