"""Sync a tester's Google and WhatsApp data into their sandbox, with the scope they chose on the setup page.

One function, three callers: the setup page (after "Sync selected items"), `sync` on Signal, and a paired computer's
`POST /v1/sync` (docs/sandboxes.md). Each step is `core/idli sync ...` in that tester's own container
(bridges/api/server.py run_idli), so syncing and asking take the same path.

Where things live, per tester (docs/sandboxes.md):
  <sandbox>/.google/google-tokens/<email>.json   the refresh token, in core's format (lib/google_api.py), 0600
  <sandbox>/.sync-status.json                     {"state": never|running|done|failed|interrupted, ...}
WhatsApp: before its step, bridges/whatsapp/workspace.fetch starts the person's WhatsApp container just long enough to
take what was queued while it was off; only its snapshot.json is mounted, read-only, into the core container.
The OAuth client (a Web client) stays outside every sandbox: IDLI_GOOGLE_CLIENT_FILE on the host, mounted read-only
into the container for the length of a sync.
"""
import datetime as dt
import fcntl
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ALL_DRIVE = '*'
FOLDER_MIME = 'application/vnd.google-apps.folder'
SYNC_TIMEOUT = 4 * 3600
IN_CONTAINER_CLIENT = '/run/idli/google-client.json'
WA_STEP = ['sync', 'whatsapp']


def _now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def client_file():
    p = os.environ.get('IDLI_GOOGLE_CLIENT_FILE', '')
    return Path(p).expanduser() if p else None


def _write_private(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def token_path(sandbox, email):
    return Path(sandbox) / '.google' / 'google-tokens' / f'{email.lower()}.json'


def save_google_token(sandbox, email, tok):
    """Keep what Google returned in the form core reads (lib/google_api.py: refresh_token, access_token,
    expires_at, scope). Returns False when Google sent no refresh token (then syncing can't continue later)."""
    keep = {k: tok[k] for k in ('refresh_token', 'access_token', 'scope') if tok.get(k)}
    keep['expires_at'] = time.time() + int(tok.get('expires_in') or 0)
    old = token_path(sandbox, email)
    if not keep.get('refresh_token') and old.is_file():  # Google sends it only on the first consent
        keep['refresh_token'] = json.loads(old.read_text()).get('refresh_token', '')
    _write_private(old, keep)
    return bool(keep.get('refresh_token'))


def _client_pair():
    p = client_file()
    j = json.loads(p.read_text()) if p and p.is_file() else {}
    c = j.get('web') or j.get('installed') or {}
    return c.get('client_id', ''), c.get('client_secret', '')


def access_token(sandbox, email, fresh=False):
    p = token_path(sandbox, email)
    tok = json.loads(p.read_text())
    if not fresh and tok.get('access_token') and tok.get('expires_at', 0) > time.time() + 60:
        return tok['access_token']
    cid, secret = _client_pair()
    data = urllib.parse.urlencode({'refresh_token': tok.get('refresh_token', ''), 'client_id': cid,
                                   'client_secret': secret, 'grant_type': 'refresh_token'}).encode()
    with urllib.request.urlopen(urllib.request.Request('https://oauth2.googleapis.com/token', data), timeout=20) as r:
        new = json.load(r)
    tok.update(access_token=new['access_token'], expires_at=time.time() + int(new.get('expires_in', 3600)))
    _write_private(p, tok)
    return tok['access_token']


def list_drive_folders(sandbox, email, limit=3000):
    """The tester's real Drive folders as [{"name": "My Drive/Projects/2026", "path": same}], paths built the way
    core's `sync drive --in` matches them (recstore.sync_files)."""
    at, folders, page = access_token(sandbox, email), [], None
    while len(folders) < limit:
        q = {'q': f"mimeType='{FOLDER_MIME}' and trashed=false", 'pageSize': '1000',
             'fields': 'nextPageToken,files(id,name,parents,shared)', 'supportsAllDrives': 'true',
             'includeItemsFromAllDrives': 'true', **({'pageToken': page} if page else {})}
        url = 'https://www.googleapis.com/drive/v3/files?' + urllib.parse.urlencode(q)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'Authorization': 'Bearer ' + at}),
                                        timeout=30) as r:
                j = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 401:
                raise
            at = access_token(sandbox, email, fresh=True)  # revoked or expired early: refresh once
            with urllib.request.urlopen(urllib.request.Request(url, headers={'Authorization': 'Bearer ' + at}),
                                        timeout=30) as r:
                j = json.load(r)
        folders += j.get('files') or []
        page = j.get('nextPageToken')
        if not page:
            break
    by_id = {f['id']: f for f in folders}

    def path(f, depth=0):
        ps = f.get('parents') or []
        if not ps or depth > 12:
            return ''
        par = by_id.get(ps[0])
        if not par:
            return 'Shared with me' if f.get('shared') else 'My Drive'
        up = path(par, depth + 1)
        return (up + '/' if up else '') + par['name']
    out = sorted({(path(f) + '/' if path(f) else '') + f['name'] for f in folders}, key=str.casefold)
    return [{'name': p, 'path': p, 'files': 0, 'hint': ''} for p in out]


def plan(tester):
    """The `idli` calls for this tester's saved scope: Google's once Google is connected, WhatsApp's once linked
    and chats are picked."""
    from bridges.whatsapp import workspace as wa
    steps = []
    if tester.get('google_email'):
        if tester.get('sync_gmail'):
            steps.append(['sync', 'gmail'])
        if tester.get('sync_calendar'):
            steps.append(['sync', 'gcalendar'])
        folders = [f for f in tester.get('selected_drive_folders') or [] if f]
        if ALL_DRIVE in folders:
            steps.append(['sync', 'drive'])
        elif folders:
            steps.append(['sync', 'drive', *sum((['--in', f] for f in folders), [])])
    chats = [c for c in tester.get('selected_wa_chats') or [] if c]
    if tester.get('wa_connected') and chats:
        steps.append([*WA_STEP, '--from-snapshot', wa.IN_CONTAINER_SNAPSHOT, *sum((['--in', c] for c in chats), [])])
    return steps


def status(tester):
    p = Path(tester['sandbox_dir']) / '.sync-status.json'
    try:
        st = json.loads(p.read_text())
    except (OSError, ValueError):
        return {'state': 'never'}
    if st.get('state') == 'running' and not _locked(tester):
        st['state'] = 'interrupted'  # the process that ran it went away
    return st


def _lock_path(tester):
    return Path(tester['sandbox_dir']) / '.sync.lock'


def _locked(tester):
    with open(_lock_path(tester), 'a') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def problem(tester):
    """Why this tester can't sync now, or ''."""
    from bridges.whatsapp import workspace as wa
    steps = plan(tester)
    if not steps:
        if not tester.get('google_email') and not tester.get('wa_connected'):
            return 'Connect Google or link WhatsApp on the setup page first.'
        return 'Nothing to sync: pick Gmail, Calendar, Drive or WhatsApp chats on the setup page.'
    google = [s for s in steps if s[:2] != WA_STEP]
    if google and not token_path(tester['sandbox_dir'], tester['google_email']).is_file():
        return 'Connect Google on the setup page first.'
    if google and (not client_file() or not client_file().is_file()):
        return 'Syncing is not set up on this server.'
    if len(google) < len(steps) and not wa.linked(tester):
        return 'Link WhatsApp on the setup page first.'
    return ''


def run(cfg, tester, run_idli, fetch_wa=None):
    """Run the plan now, in this thread. Returns the final status. Only one sync per tester at a time."""
    sbx = Path(tester['sandbox_dir'])
    err = problem(tester)
    if err:
        return {'state': 'failed', 'error': err}
    steps = plan(tester)
    lock = open(_lock_path(tester), 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return status(tester)
    st_path = sbx / '.sync-status.json'
    st = {'state': 'running', 'started_at': _now(), 'steps': [' '.join(s[:2]) for s in steps], 'done': []}
    try:
        _write_private(st_path, st)
        from bridges.whatsapp import workspace as wa
        cf = client_file()
        for args in steps:
            if args[:2] == WA_STEP:
                why = (fetch_wa or wa.fetch)(tester)  # bring snapshot.json up to date first
                if why:
                    st['done'].append({'step': 'sync whatsapp', 'exit': 1, 'said': why})
                    st.update(state='failed', error=why)
                    break
                r = run_idli(cfg, tester, args, wa_snapshot=wa.groups_snapshot(tester), timeout=SYNC_TIMEOUT)
            else:
                r = run_idli(cfg, tester, args, google_client=cf, timeout=SYNC_TIMEOUT)
            last = (r['stdout'].strip().splitlines() or [''])[-1][:300]
            st['done'].append({'step': ' '.join(args[:2]), 'exit': r['exit'], 'said': last})
            if r['exit'] != 0:
                st.update(state='failed', error=(r['stderr'].strip().splitlines() or [''])[-1][:300])
                break
            _write_private(st_path, st)
        else:
            st['state'] = 'done'
    except Exception as e:  # noqa: BLE001 - record any failure for the person, never a token
        st.update(state='failed', error=type(e).__name__)
    finally:
        st['finished_at'] = _now()
        _write_private(st_path, st)
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    return st


def start(cfg, tester, run_idli, fetch_wa=None):
    """Start a sync in the background and return at once with the status the person should see."""
    err = problem(tester)
    if err:
        return {'state': 'refused', 'error': err}
    st = status(tester)
    if st.get('state') == 'running':
        return st
    threading.Thread(target=run, args=(cfg, tester, run_idli, fetch_wa), daemon=True).start()
    for _ in range(20):  # give it a moment to take the lock, so the caller sees "running"
        time.sleep(0.05)
        st = status(tester)
        if st.get('state') == 'running':
            break
    return st if st.get('state') in ('running', 'done', 'failed') else {'state': 'running'}
