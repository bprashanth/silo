# Handoff

Last updated 2026-11-30. Keep this current: whoever ends a session rewrites "State" and "Next".

Where things are: [CLI cheatsheet](../docs/cheatsheet.md) · [Team setup](../deployment/team/README.md) ·
[Silo on the server](../docs/server.md) (Signal, setup page, paired computers) · [What's live on the DGX](../deployment/alpha/signal.agent.md#live-on-the-dgx) ·
[Clients and the contract](../docs/clients.md) · [Model sizing](../narrative/jetson-8gb-model-sizing.md) ·
[WhatsApp search](../narrative/whatsapp-search.md) · [Alpha testing guide](../narrative/ALPHA_TESTING.md).

## What this repo is

The Idli core: a command-line tool (`core/idli`) over a DuckDB store per sandbox, that answers questions about a
person's own email, calendar, Drive, and WhatsApp chats. It was built and measured in the io repo and copied here on 2026-11-21.
Ignore `archive/` and `examples/`: they are the old Telegram version of Silo.

## Read first

1. [goals.md](../docs/goals.md): the core as built and tested, and what isn't built.
2. [cheatsheet.md](../docs/cheatsheet.md), [cli.md](../docs/cli.md), and `core/idli help` for the commands.
3. [decisions.md](../docs/decisions.md) for design choices.
4. [The docs index](../docs/README.md) for the store, mapper, models and privacy.
5. [../todos/README.md](../todos/README.md): what's next; `../todos/core.md`: every bug, its evidence and its fix.
6. [from-io.md](../docs/from-io.md): where the evidence and the history are in io.

## How we work

- The owner tests by hand: `source .env && idli ask -v "..."` (or `cd core; IDLI_SANDBOX=~/idli-sbx/NAME ./idli ask "..."`). When something fails, find the
  cause in `<sandbox>/log.jsonl` (every command and every turn, with the prompt sent, the plan, the menu, the chips),
  check the right answer with read-only SQL (`./idli query "SELECT ..."`), and fix it so the whole class of
  questions works, never one question.
- Prefer code over prose (a sentence in the 9B's instructions). The prose has a size budget:
  `.venv/bin/python -m unittest tests.test_scaffold_prose` from `core/`.
- Add the owner's questions, with answers checked by SQL, to `benchmarks/bank/tasks_owner_dev.json`. Measure on the
  dev banks; claim only on a new held-out set run once on frozen code, graded blind (`benchmarks/README.md`).
- A change that can't be shown safe ships off by default.
- Plain words in anything a person reads. Say "idli-remote", never the provider's name. Never print tokens, OAuth
  files or keys.
- Long runs and grading go to Cursor `agent` or `codex exec`. Nothing under `~/.codex` is edited.
- Commit as you go; then `bash -ic 'declaude origin/main'` (it rewrites hashes; quote hashes only after it). Don't
  push: the owner reviews and pushes.

## State (2026-11-30, after the merge)

- **Branches.** `main` (`1351f2c`) has everything: the core, WhatsApp search, team setup, the Q4 swap, and the
  server (PR #7, merged with a merge commit). New work goes on `acumen_v0`, cut from that `main`.
- **Production runs from the worktree `../silo-signal-desktop`** (branch `signal-desktop`, now merged, identical to
  what `main` had at the merge). The bot, the API and the setup page run from it. Leave it alone; don't point the
  services at `../silo`, which is a development checkout. Moving them to a clean `main` worktree is open.
- **Core 0.6.4, contract 1.** `idli version` for clients; io's `desktop/core.lock` pins `08ac13b`. Model-written
  SQL can't read files (DuckDB file access is off on every store connection). `idli sync whatsapp` reads the
  reader's snapshot (`IDLI_WHATSAPP_SNAPSHOT`, set by `.env`).
- **The server** ([docs/server.md](../docs/server.md)): Signal is the identity, a Cloudflare email list the gate.
  Every question, sync and paired-computer call runs in a container per call that mounts only that person's folder,
  judged by the local 9B. Setup page with real Google sign-in and Drive folders; WhatsApp per person, on demand,
  groups only. `/help`, `/sync`, `/pair`. Only the owner has used it over real Signal.
- **WhatsApp:** one reader, `bprashanth/silo-wa-sync:0.2.0` (also `latest`, amd64 and arm64, on Docker Hub),
  always on for laptops (`start.sh`), on demand on the server.
- **Models on the DGX:** `idli-9b` Q4_K_M (8291), `idli-embed` (8293), `idli-rerank` (8294), reached from laptops
  through `silo.idli.cc`. Muse and the BF16 9B are stopped. The 4B models were ruled out
  ([run](../benchmarks/runs/2026-11-26-jetson-quant-shootout/README.md)).
- **Quality:** WhatsApp blind v2, 17 correct / 3 partial / 0 wrong; Google owner regression 0 errors, 0 WhatsApp
  leaks ([run](../benchmarks/runs/2026-11-25-whatsapp-core-v2/README.md)).

## Next

The owner sets the next direction (acumen) at the start of the next session. Open items carried over:

1. **A second person over real Signal,** with two disposable accounts ([owner review](../todos/owner-review.md)).
2. **Scheduled syncs** ([todos/signal-gateway.md](../todos/signal-gateway.md)); WhatsApp drops a device after about
   two weeks without one.
3. **Multi-message WhatsApp synthesis and Drive and WhatsApp quality** on the Q4 9B.
4. **Team feedback** into general fixes or `proposals/workflows/`.
