"""Owner-only admin for the onboarding store, run on the DGX.

`activate` makes a Signal account an active tester without the web setup page, for the owner (or a tester whose
data was synced by hand) while the public Google OAuth client is not registered. It can copy an existing synced
store into the tester's own sandbox, so the tester starts with data. Everything else (pair, unpair, status,
disconnect) still happens over Signal.

  python3 -m bridges.onboard.admin --state ~/.local/share/silo-onboard activate \\
      --aci <signal ACI> --email me@example.org --label owner --copy-store ~/.local/share/silo-signal-bot/owner
  python3 -m bridges.onboard.admin --state ~/.local/share/silo-onboard list
"""
import argparse
import datetime as dt
import os
import shutil
import uuid
from pathlib import Path

from bridges.onboard.store import OnboardStore


def activate(store, aci, email, label='', copy_store=''):
    aci = str(uuid.UUID(aci))
    tester = store.ensure_tester(aci, label=label)
    if copy_store:
        src = Path(copy_store).expanduser() / 'store.duckdb'
        dst = Path(tester['sandbox_dir']) / 'store.duckdb'
        if not src.is_file():
            raise SystemExit(f'no store.duckdb in {src.parent}')
        if dst.exists():
            raise SystemExit('this tester already has a store; not overwriting it')
        shutil.copyfile(src, dst)
        os.chmod(dst, 0o600)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    return store.update_tester(tester['tester_id'], google_email=email, label=label or tester['label'],
                               status='active', activated_at=tester.get('activated_at') or now)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--state', default=os.environ.get('IDLI_ONBOARD_STATE', '~/.local/share/silo-onboard'))
    sub = a.add_subparsers(dest='cmd', required=True)
    act = sub.add_parser('activate')
    act.add_argument('--aci', required=True)
    act.add_argument('--email', required=True)
    act.add_argument('--label', default='')
    act.add_argument('--copy-store', default='', help='a synced sandbox folder whose store.duckdb to copy in')
    sub.add_parser('list')
    o = a.parse_args()
    store = OnboardStore(o.state)
    if o.cmd == 'activate':
        t = activate(store, o.aci, o.email, o.label, o.copy_store)
        print(f"{t['tester_id']} {t['status']} {t['label']}")
    else:
        with store._connect() as con:
            for r in con.execute('SELECT tester_id, label, status, google_email FROM testers ORDER BY created_at'):
                n = len(store.list_devices(r['tester_id']))
                print(f"{r['tester_id']} {r['status']} {r['label'] or '-'} {r['google_email'] or '-'} devices={n}")


if __name__ == '__main__':
    main()
