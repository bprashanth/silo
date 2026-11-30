# Signal alpha: implementation status (2026-11-30)

Implementation companion to [signal.md](signal.md). How it works is in [docs/server.md](../../docs/server.md); this
page is what is built, what is live on the DGX and how to undo it.

## Built

| Area in [signal.md](signal.md) | Where | Checked |
|---|---|---|
| **Invite and route** | `bridges/onboard/store.py`, `bridges/signal/bridge.py` `handle_multi_turn` (with `IDLI_ONBOARD_STATE`). The gate is a Cloudflare email allow-list on `/setup` and `/oauth`, so the bot runs `IDLI_ONBOARD_INVITE_ONLY=0`; invite codes still work if that gate goes | `bridges/onboard/test_onboard.py`, `bridges/signal/test_bridge.py` |
| **Private per-tester state** | `<state>/testers/<tester_id>/` (0700), and every question, sync and paired-computer call in a container that mounts only that folder | `bridges/api/test_api.py` `ContainerWall` (real image) |
| **Connect Google and WhatsApp** | `bridges/onboard/server.py`: Google Web OAuth with PKCE, the person's real Drive folders, WhatsApp linking per person, groups only | Owner's browser and a test account, 2026-11-29 |
| **Scoped sync** | `bridges/api/sync.py`, one plan started from the setup page, `/sync` or `POST /v1/sync` | Test account: 195 emails, 7 events, 1 file in 107 s |
| **Role and intended use** | `profile.json` (0600), kept out of the 9B's prompt | Playwright |
| **Confirm and disconnect** | `/confirm <code>` from the same Signal account; `/disconnect` deletes the folder, unlinks WhatsApp and revokes computers | tests |
| **Pair a computer** | `/pair <code>`, `bridges/api` | Owner's phone paired the DGX's desktop app, 2026-11-28 |

## Live on the DGX

The bot, the API and the setup page run from the worktree `../silo-signal-desktop` (branch `signal-desktop`, merged
into `main` on 2026-11-30 as PR #7). Keep it on that branch and clean. `../silo` is a development checkout, so don't
point the units at it; to move off the old branch, switch this worktree to `main` and restart the three units. The Note to Self bot (`silo-signal`) runs from the main checkout, unchanged.

| What | Where | Undo |
|---|---|---|
| State | `~/.local/share/silo-onboard` (0700): `onboard.sqlite3`, `testers/`, `wa/` | stop the services, then `rm -r` it |
| The bot, multi-tester | drop-in `~/.config/systemd/user/silo-signal-bot.service.d/multi-tester.conf`: `IDLI_ONBOARD_STATE`, `IDLI_ONBOARD_INVITE_ONLY=0`, `IDLI_ONBOARD_PUBLIC_BASE=https://silo.idli.cc`, `IDLI_GOOGLE_CLIENT_FILE` | delete the drop-in, `systemctl --user daemon-reload`, restart: single-peer mode on the main checkout |
| The API | `silo-api.service`: `bridges.api.server` on 127.0.0.1:18771, image `silo-core:<core/VERSION>` | `systemctl --user disable --now silo-api` |
| The setup page | `silo-onboard.service`: `bridges.onboard.server` on 127.0.0.1:18770. The Google Web client's ID and secret come from `~/.local/share/silo-onboard/google-web.env` (0600); `IDLI_GOOGLE_CLIENT_FILE` names the JSON | `systemctl --user disable --now silo-onboard` |
| The public route | io's router (`muse_prefix_proxy.py`, port 8185, behind the tunnel) sends `/v1/pair/*`, `/v1/idli`, `/v1/sync`, `/v1/version` to 18771 and `/setup/*`, `/oauth/google/callback` to 18770. Access: service token on `/v1/*`, email list on `/setup` and `/oauth` | revert the io commit, restart `muse-prefix-proxy` |
| The owner as first tester | made with `python3 -m bridges.onboard.admin activate` from a copy of the old single-peer store; their WhatsApp link moved in from `silo-wa-smoke` (stopped, not removed) | `/disconnect`; `docker start silo-wa-smoke` to roll WhatsApp back |

**When changing it:**
1. Core changes reach the server only through the image: `docker build -f bridges/api/Dockerfile -t
   silo-core:$(cat core/VERSION) .`, then restart `silo-api` and `silo-signal-bot`.
2. The Google Web client's secret stays outside every tester folder; it's mounted into a container only during that
   person's sync.
3. A Google sign-in leaves a refresh token in `<sandbox>/.google/google-tokens/<email>.json`; a later sign-in that
   gets no new refresh token keeps the old one.
4. Logs: `journalctl --user -u silo-signal-bot -u silo-api -u silo-onboard` (method, path and status only).
5. Leftover test entry `t_59f47178a553` ("browser test") holds the test account's data from 2026-11-29. Delete it
   with `disconnect_tester(..., delete_data=True)` when done.

## Still needed before outside testers

- A two-person pass over real Signal with two disposable accounts.
- Scheduled syncs ([todos/signal-gateway.md](../../todos/signal-gateway.md)): WhatsApp drops a device that isn't
  synced for about two weeks.
