# Signal as the gateway, and one sandbox per person

Narrative, started 2026-11-29. The design is in [docs/gateway.md](../docs/gateway.md) and
[docs/sandboxes.md](../docs/sandboxes.md); the steps are in the chronology.

## Where this came from

Until 2026-11-28 silo had two ways in: the `idli` CLI on your own computer, and a Signal bot paired to one person.
The io desktop app (Paseo) carried its own copy of the core. The owner wanted silo to be the core, with every
other program a client of it, and asked whether a client could simply call silo on the server instead of
installing the core (no Windows build, nothing to vend).

## What we decided, and why

- **Signal is the identity.** It already proves who is messaging, so silo has no accounts or passwords. A
  person's workspace, their Google sign-in and their paired computers all hang off their Signal account.
- **Clients are vouched for from Signal.** A client shows a code; the person sends `pair <code>` from Signal; the
  client gets a device token. The code alone isn't enough to take the token (a poll secret is), and `unpair` or
  `disconnect` revokes it.
- **Who may come in is an email allow-list in Cloudflare, not a list in the bot.** The owner first had Google's
  Testing mode (add each Gmail one by one) and the bot's invite codes; both were per-person chores. A Cloudflare
  email policy on the two setup paths is one list, kept in one place, so the bot now answers anyone and the setup
  page does the gating.
- **One folder per person, one container per call.** The folder is the workspace and lives until `disconnect`. A
  container exists only for one question or one sync, mounting only that folder: a model-written `idli query` can
  read files, so a shared process would let one person read another's data (a canary test proves the wall).
- **Sync is the person's scope, started from anywhere.** The setup page saves what to share (Gmail, Calendar, all
  of Drive or some folders). The setup page, `sync` on Signal and a client's `POST /v1/sync` all run the same plan
  in the same container. A client can say "sync now" but not what to sync.
- **Local CLI sandboxes stay the person's business.** Server workspaces don't import them and don't sync from them.

## What the evidence supports (2026-11-29)

- Pairing over real Signal: the owner's phone paired the DGX's desktop app; `ask` answered through the API in 3.6 s.
- Google sign-in through `silo.idli.cc` and the email gate works from the owner's browser.
- The setup page lists a real Drive (18 folders for the test account) and a real sync in the container took 107 s
  for 195 emails, 7 events and one Drive file.

## Still uncertain

- WhatsApp has no real path on the setup page yet.
- Nobody but the owner has gone through it; the first outside tester will find the rough edges.
- The Google app is unverified: a warning screen, and at most 100 Google accounts ever.
- Signal's own answers still run on the host, outside the person's container.
