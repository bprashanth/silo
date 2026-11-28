# Handoff: branch `signal-desktop` (desktop pairing and the client API)

2026-11-28. **To review:** `git diff idli_talk..signal-desktop`. Nothing here is pushed or deployed. The live
Signal bots run from the main checkout on `idli_talk`, and were not touched.

## What changed

- **Core: one addition, no behaviour change.**
  - `idli version [-o json]`, `core/VERSION` (0.6.0), and `CONTRACT = 1` in `core/lib/idlicli.py`.
  - `core/tests/test_version.py`.
  - The rules are in [docs/clients.md](../docs/clients.md).
- **`bridges/onboard/store.py`: additive only.** It gains three tables: `device_pairings`, `devices` (the token is
  stored hashed) and `pair_failures`. Its new methods are:
  - `start_device_pairing`
  - `pair_device_from_signal`
  - `claim_device_pairing`
  - `tester_for_device`
  - `list_devices`
  - `revoke_devices`

  `disconnect_tester` now also revokes the tester's devices.
- **`bridges/signal/bridge.py`, in `handle_multi_turn` only:**
  - new commands `pair <code>` and `unpair`;
  - `status` adds "N paired computer(s)" when there are any.

  Every other command routes as before. Single-peer mode (`serve`, `direct_question`) and Note to Self are
  untouched.
- **New `bridges/api/`:**
  - `server.py`, the pairing and `POST /v1/idli` service;
  - `Dockerfile`, the `silo-core:<VERSION>` image;
  - `test_api.py`;
  - `README.md`, which has the design and the reasons for it.
- **Docs:**
  - [docs/clients.md](../docs/clients.md);
  - [signal.agent.md](../deployment/alpha/signal.agent.md), a new "Pair a computer" row plus the public-route item;
  - [bridges/signal/README.md](../bridges/signal/README.md);
  - [bridges/onboard/README.md](../bridges/onboard/README.md), step 6.

## What to check

1. **The existing flow is unchanged.**

   ```bash
   core/.venv/bin/python -m unittest bridges.onboard.test_onboard bridges.signal.test_bridge bridges.api.test_api
   ```

   It should report 21 tests OK. It runs from the repo root with core's venv, because the system `python3` has no
   duckdb, and on `idli_talk` it also fails for that reason alone. `test_existing_signal_commands_unchanged`
   covers:
   - `hi`;
   - a question that starts with "pairs";
   - questions still reaching `ask`.
2. **Container isolation.** `ContainerWall` needs Docker and the image:

   ```bash
   docker build -f bridges/api/Dockerfile -t silo-core:$(cat core/VERSION) .
   ```

   Check that tester B's `idli query` can't read tester A's canary file, and that the same query run with
   `--runner local` can.
3. **Pairing rules worth a second look:**
   - only `status = 'active'` testers can pair;
   - codes are unique among unclaimed pairings, last 10 minutes, and allow 5 failures per ACI per 10 minutes;
   - the token comes out once, and only with the poll secret.
4. **Core changes need a rebuilt image.** `silo-core:<VERSION>` bakes in `core/lib`. Bump `core/VERSION` when the
   behaviour changes, and bump `CONTRACT` only for incompatible changes to verbs, flags or JSON.

## Not done (the owner decides the order)

- **A public route on `silo.idli.cc`** for `/v1/pair/*`, `/v1/idli` and `/v1/version` (port 18771), next to
  `/setup/*`.
- **Running the bot in multi-tester mode** (`IDLI_ONBOARD_STATE`). Pairing doesn't exist in single-peer mode.
- **A live two-phone pass over real Signal.** Pairing was tested through `handle_multi_turn`, not over the Signal
  transport.
- **Signal turns in the same per-tester container.** `bridge.ask` still runs `core/idli` on the host.
- **A systemd unit for `bridges/api`**, once the route exists.

## Evidence

- Silo: [the chronology entry](../chronology/2026-11-28T1954-signal-desktop-pairing.md).
- io: `chronology/2026-11-28T1954-desktop-pairs-through-signal.md`.
