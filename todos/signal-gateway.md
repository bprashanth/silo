# Signal gateway: open work

Agent-written, 2026-11-29. Context: [docs/gateway.md](../docs/gateway.md), [docs/sandboxes.md](../docs/sandboxes.md),
[handoff/signal-desktop.md](../handoff/signal-desktop.md). Not built unless marked done.

## How people sync

Signal has no bot menus, buttons or slash commands (the bot is an ordinary account run by signal-cli), so a
person shouldn't have to learn commands. In order of what matters:

1. **Scheduled syncs (to do).** After the first sync, refresh every workspace that has Google connected every few
   hours, with `sync.run` (core fetches only what's new). A manual `sync` becomes the exception. Needs: a timer in
   the API service or a user systemd timer, one tester at a time, skip testers whose last sync failed until they
   act, and a note in `status` ("Next sync around 14:00").
2. **Plain words start a sync (to do).** "Update my email", "get my latest files" should do what `sync` does. The
   bot sends every message to the model already, so this is a small intent check before `ask`; it must never
   change the scope.
3. **Done 2026-11-29: the hint under answers.** When the person's Google data is over a day old (or never synced,
   or the last sync failed), the answer ends with "Your Google data was last updated 3 days ago. Reply *sync* to
   update it." At most once every 12 hours per person (`<sbx>/.sync-hint`). `bridges/signal/bridge.py`
   `_stale_hint`.
4. **Done 2026-11-29: slash commands and `/help`.** Every command starts with `/` (bare words still work);
   `/help` lists them; an unknown `/word` is answered by the bot and never sent to `idli ask`.
5. **Done: the setup page button.** "Sync selected items" on the page from `setup`.
6. **Done: clients.** Any client can offer a "Sync now" button that calls `POST /v1/sync` (io's `desktop/idli sync`).

## WhatsApp in a person's workspace (done 2026-11-29; see docs/sandboxes.md)

Built as an **on-demand** container per person, not an always-on one (the owner's call): it runs while the person
links on the setup page, for a few seconds before each sync (`--once`: connect, take what WhatsApp queued while it
was off, save, exit), and once more on `/disconnect` (`--logout`). Keys in `<state>/wa/<tester_id>/`, outside the
sandbox; only `snapshot.json` is mounted, read-only, into the core container. No send path in the code.
[bridges/whatsapp/workspace.py](../bridges/whatsapp/workspace.py).

- **Why idli doesn't run in this container** (asked 2026-11-29): `idli ask` runs SQL the model writes, and DuckDB
  can read any file the process can see, so a message crafted to steer the model could read the WhatsApp keys and
  hand over the account. `ContainerWall.test_whatsapp_sync_sees_the_snapshot_never_the_keys` checks the wall.
- **Open:** WhatsApp holds messages for an offline linked device for a limited time (we understand about 30 days)
  and unlinks it if the phone is offline about 14 days. A sync at least weekly is needed; scheduled syncs (above)
  would cover it. Tell people that unofficial linked-device clients carry a small risk of the account being blocked.
- **Open:** the snapshot keeps 14 days. A longer window is a flag (`--days`) once someone needs it.

## Containers stay per call

Measured 2026-11-29 on the DGX: `docker run --rm` of `silo-core:0.6.1` costs about 0.17 s; the whole `idli --help`
in a container 0.25 s. A question takes seconds on the model, so a warm container per person would save little
and add state to clean up. Revisit only if a measured turn shows container start as a real share of the wait.
