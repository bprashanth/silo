# 2026-11-28: `idli version` and the client contract

## What the owner wanted
- **The core is silo:**
  - the `idli` command;
  - its two built-in interfaces, Signal and the terminal;
  - the models it relies on.
- **Everything else is a client,** starting with the Paseo desktop app in io.
- **A simple, clean way for a client to import a known version of the core.**

## What was done
- `idli version [-o json]` reports `{"core", "contract", "commit"}`. It needs no store, network or account.
- `core/VERSION` is `0.6.0`. `CONTRACT = 1` in `core/lib/idlicli.py`.
- `core/tests/test_version.py` was added.
- [docs/clients.md](../docs/clients.md) covers core vs client, the contract and when to bump it, and the import: a
  client pins a silo commit in a lock file, clones it to `~/idli-insights/core/<commit>`, checks `idli version`, and
  calls only `core/idli`. It also covers what the core does not do.
- [cli.agent.md](../docs/cli.agent.md) and [README.agent.md](../docs/README.agent.md) link to it.

## Observed
- **Core tests:** 37 passed.
- **The io desktop app** (`io/desktop/core.lock`) pins `d65db832c3a8`. On the DGX it cloned the pin from the local
  repo, built the venv, and answered `version`, `list mail --count` and an `ask` on a held-out store copy, through
  the 9B. The record is io `chronology/2026-11-28T1751-core-and-clients.md`.

## Open
- **Push:** `core-version` must be pushed before other machines can fetch the pin.
- **Masking in the core:** `privacy`/`privacy_engine` only serve `--mapper remote`. `docmask.py` is unused. Whether
  they leave the core is the owner's call.
