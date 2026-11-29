#!/usr/bin/env bash
# Link WhatsApp on this computer (read only), or fetch what's new if it's already linked, then list the groups.
# Nothing is left running: the reader container starts only to link or to fetch (core/lib/whatsapp_local.py).
#   ./bridges/whatsapp/start.sh                    # first time: prints a page with a QR code and waits
#   ./bridges/whatsapp/start.sh --phone 9198...    # an 8-digit code instead of the QR code
#   ./bridges/whatsapp/start.sh --if-linked        # fetch only if already linked (what ./setup.sh runs)
# Keys and snapshot.json stay in <repo>/.silo/wa (IDLI_WHATSAPP_STATE). Needs Docker.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export IDLI_WHATSAPP_STATE="${IDLI_WHATSAPP_STATE:-$ROOT/.silo/wa}"
PY="$ROOT/core/.venv/bin/python"
[ -x "$PY" ] || PY=python3
cd "$ROOT/core"
exec "$PY" -m lib.whatsapp_local "$@"
