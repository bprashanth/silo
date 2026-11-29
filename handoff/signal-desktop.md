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
| The bot in multi-tester mode | drop-in `~/.config/systemd/user/silo-signal-bot.service.d/multi-tester.conf`: `python3 -m bridges.signal.bridge` from the worktree, `IDLI_ONBOARD_STATE`, `IDLI_ONBOARD_INVITE_ONLY=0` since 2026-11-29 (the Cloudflare email gate on `/setup` decides who gets in), `IDLI_ONBOARD_PUBLIC_BASE=https://silo.idli.cc`, `IDLI_GOOGLE_CLIENT_FILE` | delete the drop-in, `systemctl --user daemon-reload`, restart: back to single-peer mode on the main checkout |
| The API | `~/.config/systemd/user/silo-api.service`: `bridges.api.server` on 127.0.0.1:18771, docker runner, image `silo-core:0.6.1`, `IDLI_GOOGLE_CLIENT_FILE` | `systemctl --user disable --now silo-api` |
| The setup page (2026-11-29) | `~/.config/systemd/user/silo-onboard.service`: `bridges.onboard.server` on 127.0.0.1:18770, `--public-base https://silo.idli.cc`. The Google **Web** client's ID and secret come from `~/.local/share/silo-onboard/google-web.env` (0600, made from `~/.config/idlisseus/io_oauth_client_gcp_webapp.json`); `IDLI_GOOGLE_CLIENT_FILE` points at that JSON | `systemctl --user disable --now silo-onboard` |
| The public route | io's router (`muse_prefix_proxy.py`, port 8185, which is what `silo.idli.cc` reaches through the tunnel) sends `/v1/pair/*`, `/v1/idli`, `/v1/sync` and `/v1/version` to 18771, and `/setup/*` and `/oauth/google/callback` to 18770. Cloudflare Access: the service token guards `/v1/*`; an email allow-list guards `/setup` and `/oauth` | revert the io commit and restart `muse-prefix-proxy` |

**Live pass, 2026-11-28 21:50 IST, over real Signal:** the owner sent `status`, then `pair 502862`, from their
phone. The DGX's desktop app claimed its token (`desktop/core.py pair`, through the router on 8185). Then, through
`POST /v1/idli` in the owner's container:
- `list mail --count` took 0.3 s (188);
- `ask "how many emails did I get?"` took 3.6 s (166 incoming);
- `sync gmail` was refused with 400.

Two earlier codes expired because those messages went to another chat, not because anything failed: the bot
received nothing in that time. A second computer (the laptop) pairs the same way; `status` names each one.

**2026-11-29: the setup page is real.** Google sign-in works through `silo.idli.cc` (owner's browser, a test
account). The page lists the person's real Drive folders (18 for the test account, 1.4 s) and offers "All of my
Drive"; the demo placeholders now appear only with `--demo`. Its sync is real: `core/idli sync` in the person's
container, the same function as Signal's new `sync` and the API's new `POST /v1/sync` (bridges/api/sync.py). A real
run for the test account's entry synced 195 emails, 7 events and the one file in a picked folder in 107 s, and
`list events --count` then gave 7. The guides: [docs/gateway.md](../docs/gateway.md),
[docs/sandboxes.md](../docs/sandboxes.md).

**Agents managing this repo, check:**

1. **The worktree is now production for the paired-DM bot.** Don't switch its branch or leave it dirty. When
   `signal-desktop` merges, point the drop-in's `WorkingDirectory` at the main checkout and remove the worktree.
2. **Core changes reach the API only through the image.** Rebuild `silo-core:<VERSION>` and restart `silo-api`.
3. **The Google Web client's secret lives outside every sandbox.** It is mounted read-only into a container only
   while that person's sync runs. Don't copy it into a tester folder.
4. **A Google sign-in always leaves a refresh token** in `<sandbox>/.google/google-tokens/<email>.json`, the format
   core reads. `save_google_token` keeps the old refresh token when Google doesn't send a new one.
5. **WhatsApp on the setup page is real since 2026-11-29 (evening):** per-person, on-demand containers
   ([docs/sandboxes.md](../docs/sandboxes.md)). The owner's existing link moved into their workspace.
6. **Leftover test entry:** `t_59f47178a553` ("browser test", not a Signal account) holds the test account's
   synced data from the 2026-11-29 check. Delete it with `disconnect_tester(..., delete_data=True)` when done.
7. **Logs:** `journalctl --user -u silo-signal-bot -u silo-api -u silo-onboard`. The servers log method, path and
   status only.

## Not done (the owner decides the order)

- **Scheduled syncs.** A sync runs only when someone starts it (or the hint under an answer prompts them).
- **Plain words starting a sync** ("update my email").
- **A pairing screen in the desktop app** (io); today `core.py pair` prints the code.
- **A second tester** over real Signal (only the owner has paired so far).
- **Signal turns in the same per-tester container.** `bridge.ask` still runs `core/idli` on the host.

## Evidence

- Silo: [the chronology entry](../chronology/2026-11-28T1954-signal-desktop-pairing.md).
- io: `chronology/2026-11-28T1954-desktop-pairs-through-signal.md`.

## 2026-11-29 evening: WhatsApp per person, on demand

- **Built:** [bridges/whatsapp/workspace.py](../bridges/whatsapp/workspace.py) and three new modes in `main.go`
  (`--once`, `--logout`, a linking window). Image `silo-wa-sync:0.2.0`, built on the DGX. The sync plan gained a
  WhatsApp step; the setup page links per person (QR code or phone code) and lists the person's real chats.
- **The owner's link moved:** `silo-wa-smoke` was **stopped, not removed**, and its `whatsmeow.db` and
  `snapshot.json` copied to `~/.local/share/silo-onboard/wa/t_a30c069e1705/`. A real `--once` fetch took 5 s (19
  groups, 53 chats, 2,026 messages in 14 days). The owner's tester is marked WhatsApp-linked; no chats picked yet.
  Rollback: `docker start silo-wa-smoke` (and delete the copy, since two clients with one key fight).
- **Local `idli sync whatsapp` (core 0.6.2):** links its own device the first time (prints the page; `--phone` for
  a code), then fetches with `--once`; keys in `~/idli-insights/whatsapp`. It no longer reads the old smoke
  snapshot unless `IDLI_WHATSAPP_SNAPSHOT` points there. Checked on the DGX up to the printed page.
- **Groups only** on the setup page and in what the core container receives (`groups.json`).
- **Checked live:** a linking start on the test entry showed a QR code, and `forget` removed it.

## 2026-11-30: the team laptop path is unchanged and verified

**Keep `./setup.sh` as it is.** It works end to end, checked in a fresh clone on the DGX:
`./setup.sh --config <team config> --account <email>` sets up the CLI. `bridges/whatsapp/start.sh` (run by setup when
Docker is up) pulls `bprashanth/silo-wa-sync:latest` from Docker Hub, starts the always-on reader `silo-wa-local` and
prints the page to scan. `idli sync whatsapp --in "<group>"` then reads `.silo/wa/snapshot.json` (`.env` sets
`IDLI_WHATSAPP_SNAPSHOT`). The cheatsheet commands (`size`, `list chats`, `list messages --in … --where`,
`summarise messages --in … --search …`, `ask --new`) all ran against a synced group.

- A change that moved setup.sh onto the on-demand reader (8dbd990, core 0.6.3) was reverted (7ebc8bb). The owner wants
  this path simple, and it already worked.
- `idli sync whatsapp`'s own link-and-fetch (core 0.6.2, `lib/whatsapp_local.py`) runs only when
  `IDLI_WHATSAPP_SNAPSHOT` is unset, so never in a team checkout. It builds `silo-wa-sync:<VERSION>` locally. If that
  path is used more widely, push that tag to `bprashanth/` on Docker Hub and pull it, rather than building. Ask the
  owner before pushing.
- `idli ask` keeps a history: after a failed answer, the same question replays it ("you asked this again"). Use
  `ask --new` when testing. `summarise messages --in X` needs `--search`, as the cheatsheet shows.
