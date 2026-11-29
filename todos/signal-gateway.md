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
4. **Done: the setup page button.** "Sync selected items" on the page from `setup`.
5. **Done: clients.** Any client can offer a "Sync now" button that calls `POST /v1/sync` (io's `desktop/idli sync`).

## WhatsApp in a person's workspace (to do; design, not built)

WhatsApp only delivers messages to a linked device while it is connected, so it can't use the per-call containers.

- **One long-running container per person, only if they link WhatsApp** (`silo-wa-<tester_id>`), next to the
  per-call core containers, which don't change.
- It mounts only `<sbx>/whatsapp/`: the linked-device keys and a spool of incoming messages. It never writes
  `store.duckdb`; the next sync or question in the core container ingests the spool (one writer to the store).
- **No send path in the code at all** (the owner's rule: absolutely no sending by anyone).
- Linking: the setup page shows the QR code this container produces; the person scans it under Linked devices.
  The chat list on the page then comes from this container (today it says linking isn't available yet).
- Not one shared process for everyone: it would hold every person's WhatsApp keys in one place.
- Costs and risks to tell people: tens of MB per idle person; WhatsApp unlinks after about 14 days with the phone
  offline (scan again); unofficial linked-device clients carry a small risk of the account being blocked.
- `disconnect` stops and removes the container with the folder.

## Containers stay per call

Measured 2026-11-29 on the DGX: `docker run --rm` of `silo-core:0.6.1` costs about 0.17 s; the whole `idli --help`
in a container 0.25 s. A question takes seconds on the model, so a warm container per person would save little
and add state to clean up. Revisit only if a measured turn shows container start as a real share of the wait.
