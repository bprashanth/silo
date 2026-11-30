# Signal gateway: open work

Agent-written. How it works today: [docs/server.md](../docs/server.md).

1. **Scheduled syncs.** After the first sync, refresh every workspace every few hours with `sync.run` (core fetches
   only what's new). Needs a timer in the API service or a user systemd timer, one person at a time, skipping people
   whose last sync failed until they act, and a line in `/status` ("Next sync around 14:00"). This also keeps
   WhatsApp linked: it holds messages for an offline device only for a while and drops a device after about two
   weeks without a connection.
2. **Plain words start a sync.** "Update my email" should do what `/sync` does: a small intent check before `ask`
   that never changes the scope.
3. **A longer WhatsApp window** than 14 days is a flag (`--days`) once someone needs it.
4. **Tell people** that unofficial linked-device clients carry a small risk of the WhatsApp account being blocked.

Containers stay one per call: starting one costs about 0.17 s against seconds for the model. Revisit only if a
measured turn shows the start as a real share of the wait.
