# Read-only WhatsApp reader (`whatsmeow`)

A small Go program ([main.go](main.go), about 25 MB as an image, 20 MB of memory) that links to WhatsApp as a
read-only device, using [whatsmeow](https://github.com/tulir/whatsmeow). No send, mark-read or presence calls are
compiled in. It writes the last 14 days to `snapshot.json` (0600) in its state folder, next to its keys
(`whatsmeow.db`), and serves a local page with the QR code or an 8-digit phone code.

**There is one reader and one image: `bprashanth/silo-wa-sync:<VERSION>`** on Docker Hub (multi-arch). Laptops and
the server run the same image in two ways:

| Where | Who starts it | Mode |
|---|---|---|
| A team laptop | `start.sh`, run by `./setup.sh` | always on, container `silo-wa-local`, state in `.silo/wa/`. `.env` points `IDLI_WHATSAPP_SNAPSHOT` at its snapshot, and `idli sync whatsapp --in "<group>"` reads it |
| Silo's server | [workspace.py](workspace.py), per person | only when needed: linking (`--max-run 15m --exit-when-linked 45s`), `--once` before each sync, `--logout` on `/disconnect` ([docs/server.md](../../docs/server.md#whatsapp)) |

`--once` connects, takes what WhatsApp queued while the device was off, saves `snapshot.json` and exits (3: not
linked; 4: unlinked from the phone). With none of these flags it runs until stopped, as on laptops.

## A new version

Bump `VERSION`, then build and push both architectures (ask the owner before pushing):

```bash
docker buildx build --builder silo-multiarch --platform linux/amd64,linux/arm64 \
  -t bprashanth/silo-wa-sync:$(cat VERSION) -t bprashanth/silo-wa-sync:latest --push bridges/whatsapp
```

`start.sh` and `workspace.py` pick the tag from `VERSION`; `IDLI_WA_IMAGE` overrides it. If the pull fails,
`start.sh` builds the image locally.

## Stop or revoke

`docker rm -f silo-wa-local` stops a laptop's reader. Revoke the device any time in WhatsApp → **Linked devices**.
