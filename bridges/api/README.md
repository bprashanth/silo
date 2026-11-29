# Silo API for clients (`bridges/api/`)

Lets a client such as the io desktop app run `idli` for one person without installing the core on their computer.
The contract is the `idli` command itself, and the API only carries it ([docs/clients.md](../../docs/clients.md)).

## How a computer pairs

This builds on the multi-tester Signal flow in [bridges/onboard](../onboard/README.md). Nothing there changes for
someone who never pairs a computer.

1. **The person sets up their workspace on Signal** as today: `hi` or `invite <code>`, then the setup page, then
   `confirm <code>`.
2. **The app calls `POST /v1/pair/start`.** It gets a 6-digit code and a poll secret, and shows: "Send
   `pair 482913` to Idli on Signal." The code lasts 10 minutes.
3. **The person sends `pair 482913` to the bot.** `handle_multi_turn` checks that the sender's workspace is
   active, then binds the waiting computer to that tester (`OnboardStore.pair_device_from_signal`). Five wrong codes
   in 10 minutes block that Signal account for 10 minutes.
4. **The app polls `POST /v1/pair/claim` with the poll secret** and receives a device token once. The store
   keeps only its SHA-256. Someone who saw the code but doesn't hold the poll secret can't take the token.
5. **Every `POST /v1/idli` carries `Authorization: Bearer <token>`.** The server maps token → tester → that
   tester's sandbox, and never uses a user ID from the request.

**Revoking:** `unpair` on Signal revokes every computer paired with that workspace. `disconnect` revokes them too,
and deletes the data. `status` shows how many computers are paired.

## How a call runs: one container per call, per tester

`--runner docker`, the default, runs `silo-core:<core/VERSION>` with `--rm`. The container:
- mounts **only that tester's sandbox** at `/sandbox`;
- runs read-only otherwise, with a `/tmp` tmpfs;
- drops all capabilities, with `no-new-privileges`;
- runs as the service's uid, with 256 pids and 4 GB;
- uses `--network host`, so the loopback model services (9B, embeddings, reranker) work as they do for the bridge.

**Why containers:** `idli query` runs SQL a model may write, and DuckDB can read files. In a shared process, one
tester could read another's sandbox. `test_api.ContainerWall` plants a canary in tester A's folder and checks
three things:
- A reads it;
- B can't, in its container;
- the same query **does** read it with `--runner local`.

`--runner local` is for tests and a single-owner machine only.

**Sync:** `POST /v1/sync` starts the sync of the scope the person picked on the setup page (Gmail, Calendar, all of
Drive or some folders), in their container; `GET /v1/sync` reports it. The same function runs from the setup page
and from `sync` on Signal ([docs/sandboxes.md](../../docs/sandboxes.md), [sync.py](sync.py)).

**Verbs:** a paired computer may run every verb except `sync` through `/v1/idli`. Syncing goes through `/v1/sync`, and the setup page picks the
scope. Each call sets:
- `IDLI_SANDBOX`;
- `IDLI_GOOGLE_ACCOUNT` (the tester's Google address);
- `IDLI_GOOGLE_CONFIG` and `HOME` inside the sandbox;
- `IDLI_CHIPS=0`.

The model URLs (`IDLI_9B_URL` and so on) pass through from the service's environment.

## Run

```bash
docker build -f bridges/api/Dockerfile -t silo-core:$(cat core/VERSION) .   # rebuild after any core change
core/.venv/bin/python -m bridges.api.server --state ~/.local/share/silo-onboard --port 18771
```

- **`--state`** must be the same folder as the multi-tester bridge's `IDLI_ONBOARD_STATE`.
- **On the DGX** it runs as the user unit `silo-api.service`, and `silo.idli.cc` reaches it through io's router
  (port 8185). Testers whose data was synced by hand are added with
  `python3 -m bridges.onboard.admin activate` ([handoff](../../handoff/signal-desktop.md#live-on-the-dgx)).
- **Endpoints:**
  - `GET /v1/health`
  - `GET /v1/version` (the image's `idli version`)
  - `POST /v1/pair/start`
  - `POST /v1/pair/claim`
  - `POST /v1/idli`
  - `POST /v1/sync`, `GET /v1/sync`
- **The log** records the method, path and status only. It never records request bodies or tokens.

## Not done yet

- **Public route.** The DGX router (io `muse_prefix_proxy.py`) has no route for `/v1/pair/*`, `/v1/idli` or
  `/v1/version`, and none for the onboarding page's `/setup/*`. The tunnel is managed from the Cloudflare
  dashboard, so its own rules weren't checked. On 2026-11-28 no onboarding server was running on the DGX. Behind
  `silo.idli.cc` both paths sit behind Cloudflare Access, so the desktop sends the team's Access token as well as
  its device token.
- **Multi-tester mode isn't live.** The live bot runs single-peer mode (`IDLI_SIGNAL_PEER_ACI`), which has no
  `pair` command. Pairing needs the bot in multi-tester mode (`IDLI_ONBOARD_STATE`).
- **Signal turns don't use the container yet.** The bridge's own `ask` still runs `core/idli` directly on the host.
  Moving it to the same runner closes the isolation gap that [signal.md](../../deployment/alpha/signal.md) lists.
