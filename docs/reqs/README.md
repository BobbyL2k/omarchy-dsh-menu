# Requirements — DSH Menu for Omarchy

Source of truth for *what* this project does. Code is truth for *how*.

The project existed before this base was written: `001` and `002` are a
backfill made on 2026-12-06 from the code, README, and the test suite (28
tests, run and green the same day). `003` is new work.

## Index

| Prefix | Area | File |
| --- | --- | --- |
| `OVL-` | purpose, actors, scope | [001-overview.md](001-overview.md) |
| `MENU-`, `TUN-`, `LOCAL-`, `INSTALL-`, `UI-` | targets, menu rows, service controls, installer, browser identity | [002-targets-menu-and-controls.md](002-targets-menu-and-controls.md) |
| `AUTH-` | DSH login tokens and browser authentication | [003-login-tokens.md](003-login-tokens.md) |
| `SVC-` | starting DSH on remote targets (managed services) | [004-remote-dsh-service.md](004-remote-dsh-service.md) |
| `TEST-`, `SEC-` | proof and secrecy obligations | each area file |

## Status legend

- ✅ implemented and **verified by the lead** (own gate run or code read)
- 🚧 in progress
- 📋 agreed, not started
- ❓ open question — see [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md)
- ⛔ explicitly out of scope

## Working agreement

- Requirements state what/why/acceptance. Design detail that a decision
  settled lives in [DECISIONS.md](DECISIONS.md), not here.
- Commits and dispatch briefs cite requirement IDs.
- A marker is only flipped by the lead, after reviewing the diff and re-running
  the gates. A checked box in `docs/tasks/*/todo.md` is a claim, not a fact.
