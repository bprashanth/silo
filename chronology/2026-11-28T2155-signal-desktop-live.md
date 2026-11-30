# 2026-11-28 21:55: desktop pairing is live on the DGX

Branch `signal-desktop`. Follows [2026-11-28T1954](2026-11-28T1954-signal-desktop-pairing.md).

- **The paired-DM bot runs multi-tester mode** from the `../silo-signal-desktop` worktree (systemd drop-in
  `silo-signal-bot.service.d/multi-tester.conf`, invite-only). The Note to Self bot is unchanged.
- **`silo-api.service`** serves `bridges/api` on 127.0.0.1:18771. io's router sends `/v1/pair/*`, `/v1/idli` and
  `/v1/version` from `silo.idli.cc` to it, behind the same Cloudflare Access token as the models.
- **`bridges/onboard/admin.py activate`** made the owner the first tester without the web setup page, with a copy
  of the old single-peer sandbox's store.
- **`status` names the paired computers**, so a laptop and the DGX can both be paired and told apart.
- **Real Signal pass:** `pair 502862` from the owner's phone paired the DGX's desktop app; `list` 0.3 s, `ask`
  3.6 s, `sync` refused.
- **Tests:** 23 OK (`bridges.api.test_api`, `bridges.onboard.test_onboard`, `bridges.signal.test_bridge`).

What's left is in [handoff/signal-desktop.md](../handoff/signal-desktop.md#not-done-the-owner-decides-the-order).
