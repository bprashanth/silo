# 2026-11-30: review of `signal-desktop`; Signal questions in the container; one WhatsApp reader; docs merged

Branch `signal-desktop`. Follows the WhatsApp entries of 2026-11-29.

## What the owner wanted
- A review of the previous agent's branch, fixing what was wrong without redoing what was right.
- One WhatsApp reader, the image on Docker Hub, unless there was a reason not to.
- Repeated docs removed or merged.

## Found and fixed
- **Signal questions ran on the host.** In multi-tester mode `bridge.ask` ran `core/idli` directly, and `idli query`
  read any file the service could (checked: `read_text('/etc/hostname')` came back). With the bot open to anyone past
  the email gate, a question, or text planted in a synced email, could steer the 9B into reading another person's
  folder or the server's keys.
  - `bridge.ask_in_container` now runs each question through `bridges/api` `run_idli`, like a paired computer.
  - **Core 0.6.4:** `recstore.connect` loads the search extension, then turns DuckDB's file access off
    (`enable_external_access = false`, which can't be turned back on). `read_text`, `ATTACH` and `COPY` now fail
    everywhere, on laptops too. `ContainerWall` was rewritten for the two walls; a new test checks Signal uses the
    container.
- **Hosted Clef judged real records.** Neither service set `IDLI_JUDGE`, so the default (hosted Clef) applied, and on
  the host the OpenRouter key was there. `tester_env` now fixes `IDLI_JUDGE=nine_compressed`, and the service's own
  `IDLI_JUDGE` no longer passes through.
- **Two WhatsApp readers.** `core/lib/whatsapp_local.py` (container `idli-wa-local`, built locally) duplicated
  `bridges/whatsapp/start.sh` (`silo-wa-local`, from Docker Hub) and never ran in a team checkout. Removed, with
  `--phone` and the old smoke-snapshot fallback. Both `start.sh` and the server's `workspace.py` now use
  `bprashanth/silo-wa-sync:<bridges/whatsapp/VERSION>`; 0.2.0 is tagged on the DGX, not yet pushed.
- A missing full stop in the `/confirm` reply.

## Docs
- `docs/gateway.md`, `docs/sandboxes.md` and `narrative/signal-gateway.md` merged into
  [docs/server.md](../docs/server.md).
- `handoff/signal-desktop.md` split: the live-on-DGX table and its undo steps went to
  [deployment/alpha/signal.agent.md](../deployment/alpha/signal.agent.md), and the state to
  [handoff/handoff.md](../handoff/handoff.md), now current. `handoff/whatsapp-retrieval.md` (superseded) removed.
- `bridges/api/README.md` and `bridges/whatsapp/README.md` shortened to what each piece is and how to run it.
  `todos/README.md` and `todos/signal-gateway.md` hold only open items.
- Older chronology entries still link the removed files; they are records of the time.

## Observed
- Core tests OK; bridge tests 33 OK (`ContainerWall` on the real `silo-core:0.6.4` image).
- A real question through `handle_multi_turn` in a container, on a copy of the test account's store: "I found 55
  emails." in 2.4 s. Asked to run `read_text('/etc/hostname')`, it declined.
- On a real store with file access off: `list mail --search`, `list files --search` (words and meaning), `list
  sheets` and `ask` all worked.

## Open
- Push `bprashanth/silo-wa-sync:0.2.0` and `latest` (multi-arch) to Docker Hub: the owner's call.
