# 2026-11-29: Signal commands start with "/", and /help lists them

Branch `signal-desktop`. Follows [2026-11-29T2157](2026-11-29T2157-sync-hint-and-gateway-todos.md).

- **Why:** Signal has no bot menus or buttons, and the commands (`status`, `sync`, `pair`…) were bare words nobody
  could discover.
- **Changed:** every command is shown as `/status`, `/sync`, `/setup`, `/pair <code>`, `/unpair`, `/disconnect`,
  `/confirm <code>`; `/help` (or `help`, `?`) lists them, before setup too, without starting a workspace. Bare
  words still work. An unknown `/word` gets "I don't know /word. Send /help for the list." and never reaches
  `idli ask`. The welcome message no longer offers WhatsApp, which isn't linkable yet. The API's pairing `say`, the
  setup page's confirm code and the "reply to sync" hint use the slash form.
- **WhatsApp:** still not on the server. [todos/signal-gateway.md](../todos/signal-gateway.md) now records why idli
  shouldn't run in the WhatsApp container (model-written SQL next to the WhatsApp keys) and keeps the keys outside
  the folder the core container mounts.
- **Tests:** bridge tests 29 OK (new `test_slash_commands_and_help_never_reach_ask`), with core's venv.
