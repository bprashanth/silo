# 2026-11-29 21:57: a "reply sync" hint under old answers; gateway to-dos written down

Branch `signal-desktop`. Follows [2026-11-29T1030](2026-11-29T1030-setup-page-real-sync.md).

- **The question:** syncing needed the CLI, the setup page or knowing the word `sync`. Signal has no bot menus,
  buttons or slash commands, so commands can't be discovered there.
- **Built:** when a Signal answer uses Google data over a day old (or never synced, or after a failed sync), it ends
  with one line saying how old the data is and "Reply *sync* to update it". At most once per 12 hours per person,
  and never when a sync couldn't help (no Google, no scope, no client on the server). `bridge._stale_hint`.
- **Kept:** the setup page's sync button, and `POST /v1/sync` for clients.
- **Written down, not built** ([todos/signal-gateway.md](../todos/signal-gateway.md)): scheduled syncs, plain words
  starting a sync, and the WhatsApp design (one long-running container per person who links it, mounting only
  `<sbx>/whatsapp/`, no send path, the core container ingests its spool).
- **Measured:** a per-call container start costs about 0.17 s (0.25 s with core's start) on the DGX, so containers
  stay per call.
- **Tests:** bridge tests 28 OK (new `test_old_data_gets_a_sync_hint_under_answers`), core tests OK, with core's venv.
