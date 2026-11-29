# 2026-11-29: WhatsApp groups only on the server; `idli sync whatsapp` links locally

Branch `signal-desktop`. Follows the WhatsApp-per-person entry of the same evening.

- **Groups only (owner's call):** the setup page lists only groups (the owner's: 19, no DMs), drops any picked name
  that isn't one of the person's groups, and the core container gets `groups.json` (the snapshot without DMs). The
  real container test now includes a DM named like a picked group; it isn't ingested.
- **Local CLI, core 0.6.2:** `idli sync whatsapp` without `--from-snapshot` links on first use (starts the WhatsApp
  container, prints the page, `--phone` for an 8-digit code, waits) and afterwards fetches with `--once`. Keys in
  `~/idli-insights/whatsapp`. Ctrl-C removes the linking container. Builds `silo-wa-sync:<VERSION>` if missing.
- **Checked:** on the DGX, a scratch-state run printed the page and waited (stopped there; no phone scanned).
  `silo-core:0.6.2` built; the API reports core 0.6.2. Tests: core OK (new `test_whatsapp_local`, fake docker),
  bridges 32 OK.
