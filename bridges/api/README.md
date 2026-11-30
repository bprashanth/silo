# Silo API for clients (`bridges/api/`)

Runs `idli` for one person on the server, so a client such as the io desktop app needs nothing installed. The
contract is the `idli` command itself ([docs/clients.md](../../docs/clients.md)). How people and computers get in,
the container and the sync are in [docs/server.md](../../docs/server.md).

| File | What |
|---|---|
| `server.py` | pairing, `POST /v1/idli`, `/v1/sync`, `/v1/version`; `run_idli`, the per-call container (also used by Signal and the setup page) |
| `sync.py` | the saved-scope sync plan, its status and lock |
| `Dockerfile` | the `silo-core:<core/VERSION>` image |
| `test_api.py` | stub-core tests, plus `ContainerWall`, which runs the real image |

## Endpoints

```
POST /v1/pair/start   {"label": "Asha's laptop"}       -> {"pair_id", "code", "poll", "expires_at", "say"}
POST /v1/pair/claim   {"pair_id", "poll"}              -> 202 pending | 200 {"token", "google_email"} | 410
POST /v1/idli         {"args": ["list", "mail", ...]}  -> {"exit", "stdout", "stderr"}   (Authorization: Bearer)
POST /v1/sync                                          -> 202 {"state": "running", ...} | 400 {"state": "refused"}
GET  /v1/sync                                          -> {"state": never|running|done|failed|interrupted, ...}
GET  /v1/version                                       -> the image's `idli version -o json`
GET  /v1/health
```

Every verb but `sync` is allowed through `/v1/idli`. The log records method, path and status only, never bodies or
tokens.

## Run

```bash
docker build -f bridges/api/Dockerfile -t silo-core:$(cat core/VERSION) .   # after any core change
core/.venv/bin/python -m bridges.api.server --state ~/.local/share/silo-onboard --port 18771
core/.venv/bin/python -m unittest bridges.api.test_api bridges.onboard.test_onboard bridges.signal.test_bridge
```

- `--state` must be the multi-tester bridge's `IDLI_ONBOARD_STATE`.
- `--runner local` runs `core/idli` as a subprocess without the container: tests only.
- The model URLs (`IDLI_9B_URL` and so on) pass through from the service's environment. The judge is always the
  local 9B.
- On the DGX it is the user unit `silo-api.service`; see
  [deployment/alpha/signal.agent.md](../../deployment/alpha/signal.agent.md).
