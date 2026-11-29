# One sandbox per person: from a folder to a container

Agent-written, 2026-11-29. Related: [gateway.md](gateway.md) (how people and clients get in),
[clients.md](clients.md), [bridges/api](../bridges/api/README.md), [bridges/api/sync.py](../bridges/api/sync.py).

## The short version

**Each person's sandbox is a folder on the server.** It is keyed on their Signal account and lasts until they send
`disconnect`. **Containers are per call:** each question or sync starts a fresh container that mounts only that
folder, and the container is gone when the call ends. There is nothing to "get back to": the folder is the
persistent part, and every entry point (Signal, the setup page, a paired computer) finds it the same way.

```
Signal ACI ──> tester row (onboard.sqlite3) ──> <state>/testers/<tester_id>/   (0700, persistent)
                                                     │
                     each call: docker run --rm -v <that folder>:/sandbox silo-core:<VERSION> <idli args>
```

## The folder

`<state>` is `~/.local/share/silo-onboard` on the DGX (`IDLI_ONBOARD_STATE`).

```
<state>/testers/<tester_id>/
  store.duckdb                          the person's records: mail, events, files, chats (core's store)
  .google/google-tokens/<email>.json    their Google refresh token, in core's format (0600)
  .sync-status.json                     the last sync: never | running | done | failed | interrupted
  .sync.lock                            held while a sync runs (one at a time per person)
  .home/                                HOME inside the container
  profile.json                          role and intended use from the setup page
  log.jsonl                             core's own log
```

The Google **OAuth client** (a Web client) is *not* in any folder. It stays on the host
(`IDLI_GOOGLE_CLIENT_FILE`) and is mounted read-only into the container only for the length of a sync.

## The container

Built from [bridges/api/Dockerfile](../bridges/api/Dockerfile) as `silo-core:<core/VERSION>`: core's `lib/` and its
Python packages, nothing else. Each call runs with:
- only that person's folder mounted, at `/sandbox`;
- a read-only filesystem otherwise, `/tmp` in memory;
- all capabilities dropped, `no-new-privileges`, 256 processes, 4 GB;
- the service's own uid, so files in the folder stay owned by it;
- host networking, so the 9B, embeddings and reranker on loopback work, and Google is reachable for a sync.

**Starting one per call is cheap:** about 0.17 s on the DGX (0.25 s including core's start), against seconds
for the model's answer. So there is no warm container to keep or collect.

**Why a container at all:** `idli query` runs SQL that a model may write, and DuckDB can read any file the process
can. Without the wall one person's question could read another person's folder. `bridges/api/test_api.ContainerWall`
plants a canary to prove the wall holds, and that the same query without a container does read it.

## What fills the folder: sync

**A sync runs `core/idli sync …` in the person's container, with the scope they picked on the setup page.** The
scope is saved on their tester row; [sync.py](../bridges/api/sync.py) `plan()` turns it into calls:

| Picked on the setup page | Call |
|---|---|
| Gmail | `idli sync gmail` (the last 60 days) |
| Calendar | `idli sync gcalendar` |
| All of my Drive | `idli sync drive` |
| Some folders | `idli sync drive --in "My Drive/Projects" --in …` |

There is **one sync function and three ways to start it**. All three run the same plan, in the same container, and
write the same status file:

Each sync runs Google's steps (Gmail, Calendar, Drive) once Google is connected, and WhatsApp's once it is linked
and chats are picked; either alone is fine.

| Started from | How | Who |
|---|---|---|
| The setup page | "Sync selected items" (step 3) | the person, after Google sign-in or a scope change |
| Signal | send `/sync`; `/status` shows how the last one went | the person |
| A paired client | `POST /v1/sync` (202, starts it), `GET /v1/sync` (the status) | e.g. `desktop/idli sync` in io |

**How a person comes to sync.** Signal has no menus or buttons for bots, so commands start with `/` and `/help`
lists them. People needn't remember `/sync` either: when an answer on Signal uses Google data over a day old (or
never synced, or after a failed sync), it ends with "Reply /sync to update it", at most once every 12 hours
(`<sbx>/.sync-hint`). Scheduled syncs are next ([todos/signal-gateway.md](../todos/signal-gateway.md)).

A client can't choose the scope: raw `idli sync …` through `POST /v1/idli` is refused. What to sync is the
person's choice on the setup page, and a client only says "sync now".

The status a client reads back:

```json
{"state": "done", "started_at": "…", "finished_at": "…",
 "steps": ["sync gmail", "sync drive"],
 "done": [{"step": "sync gmail", "exit": 0, "said": "Synced a@example.org. mail: 195 new."}, …]}
```

`interrupted` means the process running it went away part way; starting it again carries on (core skips what it
already has).

## WhatsApp: a second container, only when needed

WhatsApp gives messages only to a linked device that connects, so each person who links WhatsApp gets their own
read-only linked device ([bridges/whatsapp](../bridges/whatsapp/README.md), image `silo-wa-sync:<VERSION>`). It
**doesn't stay running**:

| When | Mode | What it does |
|---|---|---|
| The person links on the setup page | linking | shows a QR code or phone code; exits 45 s after history stops arriving, or after 15 minutes |
| Before the WhatsApp step of every sync | `--once` | connects, takes what WhatsApp queued while it was off, saves `snapshot.json`, exits (about 5 s) |
| `/disconnect` | `--logout` | unlinks the device; then its folder is deleted |

```
<state>/wa/<tester_id>/whatsmeow.db     the linked-device keys: only this container mounts this folder
<state>/wa/<tester_id>/snapshot.json    the last 14 days, groups and one-to-one chats
<state>/wa/<tester_id>/groups.json      groups only; the one WhatsApp file mounted (read-only) into a sync
```

**Groups only.** The setup page lists only WhatsApp groups, and the core container gets `groups.json`, a copy of
the snapshot with one-to-one chats removed, so a person's DMs never reach idli. The WhatsApp step is
`idli sync whatsapp --from-snapshot /run/idli/whatsapp-snapshot.json --in <group> …` for the groups picked. **The keys are never in the core container,** where model-written SQL runs
(`ContainerWall.test_whatsapp_sync_sees_the_snapshot_never_the_keys`). WhatsApp holds messages for an offline device
only for a while, so a sync at least weekly keeps nothing from being missed. There's no send path in the code.

## What reads the folder: questions

| From | Call | Runs |
|---|---|---|
| A paired client | `POST /v1/idli {"args": ["ask", "…"]}` | in the person's container |
| Signal | a plain message | `core/idli ask` on the host, with `IDLI_SANDBOX` set to the folder (not yet in a container) |

## Local sandboxes are the person's own business

The `idli` CLI on someone's own computer (`core/idli`, or io's desktop app in local mode) keeps its own sandbox under
`~/idli-insights`. Those syncs are **user-managed**: the person runs `idli sync` themselves, with Idli's Desktop
OAuth client. `idli sync whatsapp` works the same way as the server, on demand: the first time it starts the
WhatsApp container in linking mode and prints the page with the QR code (`--phone <number>` for an 8-digit code
instead), and afterwards it fetches with `--once`. Keys stay in `~/idli-insights/whatsapp` (`IDLI_WHATSAPP_STATE`),
outside the sandbox ([core/lib/whatsapp_local.py](../core/lib/whatsapp_local.py)). A team checkout's `./setup.sh` uses the
same code (`bridges/whatsapp/start.sh`, keys in `<repo>/.silo/wa`): `--whatsapp` links, a plain re-run fetches what's new
if linked and lists the groups. Setup never syncs into idli itself; the old always-on `silo-wa-local` reader is
stopped on the next run and its link reused. Locally it keeps one-to-one
chats too; that computer is the person's own. Silo's server never reads, copies or syncs a local sandbox, and a server workspace never syncs from
one. A computer is either paired (and uses its server workspace) or local; `core.py unpair` switches back.

## Code map

| Piece | File |
|---|---|
| Testers, sessions, devices | [bridges/onboard/store.py](../bridges/onboard/store.py) |
| Setup page, Google sign-in, the real Drive folder list | [bridges/onboard/server.py](../bridges/onboard/server.py) |
| The sync plan, status and lock | [bridges/api/sync.py](../bridges/api/sync.py) |
| The container runner, `/v1/idli`, `/v1/sync` | [bridges/api/server.py](../bridges/api/server.py) |
| The WhatsApp container per person: link, fetch, forget | [bridges/whatsapp/workspace.py](../bridges/whatsapp/workspace.py), [main.go](../bridges/whatsapp/main.go) |
| Signal's `sync` and `status` | [bridges/signal/bridge.py](../bridges/signal/bridge.py) |
| Refreshing tokens with a Web client | core [lib/google_api.py](../core/lib/google_api.py) `client()` (`IDLI_GOOGLE_CLIENT_FILE`) |

## Not done yet

- Scheduled syncs, and plain words ("update my email") starting one.
- Signal's questions in the person's container.
