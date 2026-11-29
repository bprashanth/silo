# Signal is the gateway: how people and clients authenticate

Agent-written, 2026-11-29. Related: [sandboxes.md](sandboxes.md) (what a person gets once they're in),
[clients.md](clients.md) (the `idli` contract), [bridges/api](../bridges/api/README.md),
[bridges/onboard](../bridges/onboard/README.md), [handoff/signal-desktop.md](../handoff/signal-desktop.md).

## The idea

**A person's identity in silo is their Signal account.** Silo has no passwords and no user accounts of its own.
Signal already proves who is messaging (its account ID, the ACI, can't be faked by the sender). Everything else hangs
off that ID:

| What | Keyed on | Where |
|---|---|---|
| The person's workspace (a "tester") | Signal ACI | `onboard.sqlite3` `testers`, one row per ACI |
| Their sandbox folder | the tester | `<state>/testers/<tester_id>/` ([sandboxes.md](sandboxes.md)) |
| Their Google sign-in | the tester | a token inside that folder |
| Each paired computer | the tester | `devices` (only a hash of its token) |

So Signal is the **default gateway**: people come in through it, and clients (the desktop app, anything else)
get in by being vouched for from it.

## Who may come in: the email gate

**Cloudflare Access decides who can open the setup page.** `silo.idli.cc` sits behind Access:

| Path | Access policy | Why |
|---|---|---|
| `/setup/*`, `/oauth/google/callback` | **Allow: the owner's list of emails** (Cloudflare's email login) | People open these in a browser. |
| `/v1/*` and the models | Service token only | Computers and the owner's tools call these. |

The Signal bot itself answers anyone (`IDLI_ONBOARD_INVITE_ONLY=0`). A stranger gets a setup link, but can't open it
without passing the email gate. The bot also still supports invite-only mode (`invite <code>`), if the email gate is
ever removed.

Google's own consent screen is the second check. The OAuth app is published but unverified: people click through
Google's "unverified app" warning, and at most 100 Google accounts can ever grant access to it.

## How a person gets in

```
Signal: "hi"  ──>  bot replies with a private setup link (60 minutes, bound to this Signal account)
Browser: open link  ──>  Cloudflare email gate  ──>  setup page
Setup page: "Connect Google"  ──>  Google sign-in (PKCE, read-only scopes)  ──>  back to the page
Setup page: pick Gmail, Calendar, all of Drive or some folders  ──>  the sync starts on the server
Setup page shows `/confirm 482910`  ──>  Signal: "/confirm 482910"  ──>  workspace active
```

- **Binding.** The setup link was made for one Signal account, and `confirm <code>` must come back from that same
  account. A forwarded link can't activate someone else's workspace.
- **Coming back.** A person never "logs in" again. Messaging from the same Signal account reaches the same workspace.
  `setup` gives a fresh link to change what's shared, and `disconnect` deletes everything.
- **Commands on Signal** start with `/`, since Signal has no bot menus: `/help` lists them all, then `/status`,
  `/sync`, `/setup`, `/pair <code>`, `/unpair`, `/disconnect`. The bare words still work. A `/word` that isn't a
  command gets "I don't know /word" and never reaches the model; anything else is a question.

## How a client gets in: pairing

A client is any program that wants to use a person's workspace from a computer. It never sees a Google token or a
password. It gets a **device token** that the person vouches for from Signal.

```
Client:  POST /v1/pair/start {"label": "Asha's laptop"}   ──>  {"pair_id", "code": "482913", "poll", "say"}
Client shows: "Send /pair 482913 to Idli on Signal."  (the server's `say`)
Person on Signal: "/pair 482913"   ──>  bot checks the workspace is active, binds that waiting computer
Client:  POST /v1/pair/claim {"pair_id", "poll"}   ──>  202 pending … 200 {"token": "idd_…", "google_email"}
Client stores the token (0600) and sends it as  Authorization: Bearer idd_…  from then on.
```

Rules the server keeps ([bridges/onboard/store.py](../bridges/onboard/store.py)):
- Only an **active** workspace can pair. Codes last 10 minutes; 5 wrong codes in 10 minutes block that Signal
  account for 10 minutes.
- The token is handed out **once**, and only to the holder of the `poll` secret, which never leaves the client.
  Someone who sees the code over your shoulder can't take the token.
- The server stores only the token's SHA-256.
- A person can pair several computers. `status` names them; `unpair` revokes all; `disconnect` revokes all and
  deletes the workspace.

**Reaching the API from outside the DGX:** `https://silo.idli.cc` with the Cloudflare Access service token as
`CF-Access-Client-Id` / `CF-Access-Client-Secret` headers, next to the `Authorization` header. On the DGX itself,
`http://127.0.0.1:8185` (the router) needs no Access headers.

### The reference client: the io desktop app

`io/desktop` (the Paseo-based Idli app) is the client to copy:

| Step | In io |
|---|---|
| Pair | `python3 desktop/desktop/core.py pair https://silo.idli.cc --label laptop` (or `install-idli.py --pair URL`) |
| Where the token lives | `~/idli-insights/config/core-remote.json`, 0600, never printed |
| Access headers | read from `~/idli-insights/config/silo.json` (or `silo-access.json`, `muse-access.json`) |
| Every call | `desktop/idli ARGS` → `POST /v1/idli {"args": [...]}` |
| Sync | `desktop/idli sync` → `POST /v1/sync`, then polls `GET /v1/sync` |
| Revoked | a 401 tells the person to pair again |
| Back to a local core | `core.py unpair`, or `IDLI_CORE=/path/to/silo` for development |

A new client needs the same five calls: `GET /v1/version` (check `contract`), `POST /v1/pair/start`,
`POST /v1/pair/claim`, `POST /v1/idli`, and `POST`/`GET /v1/sync`. The full list is in
[bridges/api/README.md](../bridges/api/README.md).

## What's in silo and what's in the client

| In silo (this repo) | In a client (e.g. io/desktop) |
|---|---|
| The bot, the setup page, the store of testers and devices | Showing the code and waiting for the claim |
| The API, the containers, the sync | Keeping its token, sending Access headers |
| The rules: who may pair, token hashing, revocation | Its own screens, agents and masking ([clients.md](clients.md)) |

## Not done yet

- WhatsApp linking from the setup page (the chat list is empty there until it is).
- A pairing screen inside the desktop app (today the code is printed by `core.py pair`).
- Signal's own questions still run `core/idli` on the host, not in the person's container.
