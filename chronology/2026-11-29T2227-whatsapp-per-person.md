# 2026-11-29: WhatsApp per person, started only when needed

Branch `signal-desktop`. Follows the slash-commands entry of the same evening.

- **Question:** run a WhatsApp container per person all the time (about 20 MB each), or only on sync? The owner
  chose on demand. WhatsApp keeps messages for an offline linked device for a while and delivers them on the next
  connect, so a sync can connect, take the queue and exit.
- **Built:** `main.go` gained `--once` (connect, wait for WhatsApp's "offline queue delivered", save, exit; 3 = not
  linked, 4 = unlinked), `--logout`, and a linking window (`--max-run`, `--exit-when-linked`). Image
  `silo-wa-sync:0.2.0`. `bridges/whatsapp/workspace.py` runs it per person with keys in `<state>/wa/<id>/`, outside
  the sandbox. The sync plan gained `sync whatsapp --from-snapshot … --in <chat>`; only `snapshot.json` is mounted,
  read-only. The setup page links per person and lists real chats. `/disconnect` unlinks and deletes.
- **Why idli doesn't run in the WhatsApp container:** model-written SQL could read the keys there.
- **Live:** the owner's existing link moved from `silo-wa-smoke` (stopped, kept for rollback) into their workspace;
  a real `--once` fetch took 5 s (19 groups, 53 chats, 2,026 messages); the chats the owner had looked for on the
  setup page are now listed. A real linking start on the test entry showed a QR code; `forget` removed it.
- **Tests:** bridge tests 32 OK, including a real container test that ingests the picked chat from the snapshot,
  leaves the other out, and can't read the keys file.
