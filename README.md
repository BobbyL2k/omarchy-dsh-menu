# DSH Menu for Omarchy

Desktop controls for [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness): manage a local DSH service and SSH tunnels to any number of remote instances, then open each connection in a named app window.

Each target gets **Open webapp**, **Start**, **Stop**, **Logs**, and login startup controls; remote targets also get **Enter login token**, the local target gets **Update DSH**, and remotes that opt in with a `dsh_service` config block get **Stop DSH service**, **Service logs**, and a **Start** that brings DSH itself up before the tunnel. Persistent colored headers and window-title prefixes identify the connection, including during navigation and session changes.

## Requirements

- Omarchy's Quickshell menu with JSONC extensions, `omarchy-menu`, `omarchy-launch-terminal`, and `uwsm-app`.
- Python 3.9 or newer; only the standard library is used.
- Node.js/npm (`node` and `npx`), Chromium, OpenSSH, user systemd, `systemd-analyze`, the journal, and `notify-send`.
- For remote targets: SSH key/agent authentication and DSH already running on each server.
- Optional: `zenity`, for the remote **Enter login token** dialog from the menu. The installer does not require it; without it, or without a graphical session, `dsh-control TARGET login` reads the token from a terminal instead.

The installer checks dependencies. DSH's own setup and model/provider credentials are separate. Dependencies are not vendored in this repository.

## Install

Clone or download the repository and open a terminal in its directory, inside your Omarchy desktop session. Run as your normal user; no `sudo` is needed.

For a fresh installation, copy the example config:

```bash
mkdir -p ~/.config/dsh-menu
cp config.example.json ~/.config/dsh-menu/config.json
```

Edit `~/.config/dsh-menu/config.json` to match your SSH aliases and ports. If already installed, edit the existing config instead of replacing it with the example.

Preview and install:

```bash
python3 install.py --dry-run
python3 install.py --prepare-dsh
```

`--prepare-dsh` downloads/prepares DSH through npm and requires network access. Later service starts use the npm cache in offline mode. Installation leaves new targets stopped and does not enable login autostart. Pass `--no-plugin` to skip the Omarchy shell bar plugin, or `--no-menu` to skip the Omarchy menu entries.

### Shell plugin (status bar widget & panel)

By default, `install.py` installs the `dsh-menu.panel` Omarchy shell plugin to `~/.config/omarchy/plugins/dsh-menu.panel/`. Add it to your bar once:

```bash
omarchy bar put dsh-menu.panel --section right
```

Left-click the bar icon (or run `omarchy-shell dsh-menu.panel toggle`) to open the live control panel: view running/stopped status per target, click any row to open its webapp, flip the toggle switch to start/stop services or tunnels, and expand a target (`Space` or chevron) for Logs, At Login, inline masked token login for remotes, or Local DSH updates. Right-clicking the bar icon quick-opens the active target; middle-clicking refreshes status.

### Omarchy menu

Open **Win + Space → DeepSeek Harness**, or run:

```bash
omarchy menu summon dsh
```

The example creates this menu:

```text
DeepSeek Harness
├── Local
├── Development
└── Research
```

Each submenu contains the same core controls; remote submenus add **Enter login token**, remotes with a `dsh_service` block add **Stop DSH service** and **Service logs**, and the Local submenu adds **Update DSH**. With no config file, the installer creates a local-only configuration. Installed files are independent copies, so the checkout can be moved afterward.

## Configuration

The only configuration file you edit is **`~/.config/dsh-menu/config.json`**. It is strict JSON: no comments or trailing commas. Use [config.example.json](config.example.json) as a starting point:

```json
{
  "version": 2,
  "local": {
    "label": "Local",
    "port": 3080,
    "workdir": "~/Projects"
  },
  "remotes": {
    "development": {
      "label": "Development",
      "ssh_host": "dev-server",
      "local_port": 3081,
      "remote_port": 3080,
      "color": "#99baff"
    },
    "research": {
      "label": "Research",
      "ssh_host": "research-server",
      "local_port": 3082,
      "remote_port": 3080,
      "color": "#dfb0ff"
    }
  }
}
```

### Local service

| Field | Default | Meaning |
| --- | --- | --- |
| `label` | `Local` | Menu, header, and window-title name |
| `port` | `3080` | Local DSH loopback port |
| `workdir` | `~/Projects` | DSH working directory, created if needed |

The local service is always present. Omitting `remotes`, or setting it to `{}`, gives a local-only menu.

The local unit always starts DSH with `DSH_TELEMETRY_DISABLED=1`, and the **Update DSH** action performs its package fetch with the same setting. This is fixed behavior, not a configuration field.

### Remote targets

The key under `remotes` is the target's **stable ID**. It is used in commands, menu IDs, and service names. Use lowercase letters, digits, and hyphens, starting with a letter; maximum length is 48 characters. `local` is reserved.

| Field | Required | Meaning |
| --- | --- | --- |
| `ssh_host` | Yes | SSH alias or `user@hostname` |
| `local_port` | Yes | Port on this computer for this target's tunnel |
| `remote_port` | No; defaults to `3080` | DSH port reached as `localhost` on the remote host |
| `label` | No; derived from the ID | Human-readable menu/header/window-title name |
| `color` | No; a stable default is chosen | Header accent as a six-digit hex color |

Every local listener needs a different port, including the local DSH service. All remote servers may use the same remote port. Local listener ports must be 1024–65535; remote ports may be 1–65535. Tunnels bind only to `127.0.0.1`.

Display names may contain spaces; use IDs in terminal commands. Keep IDs and local ports stable to preserve familiar service names and browser login endpoints. Labels must be at most 80 characters and cannot contain control characters or square brackets.

An optional top-level `npx` field selects an absolute npm launcher path, or a path beginning with `~/`. Otherwise the installer discovers a mise shim or `npx` on PATH. Omitting this field lets reinstall rediscover a changed Node installation path.

Duplicate keys, duplicate local ports, invalid IDs, invalid colors, and unknown fields are rejected before installation changes files or services.

#### Managed remotes: the optional `dsh_service` block

A remote may carry a `dsh_service` block, which lets **this menu** start and stop DSH on that host itself, instead of you SSHing in to launch it by hand:

```json
"research": {
  "label": "Research",
  "ssh_host": "research-server",
  "local_port": 3082,
  "remote_port": 3080,
  "dsh_service": {
    "command": ["npx", "--offline", "--yes", "@deepseek-ai/dsh", "web", "--host", "127.0.0.1", "--port", "3080", "--no-open"],
    "env": {"DSH_TELEMETRY_DISABLED": "1"},
    "workdir": "/home/you/dsh-work"
  }
}
```

That explicit form is exactly what the defaults do for you, so the block may also be as small as `{}` or carry only the fields you want to change:

| Field | Required | Default | Meaning |
| --- | --- | --- | --- |
| `command` | No | `npx --offline --yes @deepseek-ai/dsh web --host 127.0.0.1 --port <remote_port> --no-open` | The DSH launch command as an argv list, run on the remote |
| `env` | No | `{"DSH_TELEMETRY_DISABLED": "1"}` with the default command; `{}` with your own `command` | Extra environment variables for the service |
| `workdir` | No | none (the remote user's home) | Absolute working directory on the remote host |

A remote **with** the block is *managed*: its submenu gains **Stop DSH service** and **Service logs**, its **Start** starts the DSH service first and then the tunnel, and **Open webapp** reads the fresh login token from the service's own journal and logs the window in automatically. A remote **without** the block behaves exactly as before — you keep running DSH there yourself. Managed remotes additionally need lingering enabled on the remote host so the service survives logout: `loginctl enable-linger $(whoami)` (the control attempts this itself; on a locked-down host it may take that one manual run).

Why transient: the menu starts DSH on managed remotes as a *transient* systemd user service (`systemd-run --user`) rendered fresh from your local config at every Start — no unit files or sync machinery live on the remote, so editing the config and pressing Start is the entire "update the remote command" workflow. The accepted cost: transient services do not survive a remote reboot; the next menu Start recreates the service from current config. Restarting because DSH itself crashed is handled by the service itself (on-failure, every 5 seconds).

#### Remote host prerequisites (managed remotes)

Before using a remote with `dsh_service`, make sure the remote host satisfies these checks:

1. **Key-based SSH and user systemd:** `ssh -o BatchMode=yes YOUR_ALIAS 'systemctl --user is-system-running'` succeeds without prompts (`running` or `degraded`) and `systemd-run` is available.
2. **`npx` available in a non-interactive `bash` login shell:** `dsh-control` probes `npx` and captures `PATH` via `bash -lc` on the remote. Verify with:

   ```bash
   ssh YOUR_ALIAS 'bash -lc "command -v npx"'
   ```

   If your remote uses `zsh` or activates `mise`/`nvm`/`fnm` only in `~/.zshrc` or `~/.bashrc` (which exits early for non-interactive shells on Debian/Ubuntu), `bash -lc` will not see `npx`. Expose the shims or Node `bin` directory in `~/.profile` (or `~/.bash_profile` if that exists), for example for `mise`:

   ```sh
   if [ -d "$HOME/.local/share/mise/shims" ]; then
       PATH="$HOME/.local/share/mise/shims:$PATH"
   fi
   ```

3. **Cached DSH package (default offline command):** run `npx --yes @deepseek-ai/dsh web --help` once on the remote so the npm cache is populated before `--offline` starts use it.
4. **User lingering enabled:** lingering (`loginctl enable-linger $(whoami)`) keeps the remote user's systemd manager alive when no SSH sessions are open, so the transient `dsh-<ID>.service` survives SSH logout and tunnel stops. `dsh-control` attempts to enable linger automatically; if polkit refuses over non-interactive SSH, run `loginctl enable-linger $(whoami)` once on the remote in a terminal.

### SSH setup

Configure each alias in `~/.ssh/config`, for example:

```sshconfig
Host dev-server
    HostName your-development-server-address
    User your-remote-username

Host research-server
    HostName your-research-server-address
    User your-remote-username
```

Run `ssh dev-server` and `ssh research-server` in a terminal to establish trust and verify authentication. Managed tunnels use noninteractive SSH; password or host-key prompts must be resolved in a terminal. SSH options such as keys and jump hosts belong in your SSH config.

DSH Menu does not install software on the remote hosts. Without a `dsh_service` block it manages only the local tunnels to them; with one, it starts and stops the DSH service itself over SSH using your key authentication.

## Reinstall and apply changes

After editing the config, run this from the checkout:

```bash
python3 install.py
```

That is the entire synchronization workflow. There are no add/remove commands or service files to maintain manually.

| Config change | What reinstall does |
| --- | --- |
| Add a remote | Creates its menu and service; leaves it stopped until opened |
| Change an SSH host or tunnel port | Replaces the unit and restarts it if it was running |
| Change local service settings | Restarts the local service if it was running |
| Change a label or color | Updates menu/header data without restarting a service |
| Remove a remote | Stops/disables its managed tunnel and removes its unit/menu/header mapping |
| Rename a target ID | Treats it as removing the old target and adding a new one |
| Change nothing | Leaves files and services untouched |

Removing a remote closes its tunnel; remote DSH and its jobs continue running. Restarting the local DSH service stops its child processes, so apply local service changes between local jobs.

Changed files and removed unit files receive timestamped backups. Unrelated menu entries, comments, and service files are preserved. All affected running units stop before any restart, so swapping local ports between targets works.

The helpers use a generated applied snapshot, `runtime.json`. Editing the desired config alone does not change their behavior; reinstall applies it. Do not edit the generated snapshot or ownership state directly.

Chromium caches the header extension. After changing labels, colors, or ports, close all dedicated DSH windows and reopen them to load the updated mapping. Ordinary browser windows can stay open. Removing a target does not forcibly close its browser window.

For source updates:

```bash
git pull
python3 install.py
```

To import a config from another location:

```bash
python3 install.py --config /path/to/settings.json
```

It is saved to the standard config location; later reinstalls need no flag. `--dry-run` previews changes without writing or stopping services. `--prepare-dsh` can be used again if the npm cache was cleared.

### Existing single-remote installations

The old flat config format is migrated automatically on reinstall. Its SSH host, ports, working directory, and npm launcher are preserved. The previous remote becomes the target ID `remote`; you can then edit the generated `remotes` object to add others.

An earlier managed tunnel unit is adopted from the existing app menu, backed up, and replaced if necessary. Its running/stopped state is preserved during the single-remote migration. Ordinary target-ID changes after migration leave the newly named target stopped until opened.

## Usage

| Action | Local | Any remote |
| --- | --- | --- |
| Open webapp | Starts local DSH if needed and opens its authenticated app window | Starts that target's tunnel if needed, waits for HTTP readiness, and opens its app window; on a managed remote, starts service and tunnel and logs in automatically from the service journal |
| Start | Starts local DSH | Starts only that target's tunnel; on a managed remote, starts the DSH service first, then the tunnel |
| Stop | Stops local DSH and its child processes | Stops only that target's tunnel — never the remote DSH service |
| Logs | Opens local DSH logs | Opens that target's SSH tunnel logs |
| Enter login token (remote only) | Not offered; the local login URL comes from the service journal | Starts the tunnel if needed, asks for the DSH login token in a secret entry dialog, verifies it against the target, and opens the authenticated app window |
| Stop DSH service (managed remote only) | Not offered | Stops that target's DSH service over SSH (`systemctl --user stop`), leaving the tunnel alone |
| Service logs (managed remote only) | Not offered | Opens a terminal following the DSH service's journal on the remote host |
| Update DSH (local only) | Stops the service, fetches the newest DSH into the npm cache, and restarts; notifies the old → new version | Not offered; remote DSH updates on its own host (a managed remote refreshes its launch command from config on the next Start) |
| Enable/Disable at login | Controls local service autostart | Controls tunnel autostart; the transient remote DSH service has no enable toggle (it is recreated by Start) |

A checkmark means the service or tunnel process is active, not that the remote server is continuously health-checked. Closing an app window leaves its service/tunnel running. Enable/Disable at login affects future logins without starting or stopping the current session. New targets are disabled by default.

Headers reserve 32 pixels above DSH controls. Window titles also receive a prefix such as `[DSH · Research]`. Target names persist across page reloads and session changes.

### Terminal controls

Press **Win + Enter** if the menu is unavailable. Use the configured target ID:

```bash
dsh-control local open
dsh-control development start
dsh-control research open
dsh-control research login
dsh-control research status
dsh-control research logs
dsh-control research stop
dsh-control research stop-service
dsh-control research service-logs
dsh-control research enable
dsh-control research disable
dsh-control local update
```

Supported actions are `open`, `start`, `stop`, `login`, `status`, `logs`, `stop-service`, `service-logs`, `enable`, `disable`, and — for the local target only — `update`. `login` applies to remote targets only; it prompts for the token in a `zenity` dialog when one is available and otherwise reads it from the terminal. `stop-service` and `service-logs` apply to managed remotes only. Running a command without valid arguments prints the available target IDs. Press **Ctrl + C** to stop watching logs. Logs can contain private DSH login URLs.

### Updating local DSH

**Update DSH** in the Local submenu refreshes the npm-cached package the offline service starts from, using the same unversioned `@deepseek-ai/dsh` spec the service launches with. The local service is stopped while the fetch runs (up to 10 minutes), then restarted when it succeeds. If the version is unchanged, you are notified that DSH is already up to date; if the fetch fails, the service is restarted on its previous version. The action affects only this computer — remote instances keep being updated on their own hosts. The package is unpinned, so there is no rollback to a previous version.

### Browser authentication

The local Open action retrieves its DSH login URL from the service journal. All target windows share a dedicated Chromium profile, separate from ordinary browsing.

On first launch, existing DSH login cookies for `localhost` and `127.0.0.1` are imported from Chromium's default profile. Other sites' cookies and browsing history are not imported. Remote targets may each require their own login.

For a remote, the normal route is its submenu's **Enter login token**: it starts the tunnel if needed, opens a secret entry dialog (install `zenity` for the menu route; from a terminal the prompt is a hidden read), checks the token against that target before opening anything, and then opens the authenticated window. A token is per DSH process, so after a remote DSH restarts, copy its newly printed login token and run the row again — nothing is stored between attempts.

A **managed** remote logs itself in: because the menu started that DSH, it can read the fresh login token straight from the service's own journal over SSH, so **Open webapp** opens the authenticated window with no pasting. If the token cannot be found — the service was started by hand before this feature, or its journal entries rotated away — the open falls back to the plain URL and you can still use **Enter login token** as the manual route. Tokens are never shown in a notification, terminal message, or error.

The terminal equivalent takes the token (or the full login URL) directly:

```bash
dsh-control research start
dsh-webapp research 'YOUR_REMOTE_DSH_LOGIN_TOKEN'
```

A pasted login URL may be copied verbatim from the remote machine, including its own host and port — for example `http://127.0.0.1:3080/?token=YOUR_REMOTE_DSH_LOGIN_TOKEN`. When the input carries a `token` parameter, only the token is used; its host, port, and scheme are discarded and the window opens at the target's configured local port. A full URL without a token must still match the target's local port and use `localhost` or `127.0.0.1`. Tokens and full URLs land on the same origin **Open webapp** uses, so the login cookie is reused by later opens.

Both forms use the same persistent browser profile. `dsh-webapp` does not start the service or tunnel; start it with `dsh-control TARGET start` first.

Use the configured target ID and local port. Login URLs are private; the menu and helpers never print a token in a notification or error. Later Open actions reuse the browser session. Reassigning a port to a different server may require authentication again.

## Installed files

| Path | Purpose |
| --- | --- |
| `~/.local/bin/dsh-control` | Target controls and readiness checks |
| `~/.local/bin/dsh-webapp` | Dedicated Chromium app launcher |
| `~/.local/bin/dsh_config.py` | Shared validation and target model |
| `~/.config/dsh-menu/config.json` | User-edited desired configuration |
| `~/.config/dsh-menu/runtime.json` | Validated, applied configuration |
| `~/.config/dsh-menu/installed.json` | Ownership record for managed units |
| `~/.config/systemd/user/dsh-local.service` | Local DSH service |
| `~/.config/systemd/user/dsh-tunnel-<ID>.service` | One tunnel per remote |
| `~/.config/omarchy/extensions/omarchy-menu.jsonc` | Shared menu; only `dsh` and `dsh.*` entries are managed |
| `~/.config/dsh-webapps/labels/` | Browser extension and generated port-to-label mapping |
| `~/.local/share/dsh-webapps/` | Dedicated browser profile and login state |

The installer validates every generated unit before synchronizing services. It edits no packaged Omarchy files or Hyprland configuration. SSH keys, credentials, npm cache, browser state, and DSH conversations remain outside the repository.

## Troubleshooting

- **Config rejected:** use strict JSON and check the field/target named in the error. Unknown fields often indicate a typo. The existing applied installation stays in use.
- **Port already in use:** stop any manually started process using it, or choose another port and reinstall. DSH Menu does not take over unrelated processes.
- **Remote connection fails:** try `ssh YOUR_ALIAS` in a terminal and resolve authentication or host-key issues.
- **Tunnel active but Open times out:** confirm remote DSH listens on the configured remote port. If you expect DSH Menu to start DSH on that host automatically, check that the remote has `"dsh_service": {}` in `~/.config/dsh-menu/config.json` and that you ran `python3 install.py` after editing it. Each tunnel start logs its local and remote ports; beyond that, tunnel logs contain SSH errors, not remote DSH logs.
- **Remote login required:** use that submenu's **Enter login token** with the login token DSH printed on that server, or `dsh-control TARGET login` in a terminal. On a managed remote, **Open webapp** finds the token on its own.
- **Managed remote Start says `npx` was not found:** `dsh-control` checks `bash -lc "command -v npx"` on the remote. If Node/npm comes from `mise`, `nvm`, or `zsh` init files, add its shims or `bin` directory to `~/.profile` (or `~/.bash_profile`) on the remote and re-test `ssh YOUR_ALIAS 'bash -lc "command -v npx"'`.
- **Managed remote Start refuses about lingering:** run `loginctl enable-linger $(whoami)` once on that host in a terminal, then Start again.
- **Local startup fails:** inspect Logs; restore the npm cache with `python3 install.py --prepare-dsh` if needed.
- **Repeated failures:** fix the cause, then use `systemctl --user reset-failed dsh-tunnel-<ID>.service` or `dsh-local.service` before retrying.
- **Menu unavailable:** use the terminal controls. If the desktop shell is unresponsive, run `omarchy restart shell`.
- **Wrong or missing headers:** open through DSH Menu and reopen the dedicated browser windows after configuration updates.

## Uninstall

Stop the local target and each configured remote with `dsh-control TARGET stop`. Remove the app's `dsh` and `dsh.*` entries from the shared menu, preserving unrelated entries. Remove the helpers/module, managed unit files listed in `installed.json`, and the `~/.config/dsh-menu/` and `~/.config/dsh-webapps/labels/` directories. Then run:

```bash
systemctl --user daemon-reload
```

The browser profile can be removed separately after closing its windows. Uninstalling DSH Menu does not remove DSH conversations, the npm package, SSH configuration, or credentials.

## Development

```bash
python3 -m unittest -v
python3 -m py_compile install.py dsh_config.py dsh-control dsh-webapp
node --check labels/labels.js
node --check labels/targets.js
```

Tests cover config validation, legacy migration, multiple targets, independent controls, applied-state isolation, JSONC preservation, service cleanup, active-only restart, port swaps, backups, and unchanged reinstalls.

## License

Released under the [MIT License](LICENSE).
