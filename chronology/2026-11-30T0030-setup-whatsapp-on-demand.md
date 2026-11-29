# 2026-11-30 00:30: ./setup.sh uses the on-demand WhatsApp reader

Agent-written.

**What was there.** `./setup.sh` never synced anything into idli. Its WhatsApp step ran `bridges/whatsapp/start.sh`,
which started an always-on reader (`silo-wa-local`, image pulled from Docker Hub) and printed its page. The `.env` it
wrote set `IDLI_WHATSAPP_SNAPSHOT`, so `idli sync whatsapp` skipped core 0.6.2's own link-and-fetch.

**Now (core 0.6.3).** One path, `core/lib/whatsapp_local.py`, for `idli sync whatsapp`, `start.sh` and `setup.sh`:
- `.env` sets `IDLI_WHATSAPP_STATE=<repo>/.silo/wa` (keys and snapshot.json, as before).
- `./setup.sh` fetches what's new if already linked and lists the groups (DMs not listed); `--whatsapp` links.
  It never ingests: `idli sync whatsapp --in <group>` does.
- `start.sh` is a thin wrapper (`--phone`, `--if-linked`).
- An older `.env` still works: an `IDLI_WHATSAPP_SNAPSHOT` beside a `whatsmeow.db` (or missing) is read as the
  reader's folder. A plain snapshot file is still read as is.
- A running `silo-wa-local` is stopped and its keys reused, so one link isn't served by two clients.
- "Linked" means `whatsmeow.db` and `snapshot.json`: the reader creates the db before linking finishes (a stale
  half-link folder made `--if-linked` start linking in the first live check).
- The release tarball now ships all of `bridges/whatsapp` (the image is built locally from `VERSION`).

Tests: core 47 + 3 new in `test_whatsapp_local.py`, installer suite green. Live on the DGX: `start.sh --if-linked`
on an unlinked folder starts nothing.
