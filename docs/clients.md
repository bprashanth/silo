# Using the core from a client

Agent-written, 2026-11-28. Related: [cli.md](cli.md), [cli.agent.md](cli.agent.md), [models.agent.md](models.agent.md),
[privacy.agent.md](privacy.agent.md).

## What is core, and what is a client

**Core is this repo.** It holds three things.
1. **The `idli` command:** `core/idli VERB RESOURCE [REF] [flags]`. It covers the record store, sync, search,
   definitions, judge, views, drafts and `ask`.
2. **Its two built-in interfaces,** which ship with it:
   - **the terminal**, which is `idli ask` and the other verbs in a shell (the TUI);
   - **Signal**, through `bridges/signal` and `bridges/onboard`.
3. **The models it relies on,** reached through the router at `silo.idli.cc` or on the DGX directly
   ([models.agent.md](models.agent.md)):
   - the 9B for mapping and wording;
   - Clef or the 9B for judging;
   - embeddings and the reranker for search.

**Everything else is a client:**
- the Paseo desktop app (the Idli app, with sandboxes, the Builder and Minis);
- delegating to Claude Code;
- a client's own masking for what it shows another model.

A client may add a screen, an agent or a workflow on top of the core. It never copies core code into itself.

## The contract

**A client talks to core only through the `idli` command.** Two things in the core are part of that contract:

| Part of the contract | Rule |
|---|---|
| `core/VERSION` | A semantic version. Change it with every release a client might pin. |
| `CONTRACT` in `core/lib/idlicli.py` | Bump it only when something a client relies on changes incompatibly: a verb, a flag or a JSON key is removed or renamed, or a meaning changes. Adding a verb, a flag or a key needs no bump. |

`idli version -o json` reports both. It needs no store, no network and no account:

```console
$ core/idli version -o json
{"core": "0.6.0", "contract": 1, "commit": "…"}
```

**Machine-readable output.** Clients read results this way:
- `list ... -o json` returns rows;
- `ask --output shell|humanize` returns an answer for a chat.

Everything else is text for a person.

**Shared settings.** The core and its clients share these environment variables and folders:

| Setting | Default | What it is |
|---|---|---|
| `IDLI_HOME` | `~/idli-insights` | Config is read from `config/`. This is the silo Access token, `silo.json` or `muse-access.json`. |
| `IDLI_SANDBOX` | `~/idli-insights/scaffold` | One DuckDB store. A client with several sandboxes sets one store per sandbox. |
| `IDLI_GOOGLE_ACCOUNT` | none | The Google account to sync. |

Because the desktop app uses the same `~/idli-insights`, a laptop that already runs the app needs no second set of
credentials.

## How a client imports core: a pinned checkout

This is the simplest option that works. There's no package to publish and no server API to version.

1. **The client keeps a lock file** in its own repo, for example `desktop/core.lock`:
   ```json
   {"repo": "https://github.com/bprashanth/silo.git", "commit": "<full sha>", "contract": 1}
   ```
2. **Its installer gets that commit:**
   - It clones it to `~/idli-insights/core/<sha>`.
   - It makes `core/.venv` from `core/requirements.txt`.
   - It then runs `core/idli version -o json`.
   - It refuses to go on if `contract` doesn't match the lock.
   - Several pinned versions can sit side by side, one folder per commit, and switching is a lock change.
3. **For development, set `IDLI_CORE=/path/to/silo`.** The client then uses that checkout as it is. The contract
   check still runs.
4. **The client calls core only through `<core>/core/idli`.** It has a small shim, for example `desktop/desktop/idli`,
   that resolves the pinned core and passes every argument through.

**Upgrading a client to a newer core:**
- set the new commit in the lock;
- run the client's tests that call core;
- commit the lock.

The core's owner pushes the silo commit first, so other machines can fetch it.

## Or: call core on the server (paired through Signal)

This option was added on 2026-11-28. A client can also use core where it already runs.
1. The person pairs the computer through their Signal DM: the app shows a code, and they send `pair <code>`.
2. The client sends `idli` arguments to `POST /v1/idli` with its device token.
3. Each call runs in that person's own container, which mounts only their sandbox.
4. `GET /v1/version` gives the same `{"core", "contract", "commit"}` to check.

[gateway.md](gateway.md) is the guide for a client (pairing, headers, the io desktop as the reference) and
[sandboxes.md](sandboxes.md) says what the person's sandbox is and how a client triggers a sync.
[bridges/api](../bridges/api/README.md) has the details. Nothing is installed on the person's computer, so Windows
works too. The pinned checkout above stays the way to develop and test a client.

## What core does not do

**Core keeps no sandbox walls, Builder, consent cards or Claude Code launchers.** Those live in the client.

**Masking is mostly a client concern.** The core keeps one narrow case: when `ask --mapper remote` sends a question
to idli-remote, the core masks it first (`privacy.mask_account_text`, see [privacy.agent.md](privacy.agent.md)).
- The default mapper, `nine_compressed`, runs on the private 9B and masks nothing.
- `privacy.py` and `privacy_engine/` are in `core/lib` only to support that one case.
- `docmask.py` was copied over from io and nothing in the core imports it.
- Hosted Clef reads the question and record text unmasked when it labels or judges. That is acceptable for test
  accounts only, and is noted in [privacy.agent.md](privacy.agent.md).
- Masking for Sandbox Claude, PDFs and the privacy review stays in the desktop client.

Whether even the remote mapper's masking should move out of the core is an open question for the owner.

## Clients today

| Client | Where | How it imports core |
|---|---|---|
| The terminal (TUI) | `core/idli`, `bin/idli` after `./setup.sh` | It is the core. |
| Signal | `bridges/signal`, `bridges/onboard` | In this repo; it runs `core/idli ask --output humanize`. |
| The desktop app (Paseo) | `io/desktop/` | Paired: `desktop/core.py pair <url>`, then the API. Otherwise the pinned checkout (`desktop/core.lock`, `desktop/core.py fetch`). See `io/desktop/README.md`. |
