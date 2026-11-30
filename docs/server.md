# Silo on the server: Signal, the setup page and paired computers

Agent-written; merged on 2026-11-30 from the former `gateway.md`, `sandboxes.md` and `narrative/signal-gateway.md`.
Related: [clients.md](clients.md) (the `idli` contract), [bridges/api](../bridges/api/README.md) (run it),
[deployment/alpha/signal.agent.md](../deployment/alpha/signal.agent.md) (what is live on the DGX and how to undo it).

## The short version

- **A person's identity is their Signal account.** Silo has no passwords or accounts of its own. Signal's account
  ID (the ACI) can't be faked by the sender, so the workspace, the Google sign-in and every paired computer hang off it.
- **Cloudflare decides who may come in.** An email allow-list (Cloudflare Access) guards the setup page. The bot
  answers anyone (`IDLI_ONBOARD_INVITE_ONLY=0`), but a stranger can't open the link it sends.
- **One folder per person, one container per call.** The folder lasts until `/disconnect`. Every question and every
  sync, from Signal, the setup page or a paired computer, runs `core/idli` in a fresh container that mounts only
  that folder.
- **The person picks what to share; anyone of theirs can say "sync now".** The setup page saves the scope. The
  setup page, `/sync` on Signal and a client's `POST /v1/sync` all run the same plan.

## How a person gets in

```
Signal: "hi"  ──>  bot replies with a private setup link (60 minutes, bound to this Signal account)
Browser: open link  ──>  Cloudflare email gate  ──>  setup page
Setup page: Connect Google (PKCE, read-only scopes), link WhatsApp (optional), pick what to share  ──>  sync starts
Setup page shows `/confirm 482910`  ──>  Signal: "/confirm 482910"  ──>  workspace active
```

- **Binding.** `/confirm` must come from the Signal account the link was made for, so a forwarded link can't
  activate someone else's workspace.
- **Coming back.** Nobody logs in again. `/setup` gives a fresh link to change the scope; `/disconnect` deletes
  everything, unlinks WhatsApp and revokes paired computers.
- **Commands** start with `/` because Signal has no bot menus: `/help` lists them (`/status`, `/sync`, `/setup`,
  `/pair <code>`, `/unpair`, `/disconnect`). The bare words still work. An unknown `/word` never reaches the model;
  anything else is a question.
- **Google's consent screen** is a second check. The app is published but unverified: people click through a
  warning, and at most 100 Google accounts can ever grant it access.

## How a computer pairs

A client (the io desktop app, or any other) never sees a Google token. It gets a device token that the person
vouches for from Signal:

```
Client:  POST /v1/pair/start {"label": "Asha's laptop"}  ──>  {"pair_id", "code": "482913", "poll", "say"}
Client shows the server's `say`: "Send /pair 482913 to Idli on Signal."
Person on Signal: "/pair 482913"  ──>  bot checks the workspace is active and binds that computer
Client:  POST /v1/pair/claim {"pair_id", "poll"}  ──>  202 pending … 200 {"token": "idd_…", "google_email"}
Then every call:  Authorization: Bearer idd_…
```

- Only an **active** workspace can pair. Codes last 10 minutes; 5 wrong codes in 10 minutes block that Signal account
  for 10 minutes.
- The token is handed out **once**, and only to the holder of the `poll` secret, so someone who sees the code can't
  take it. The server keeps only its SHA-256.
- `/status` names the paired computers; `/unpair` revokes them all.
- From outside the DGX, calls go to `https://silo.idli.cc` with the Cloudflare Access service token
  (`CF-Access-Client-Id`, `CF-Access-Client-Secret`) as well as the device token. On the DGX,
  `http://127.0.0.1:8185` (io's router) needs no Access headers.

A new client needs five calls: `GET /v1/version` (check `contract`), `POST /v1/pair/start`, `POST /v1/pair/claim`,
`POST /v1/idli` and `POST`/`GET /v1/sync`. Raw `sync` through `/v1/idli` is refused: a client can say "sync now",
never what to sync.

**The reference client is `io/desktop`:**

| Step | In io |
|---|---|
| Pair | `python3 desktop/desktop/core.py pair https://silo.idli.cc --label laptop` (or `install-idli.py --pair URL`) |
| The token | `~/idli-insights/config/core-remote.json`, 0600, never printed |
| Access headers | `~/idli-insights/config/silo.json` |
| Every call | `desktop/idli ARGS` → `POST /v1/idli {"args": [...]}` |
| Sync | `desktop/idli sync` → `POST /v1/sync`, then polls `GET /v1/sync` |
| Revoked | a 401 tells the person to pair again |
| Back to a local core | `core.py unpair`, or `IDLI_CORE=/path/to/silo` for development |

## The folder

`<state>` is `IDLI_ONBOARD_STATE`, `~/.local/share/silo-onboard` on the DGX.

```
<state>/onboard.sqlite3                     testers, setup sessions, devices (token hashes), pairing attempts
<state>/testers/<tester_id>/                0700, one per Signal account, the only folder its container sees
  store.duckdb                              mail, events, files, chats
  .google/google-tokens/<email>.json        the Google refresh token, in core's format (0600)
  .sync-status.json, .sync.lock             the last sync (never|running|done|failed|interrupted); one at a time
  .sync-hint                                when the "reply /sync" line was last shown
  .home/, profile.json, log.jsonl           HOME in the container; role and use from the setup page; core's log
<state>/wa/<tester_id>/                     WhatsApp keys and snapshots, never mounted into the core container
```

The Google **OAuth client** (a Web client) is in no folder. It stays on the host (`IDLI_GOOGLE_CLIENT_FILE`) and is
mounted read-only into the container only while that person's sync runs.

## The container

`silo-core:<core/VERSION>`, built from [bridges/api/Dockerfile](../bridges/api/Dockerfile): core's `lib/` and its
packages, nothing else. Each call (`bridges/api/server.py` `run_idli`) runs with:
- only that person's folder, at `/sandbox`; the rest read-only, `/tmp` in memory;
- all capabilities dropped, `no-new-privileges`, 256 processes, 4 GB, the service's own uid;
- host networking, so the 9B, embeddings and reranker on loopback work and Google is reachable for a sync;
- `IDLI_JUDGE=nine_compressed` and `IDLI_CHIPS=0`: rows are judged by the local 9B, never hosted Clef, and no
  OpenRouter key is in the container.

**Why:** the 9B writes some of the SQL (`idli query`, `view`, `--where`), and DuckDB can read files. There are two
walls. The core turns DuckDB's file access off on every store connection (`lib/recstore.connect`), and the
container doesn't have anyone else's folder anyway. `bridges/api/test_api.ContainerWall` plants a canary to check
both.

Starting a container costs about 0.17 s on the DGX (0.25 s with core's start), against seconds for the model, so
there is no warm container to keep. Core changes reach the server only through a rebuilt image (see
[bridges/api](../bridges/api/README.md)).

## Sync

[bridges/api/sync.py](../bridges/api/sync.py) `plan()` turns the saved scope into calls:

| Picked on the setup page | Call |
|---|---|
| Gmail | `idli sync gmail` (the last 60 days) |
| Calendar | `idli sync gcalendar` |
| All of my Drive | `idli sync drive` |
| Some folders | `idli sync drive --in "My Drive/Projects" --in …` |
| WhatsApp groups | `idli sync whatsapp --from-snapshot <groups.json> --in <group> …` (see below) |

Started from the setup page ("Sync selected items"), Signal (`/sync`; `/status` shows the result) or a paired
client (`POST /v1/sync` starts it, `GET /v1/sync` reads it):

```json
{"state": "done", "started_at": "…", "finished_at": "…", "steps": ["sync gmail", "sync drive"],
 "done": [{"step": "sync gmail", "exit": 0, "said": "Synced a@example.org. mail: 195 new."}]}
```

`interrupted` means the process running it went away; starting again carries on (core skips what it has).

When a Signal answer uses Google data over a day old (or never synced, or after a failed sync), it ends with "Reply
/sync to update it", at most once every 12 hours, and never when a sync couldn't help.

## WhatsApp

One read-only linked device per person ([bridges/whatsapp](../bridges/whatsapp/README.md)), the same image as on
team laptops (`bprashanth/silo-wa-sync:<VERSION>`), run only when needed by
[workspace.py](../bridges/whatsapp/workspace.py):

| When | Mode | What it does |
|---|---|---|
| The person links on the setup page | linking | shows a QR or phone code; exits 45 s after history stops arriving, or after 15 minutes |
| Before the WhatsApp step of a sync | `--once` | connects, takes what WhatsApp queued while it was off, saves `snapshot.json`, exits (about 5 s) |
| `/disconnect` | `--logout` | unlinks the device; then its folder is deleted |

- **Groups only.** The setup page lists only groups, and the core container gets `groups.json`, the snapshot with
  one-to-one chats removed, mounted read-only.
- **The keys are never in the core container,** where model-written SQL runs; nor does idli run in the WhatsApp
  container. There's no send path in the code.
- WhatsApp holds messages for an offline device only for a while and unlinks a device after about 14 days of the
  phone being offline, so someone has to sync at least weekly until scheduled syncs exist.

## On a person's own computer

`./setup.sh` sets up the CLI with its own sandbox in the repo's `.silo/` ([deployment/team](../deployment/team/README.md)).
`bridges/whatsapp/start.sh` runs the same WhatsApp image, always on, in `.silo/wa/`; `.env` points
`IDLI_WHATSAPP_SNAPSHOT` at its `snapshot.json`. Those syncs are the person's own business: the server never reads
or syncs a local sandbox, and a computer is either paired (and uses its server workspace) or local.

## Not done

- **Scheduled syncs** and **plain words starting one** ([todos/signal-gateway.md](../todos/signal-gateway.md)).
- **A pairing screen in the desktop app;** today `core.py pair` prints the code.
- **A second person** over real Signal; only the owner has paired so far.
