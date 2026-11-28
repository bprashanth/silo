# Handoff: branch `signal-desktop` (desktop pairing and the client API)

2026-11-28. **To review:** `git diff idli_talk..signal-desktop`. Nothing here is pushed.

**Since the evening of 2026-11-28 it is live on the DGX** (see [Live on the DGX](#live-on-the-dgx)). The paired-DM bot
(`silo-signal-bot`) runs this branch's code **from the worktree `../silo-signal-desktop`**, in multi-tester mode.
The Note to Self bot (`silo-signal`) still runs from the main checkout on `idli_talk`, unchanged.

## What changed

- **Core: one addition, no behaviour change.**
  - `idli version [-o json]`, `core/VERSION` (0.6.0), and `CONTRACT = 1` in `core/lib/idlicli.py`.
  - `core/tests/test_version.py`.
  - The rules are in [docs/clients.md](../docs/clients.md).
- **`bridges/onboard/store.py`: additive only.** It gains three tables: `device_pairings`, `devices` (the token is
  stored hashed) and `pair_failures`. Its new methods are:
  - `start_device_pairing`
  - `pair_device_from_signal`
  - `claim_device_pairing`
  - `tester_for_device`
  - `list_devices`
  - `revoke_devices`

  `disconnect_tester` now also revokes the tester's devices.
- **`bridges/signal/bridge.py`, in `handle_multi_turn` only:**
  - new commands `pair <code>` and `unpair`;
  - `status` adds "N paired computer(s)" when there are any.

  Every other command routes as before. Single-peer mode (`serve`, `direct_question`) and Note to Self are
  untouched.
- **New `bridges/api/`:**
  - `server.py`, the pairing and `POST /v1/idli` service;
  - `Dockerfile`, the `silo-core:<VERSION>` image;
  - `test_api.py`;
  - `README.md`, which has the design and the reasons for it.
- **Docs:**
  - [docs/clients.md](../docs/clients.md);
  - [signal.agent.md](../deployment/alpha/signal.agent.md), a new "Pair a computer" row plus the public-route item;
  - [bridges/signal/README.md](../bridges/signal/README.md);
  - [bridges/onboard/README.md](../bridges/onboard/README.md), step 6.

## What to check

1. **The existing flow is unchanged.**

   ```bash
   core/.venv/bin/python -m unittest bridges.onboard.test_onboard bridges.signal.test_bridge bridges.api.test_api
   ```

   It should report 22 tests OK. It runs from the repo root with core's venv, because the system `python3` has no
   duckdb, and on `idli_talk` it also fails for that reason alone. `test_existing_signal_commands_unchanged`
   covers:
   - `hi`;
   - a question that starts with "pairs";
   - questions still reaching `ask`.
2. **Container isolation.** `ContainerWall` needs Docker and the image:

   ```bash
   docker build -f bridges/api/Dockerfile -t silo-core:$(cat core/VERSION) .
   ```

   Check that tester B's `idli query` can't read tester A's canary file, and that the same query run with
   `--runner local` can.
3. **Pairing rules worth a second look:**
   - only `status = 'active'` testers can pair;
   - codes are unique among unclaimed pairings, last 10 minutes, and allow 5 failures per ACI per 10 minutes;
   - the token comes out once, and only with the poll secret.
4. **Core changes need a rebuilt image.** `silo-core:<VERSION>` bakes in `core/lib`. Bump `core/VERSION` when the
   behaviour changes, and bump `CONTRACT` only for incompatible changes to verbs, flags or JSON.

## Live on the DGX

| What | Where | How to undo |
|---|---|---|
| Onboarding state | `~/.local/share/silo-onboard` (0700): `onboard.sqlite3`, `testers/<id>/` | `rm -r` it after stopping both services |
| The owner as the first tester | `python3 -m bridges.onboard.admin activate` (new, owner-only: no web setup page, since the public Google OAuth client isn't registered). Its `store.duckdb` is a **copy** of the old single-peer sandbox `~/.local/share/silo-signal-bot/owner`, which is left as it was | `disconnect` on Signal deletes the copy |
| The bot in multi-tester mode | drop-in `~/.config/systemd/user/silo-signal-bot.service.d/multi-tester.conf`: `python3 -m bridges.signal.bridge` from the worktree, `IDLI_ONBOARD_STATE`, `IDLI_ONBOARD_INVITE_ONLY=1` (strangers get no reply), `IDLI_ONBOARD_PUBLIC_BASE=https://silo.idli.cc` | delete the drop-in, `systemctl --user daemon-reload`, restart: back to single-peer mode on the main checkout |
| The API | `~/.config/systemd/user/silo-api.service`: `bridges.api.server` on 127.0.0.1:18771, docker runner, image `silo-core:0.6.0` | `systemctl --user disable --now silo-api` |
| The public route | io's router (`muse_prefix_proxy.py`, port 8185, which is what `silo.idli.cc` reaches through the tunnel) sends `/v1/pair/*`, `/v1/idli` and `/v1/version` to 18771. No Cloudflare change: the same Access service token that guards the models guards these | revert the io commit and restart `muse-prefix-proxy` |

**Live pass, 2026-11-28 21:50 IST, over real Signal:** the owner sent `status`, then `pair 502862`, from their
phone. The DGX's desktop app claimed its token (`desktop/core.py pair`, through the router on 8185). Then, through
`POST /v1/idli` in the owner's container:
- `list mail --count` took 0.3 s (188);
- `ask "how many emails did I get?"` took 3.6 s (166 incoming);
- `sync gmail` was refused with 400.

Two earlier codes expired because those messages went to another chat, not because anything failed: the bot
received nothing in that time. A second computer (the laptop) pairs the same way; `status` names each one.

**Agents managing this repo, check:**

1. **The worktree is now production for the paired-DM bot.** Don't switch its branch or leave it dirty. When
   `signal-desktop` merges, point the drop-in's `WorkingDirectory` at the main checkout and remove the worktree.
2. **Core changes reach the API only through the image.** Rebuild `silo-core:<VERSION>` and restart `silo-api`.
3. **`setup` replies with a `silo.idli.cc/setup/...` link that isn't routed yet.** The web setup page (and Google
   OAuth) is the next public piece; until then new testers are added with `bridges.onboard.admin activate`.
4. **Logs:** `journalctl --user -u silo-signal-bot -u silo-api`. The API logs method, path and status only.

## Not done (the owner decides the order)

- **`/setup/*` and the Google OAuth callback on `silo.idli.cc`** (the onboarding server isn't running).
- **A second tester** over real Signal (only the owner has paired so far).
- **Signal turns in the same per-tester container.** `bridge.ask` still runs `core/idli` on the host.

## Evidence

- Silo: [the chronology entry](../chronology/2026-11-28T1954-signal-desktop-pairing.md).
- io: `chronology/2026-11-28T1954-desktop-pairs-through-signal.md`.
