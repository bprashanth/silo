"""Run the teacher over distillation questions and keep only verified turns (rejection sampling).

Each question runs through the real `idli ask` against a private copy of a training store, with every model call
traced (IDLI_CALL_TRACE). A turn passes when it ran without command errors, mapper failure or a dropped reply, and
every gold string shows up (in the steps shown, or in the reply for counts). A failed try is retried hotter, up to
--tries times; only the passing try's calls are kept. Dev-bank items have no gold: they pass on a clean run.

  python benchmarks/distill/run_teacher.py --questions Q.jsonl --out RUN_DIR --workers 8
"""
import argparse
import json
import os
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / 'core' / 'idli'
STORES = {'g': Path.home() / 'idli-sbx/silo-smoke/store.duckdb', 'w': Path.home() / 'idli-sbx/wa-test/store.duckdb'}
WA_TABLES = ['chats', 'chat_members', 'messages', 'message_episodes']
TEMPS = [0, 0.7, 0.9, 1.0]
BAD_FALLBACK = lambda fb: fb and fb not in ('prose_result', 'chat_result')


def build_bases(work):
    bases = {}
    for k, src in STORES.items():
        d = work / 'base' / k
        if not (d / 'store.duckdb').is_file():
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, d / 'store.duckdb')
        bases[k] = d
    m = work / 'base' / 'm'
    if not (m / 'store.duckdb').is_file():  # Google + WhatsApp in one store, as on a real laptop
        m.mkdir(parents=True, exist_ok=True)
        shutil.copy2(STORES['g'], m / 'store.duckdb')
        con = duckdb.connect(str(m / 'store.duckdb'))
        con.execute(f"ATTACH '{STORES['w']}' AS wa (READ_ONLY)")
        for t in WA_TABLES:
            con.execute(f'DELETE FROM main.{t}')
            con.execute(f'INSERT INTO main.{t} SELECT * FROM wa.main.{t}')
        con.execute("INSERT INTO sync_log SELECT * FROM wa.main.sync_log WHERE what LIKE '%whatsapp%'")
        con.close()
    bases['m'] = m
    return bases


_local = threading.local()


def sandbox(work, bases, kind):
    """One private copy of each store per worker thread, reset when its conversation history grows."""
    wid = getattr(_local, 'wid', None)
    if wid is None:
        with _lock:
            global _next
            wid = _local.wid = _next
            _next += 1
    d = work / 'sbx' / f'{kind}{wid}'
    if not (d / 'store.duckdb').is_file():
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bases[kind] / 'store.duckdb', d / 'store.duckdb')
    return d


_lock = threading.Lock()
_next = 0


def ask(sbx, question, new, temp, trace, url):
    env = {**os.environ, 'IDLI_SANDBOX': str(sbx), 'IDLI_9B_URL': url, 'IDLI_EMBED_URL': 'http://127.0.0.1:8293',
           'IDLI_RERANK_URL': 'http://127.0.0.1:8294', 'IDLI_RERANK': '1', 'IDLI_CHIPS': '0',
           'IDLI_CALL_TRACE': str(trace), 'IDLI_NINE_TEMPERATURE': str(temp)}
    log = sbx / 'log.jsonl'
    before = log.stat().st_size if log.exists() else 0
    trace.unlink(missing_ok=True)
    cmd = [str(CLI), 'ask'] + (['--new'] if new else []) + ['--mapper', 'nine_compressed', '--judge', 'nine_compressed', question]
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        rc = p.returncode
    except subprocess.TimeoutExpired:
        rc = -9
    ev = {}
    if log.exists():
        with log.open('rb') as f:
            f.seek(before)
            evs = [json.loads(l) for l in f if l.strip()]
        ev = next((e for e in reversed(evs) if e.get('verb') == 'ask'), {})
    calls = [json.loads(l) for l in trace.open()] if trace.exists() else []
    return rc, ev, calls


def check(it, rc, ev, calls):
    if rc != 0 or not ev:
        return 'no_event'
    if ev.get('errors'):
        return 'errors'
    if ev.get('needs') == 'mapper_failed':
        return 'mapper_failed'
    if BAD_FALLBACK(ev.get('compose_fallback')) or ev.get('wording_dropped'):
        return 'fallback'
    for c in calls:  # a call that was cut off or not JSON was retried inside idli; never train on it
        try:
            json.loads(c['out'])
        except Exception:
            return 'bad_json_call'
    where = (ev.get('reply') or '') if it.get('gold_in') == 'reply' else \
        (ev.get('steps_shown') or '') + '\n' + (ev.get('reply') or '')
    low = where.casefold()
    for g in it.get('gold') or []:
        if g.casefold() not in low:
            return 'gold_missing'
    return 'pass'


def run_item(it, work, bases, url, tries):
    out = {'id': it['id'], 'kind': it['kind'], 'store': it['store'], 'turns': []}
    turns = it.get('turns') or [it['question']]
    sbx = sandbox(work, bases, it['store'])
    trace = sbx / 'trace.jsonl'
    for ti, q in enumerate(turns):
        last = None
        for k in range(tries if ti == 0 else 2):
            if ti > 0 and k > 0:
                break  # follow-ups can't be retried without replaying the first turn
            rc, ev, calls = ask(sbx, q, ti == 0, TEMPS[min(k, len(TEMPS) - 1)], trace, url)
            res = check(it if ti == 0 else {}, rc, ev, calls)
            last = {'q': q, 'try': k, 'result': res, 'commands': ev.get('commands'), 'reply': ev.get('reply'),
                    'seconds': (ev.get('seconds') or {}).get('total_s'), 'calls': calls if res == 'pass' else []}
            if res == 'pass':
                break
        out['turns'].append(last)
        if last['result'] != 'pass':
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--questions', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--tries', type=int, default=3)
    ap.add_argument('--url', default='http://127.0.0.1:8297')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    work = Path(a.out).expanduser()
    work.mkdir(parents=True, exist_ok=True)
    bases = build_bases(work)
    items = [json.loads(l) for l in open(a.questions)]
    res_path = work / 'results.jsonl'
    done = {json.loads(l)['id'] for l in res_path.open()} if res_path.exists() else set()
    items = [it for it in items if it['id'] not in done][:a.limit or None]
    print(f'{len(items)} to run ({len(done)} already done)', flush=True)
    wlock = threading.Lock()
    n = [0, 0]

    def one(it):
        try:
            r = run_item(it, work, bases, a.url, a.tries)
        except Exception as e:
            r = {'id': it['id'], 'kind': it['kind'], 'store': it['store'], 'turns': [], 'error': str(e)[:300]}
        with wlock:
            with res_path.open('a') as f:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
            n[0] += 1
            n[1] += bool(r['turns'] and r['turns'][0]['result'] == 'pass')
            if n[0] % 25 == 0:
                print(f'{n[0]}/{len(items)} done, {n[1]} first turns passed', flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, items))
    print('finished', n, flush=True)


if __name__ == '__main__':
    main()
