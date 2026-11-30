# 2026-11-28: the desktop app pairs through Signal; `idli` runs per tester in a container

Branch `signal-desktop` (from `core-version`). The review note is [handoff/signal-desktop.md](../handoff/signal-desktop.md).

## What the owner wanted
- **The question:** should the desktop app's chat call a server API, instead of installing the core on each
  computer? That would mean no installing the CLI and no Windows work. POC users are told this and give consent.
  Per-user containers.
- **Identity:** reuse the Signal onboarding identity, using the "send this code to Signal" flow rather than pasting
  a setup link.
- **Constraints:** don't break the Signal flow, test it, document the Signal changes, and leave a handoff for this
  repo's agents.

## Why these choices
- **Identity is the Signal ACI.** Onboarding already maps it to a `tester_id` and a private sandbox.
  - A pasted setup link would also have worked with no Signal change. But anyone holding a live link could have
    paired, so the owner chose a code sent from the Signal DM. That is the same proof `confirm <code>` uses.
- **One container per call, per tester,** rather than one shared process.
  - The main store's DuckDB connection can read files, and `idli query` runs SQL a model writes.
  - A canary test confirmed this: run on the host, tester B's query read tester A's file. In B's container it
    could not.
- **`sync` isn't offered to paired computers.** The core reads Google tokens from a shared config folder on the
  host. Syncing stays on the setup page, which picks the scope.

## Observed
- **Tests:**
  - `bridges.onboard.test_onboard`, `bridges.signal.test_bridge` and `bridges.api.test_api`: 21 OK, run with
    core's venv.
  - The first two also pass on `idli_talk` (14). With the system `python3` they fail there too, for lack of duckdb.
  - Core tests: 37 OK.
- **The image:** `silo-core:0.6.0` built in 9 s. `version` runs in 0.3 s.
- **End to end on the DGX:**
  - the io desktop's `core.py pair http://127.0.0.1:18779` showed `pair 186610`;
  - `handle_multi_turn(..., 'pair 186610')` replied "Paired DGX e2e…" and the app saved its token at 0600;
  - `desktop/idli ask` then ran in the tester's container against the 9B, on a copy of the 2026-11-21 held-out store
    (test account);
  - with the same setup, `list mail --count` took 0.5 s (190 mails) and `ask` 2.7 s (154, matching a local run);
  - `sync` was refused;
  - after `unpair` the app said "this computer isn't paired any more";
  - the API log held no tokens or bodies, and no `silo-core-*` containers were left over.

## Open
- **Infrastructure still to set up:**
  - a public route for the API next to `/setup/*`;
  - the bot running in multi-tester mode;
  - a live two-phone pass over real Signal;
  - Signal's own turns moved into the same container;
  - a systemd unit.
