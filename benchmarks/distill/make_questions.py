"""Distillation questions with checkable answers (APIGen-MT style, reversed: record first, question second).

Samples a record from a training store, asks the teacher (a 9B on its own port) to write the question a person
would type to find it, and keeps what must show up if the answer is right (`gold`: strings that must appear in
what idli shows or says). Records named anywhere in the eval banks are skipped; WhatsApp targets come only from
messages that are not in the eval store at all.

  python benchmarks/distill/make_questions.py --out Q.jsonl --n-wa 900 --n-mail 300 --n-file 500 --n-sheet 500
"""
import argparse
import json
import random
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
PILOT = Path.home() / '.local/share/silo-owner-pilot/jetson-shootout-2026-11-26'
GOOGLE = Path.home() / 'idli-sbx/silo-smoke/store.duckdb'
WA = Path.home() / 'idli-sbx/wa-test/store.duckdb'
EVAL_WA = PILOT / 'base_wa/store.duckdb'
EVAL_FILES = [ROOT / 'benchmarks/bank/tasks_owner_dev.json', ROOT / 'benchmarks/bank/tasks_heldout.json',
              PILOT / 'mixed_google_wa.json', PILOT / 'wa_blind_v3.json']
TEACHER = 'http://127.0.0.1:8297'

WRITER = """You write realistic test questions for a personal assistant that searches a person's own email, Google
Drive, spreadsheets, calendar and WhatsApp chats. You get one record from their data. Write the message the person
would type to get this record (or the asked-for value) back. Rules:
- Short and natural, like typing on a phone. Vary the style: some terse ("phone no of ramesh in volunteer sheet"),
  some full sentences, some with small typos. Lower case is fine.
- Never copy more than 4 consecutive words from the record. Paraphrase the topic the way a person remembers it.
- Do not mention ids, row numbers, column numbers or file extensions unless a person naturally would.
- Never use relative dates (today, yesterday, last week); use a month or a date, or no date at all.
- {style}
Return JSON {{"question": "..."}}."""


def teacher(system, user, temperature=0.9):
    body = {'model': 'qwen3.5-9b', 'temperature': temperature, 'max_tokens': 120, 'stream': False,
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'q', 'schema': {
                'type': 'object', 'properties': {'question': {'type': 'string'}}, 'required': ['question']}}},
            'chat_template_kwargs': {'enable_thinking': False}}
    req = urllib.request.Request(TEACHER + '/v1/chat/completions', json.dumps(body).encode(),
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(json.load(r)['choices'][0]['message']['content'])['question'].strip()


def eval_text():
    return '\n'.join(p.read_text() for p in EVAL_FILES if p.is_file()).casefold()


def in_eval(s, ev):
    s = (s or '').strip().casefold()
    return len(s) >= 6 and s in ev


def wa_targets(rng, n, ev):
    con = duckdb.connect(str(WA), read_only=True)
    seen = {r[0] for r in duckdb.connect(str(EVAL_WA), read_only=True).execute('SELECT body FROM messages').fetchall()}
    rows = con.execute("""SELECT id, chat_name, sender, sent_at, body, links, filename, source_type, is_from_me
                          FROM messages WHERE length(body) >= 25 ORDER BY id""").fetchall()
    rows = [r for r in rows if r[4] not in seen and not in_eval(r[4][:60], ev)]
    rng.shuffle(rows)
    out = []
    for mid, chat, sender, at, body, links, fname, st, me in rows[:n]:
        who = 'me' if me else sender
        rec = f'WhatsApp chat "{chat}", {at:%d %b %Y %H:%M}, from {who}:\n{body[:600]}'
        style = rng.choice([
            'Ask who said it or when, naming the chat about half the time.',
            'Ask for what was said about the topic, naming the chat.',
            'Ask for the link or detail mentioned, without naming the chat.',
            f'Ask what {who} said about the topic.'])
        out.append({'kind': 'wa', 'store': rng.choice(['w', 'w', 'm']), 'record': rec, 'style': style,
                    'gold': [body[:70]] if len(body) >= 28 else [body], 'target': mid})
    return out


def mail_targets(rng, n, ev):
    con = duckdb.connect(str(GOOGLE), read_only=True)
    rows = con.execute("""SELECT id, date, direction, from_name, from_addr, to_addrs, subject, left(body_text, 700), is_bulk
                          FROM mail""").fetchall()
    rows = [r for r in rows if not in_eval(r[6], ev)]
    out = []
    for _ in range(n):
        mid, d, direction, fn, fa, to, subj, body, bulk = rng.choice(rows)
        rec = f'Email {"received" if direction == "in" else "sent"} {d:%d %b %Y}, from {fn or fa} to {to}\nSubject: {subj}\n{body}'
        style = rng.choice(['Ask to find this email by its topic.', 'Ask what the person said in it.',
                            'Ask when it was sent or who sent it.', 'Ask for a detail stated in the email body.'])
        out.append({'kind': 'mail', 'store': rng.choice(['g', 'g', 'm']), 'record': rec, 'style': style,
                    'gold': [subj], 'target': mid})
    return out


def file_targets(rng, n, ev):
    con = duckdb.connect(str(GOOGLE), read_only=True)
    rows = con.execute("""SELECT f.id, f.name, f.kind, f.folder, c.summary, c.key_terms FROM files f
                          JOIN file_cards c ON c.file_id = f.id""").fetchall()
    rows = [r for r in rows if not in_eval(r[1], ev)]
    out = []
    for _ in range(n):
        fid, name, kind, folder, summ, terms = rng.choice(rows)
        rec = f'Drive {kind} "{name}" in folder {folder}\nWhat it is about: {summ}\nKey terms: {terms}'
        style = rng.choice(['Ask to find the file by what it is about, not its name.',
                            'Ask for the file roughly by name.', 'Ask which of their docs discuss the topic.',
                            'Ask to find the pdf or doc and say what it covers.'])
        out.append({'kind': 'file', 'store': rng.choice(['g', 'g', 'm']), 'record': rec, 'style': style,
                    'gold': [name], 'target': fid})
    return out


def sheet_targets(rng, n, ev):
    con = duckdb.connect(str(GOOGLE), read_only=True)
    sheets = con.execute('SELECT name, tab, tbl FROM sheets').fetchall()
    keep = []
    for name, tab, tbl in sheets:
        ncol = con.execute(f"SELECT count(*) FROM information_schema.columns WHERE table_name = '{tbl}'").fetchone()[0]
        if ncol <= 28 and not in_eval(name, ev) and 'working copy' not in name:
            keep.append((name, tab, tbl))
    out = []
    for i in range(n):
        name, tab, tbl = rng.choice(keep)
        cols = [r[0] for r in con.execute(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{tbl}'").fetchall()]
        rows = con.execute(f'SELECT * FROM "{tbl}" USING SAMPLE 1 ROWS').fetchall()
        if not rows:
            continue
        row = dict(zip(cols, rows[0]))
        vals = {k: v for k, v in row.items() if v not in (None, '') and len(str(v)) <= 60 and not k.startswith('_')
                and k.casefold() not in ('row', 'id', 'sr', 'sl', 's.no', 'no')}
        if len(vals) < 2:
            continue
        if i % 3 == 2:  # a count over one column's value: the answer is a number computed here
            k = rng.choice([k for k, v in vals.items() if isinstance(v, str) and len(v) <= 30] or list(vals))
            cnt = con.execute(f'SELECT count(*) FROM "{tbl}" WHERE "{k}" = ?', [vals[k]]).fetchone()[0]
            if cnt < 2:
                continue
            rec = f'Spreadsheet "{name}", tab "{tab}". {cnt} rows have {k} = {vals[k]}.'
            out.append({'kind': 'sheet_count', 'store': rng.choice(['g', 'g', 'm']), 'record': rec,
                        'style': f'Ask how many rows/entries have {k} = {vals[k]} (in plain words).',
                        'gold': [str(cnt)], 'gold_in': 'reply', 'target': f'{tbl}:{k}'})
            continue
        ks = list(vals)
        ask, by = rng.sample(ks, 2)
        rec = f'Spreadsheet "{name}", tab "{tab}", one row: ' + '; '.join(f'{k} = {v}' for k, v in vals.items())
        out.append({'kind': 'sheet', 'store': rng.choice(['g', 'g', 'm']), 'record': rec,
                    'style': f'Ask for the {ask} of the entry whose {by} is {vals[by]}.',
                    'gold': [str(vals[ask]), str(vals[by])], 'target': f'{tbl}'})
    return out


def dev_bank_targets():
    out = []
    for f, store in [('tasks_dev', 'g'), ('tasks_signal_dev', 'g'), ('tasks_wa_groups_dev', 'w')]:
        for t in json.loads((ROOT / 'benchmarks/bank' / f'{f}.json').read_text()):
            out.append({'kind': 'dev', 'store': store, 'turns': t['turns'], 'gold': [], 'target': t['id'],
                        'question': t['turns'][0]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--n-wa', type=int, default=900)
    ap.add_argument('--n-mail', type=int, default=300)
    ap.add_argument('--n-file', type=int, default=500)
    ap.add_argument('--n-sheet', type=int, default=500)
    ap.add_argument('--seed', type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    ev = eval_text()
    items = (wa_targets(rng, a.n_wa, ev) + mail_targets(rng, a.n_mail, ev) + file_targets(rng, a.n_file, ev) +
             sheet_targets(rng, a.n_sheet, ev))

    def write(it):
        try:
            it['question'] = teacher(WRITER.format(style=it['style']), it['record'])
        except Exception as e:
            it['question'] = ''
            it['error'] = str(e)[:200]
        return it

    with ThreadPoolExecutor(8) as ex:
        items = list(ex.map(write, items))
    evq = {re.sub(r'\W+', ' ', l).strip() for l in ev.splitlines()}
    items = [it for it in items if it['question'] and re.sub(r'\W+', ' ', it['question'].casefold()).strip() not in evq]
    items += dev_bank_targets()
    for i, it in enumerate(items):
        it['id'] = f'd{i:05}'
    with open(a.out, 'w') as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False, default=str) + '\n')
    from collections import Counter
    print(len(items), Counter(it['kind'] for it in items))


if __name__ == '__main__':
    main()
