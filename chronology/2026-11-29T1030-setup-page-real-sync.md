# 2026-11-29 10:30: the setup page syncs for real; Signal documented as the gateway

Branch `signal-desktop`. Follows [2026-11-28T2155](2026-11-28T2155-signal-desktop-live.md).

- **The gate moved to Cloudflare.** The owner put an email allow-list (Cloudflare Access) on `/setup` and `/oauth`,
  so the bot runs with `IDLI_ONBOARD_INVITE_ONLY=0`. A Google **Web** OAuth client was registered for
  `https://silo.idli.cc/oauth/google/callback`; Google accepted it (and rejected a wrong redirect and a fake client).
- **Setup page on the DGX:** `silo-onboard.service` (127.0.0.1:18770), reached through io's router.
- **Real Drive, real sync.** The page lists the person's real Drive folders and offers "All of my Drive"; demo
  placeholders only with `--demo`. Google's token is saved where core reads it. New
  [bridges/api/sync.py](../bridges/api/sync.py) runs `core/idli sync …` for the saved scope in the person's
  container; the setup page, Signal's new `sync` and the API's new `POST`/`GET /v1/sync` all use it.
- **Core 0.6.1:** `google_api.client()` takes a Web client named by `IDLI_GOOGLE_CLIENT_FILE`. Contract unchanged (1).
- **Checked:** the test account's entry listed 18 folders in 1.4 s; a sync of Gmail, Calendar and one folder took
  107 s (195 emails, 7 events, 1 file) and `list events --count` gave 7 in the container. The owner's paired DGX
  desktop got "Connect Google on the setup page first." from `desktop/idli sync`, as expected.
- **Tests:** 27 bridge tests (including the container wall) and the core tests, OK.
- **Docs:** [docs/gateway.md](../docs/gateway.md), [docs/sandboxes.md](../docs/sandboxes.md),
  [narrative/signal-gateway.md](../narrative/signal-gateway.md), the handoff.
