"""Blind grading of several arms on the shootout suites, one codex exec run per suite.

prepare: per suite, one packet with every case and, per case, each arm's commands / shown rows / reply under a
         letter shuffled per case (the key stays out of the packet). Codex checks facts with read-only SQL.
grade:   runs codex exec per suite (in parallel) and writes grades_<suite>.json.
score:   unblinds and prints correct / partial / wrong per arm and suite.

  python grade.py prepare --work-dir W --arms a b c
  python grade.py grade --work-dir W
  python grade.py score --work-dir W
"""
import argparse
import json
import random
import string
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CLI = ROOT / 'core' / 'idli'

PROMPT = """You grade, blind, answers from several versions of an assistant ("Idli") that answers a person's questions
about their own email, Drive, sheets, calendar and WhatsApp. Read `packet.json`. For each case it has the question
(or the turns of a task), what a correct answer needs (`expect`, written beforehand), and, under letters, what each
version ran (commands), the rows it showed (`shown`), and its reply. The letters are shuffled per case; judge each
answer on its own merits.

Check facts against the data when the expectation leaves room: run read-only SQL with
`./ask "SELECT ..."` (DuckDB; start with `./ask "SHOW TABLES"`). Times are Asia/Kolkata. {extra}

Grade the final answer of each case for each letter, from what the person sees (reply plus shown rows):
- `correct`: answers the question with the needed facts (exact wording not required);
- `partial`: right direction but something needed is missing, or extra noise buries it, or it stops at a
  confirmation card when the expectation wanted the work done;
- `wrong`: wrong facts, wrong item, a claim the data contradicts, an error or no useful answer, or a refusal when it
  could have answered. For a control case where the answer is not in the data, saying so plainly is `correct` and
  inventing an answer is `wrong`.

Write `grades.json`: a JSON list with one object per case and letter:
{{"case": <case key>, "letter": "A", "grade": "correct|partial|wrong", "reason": "<one sentence>"}}.
Be strict and concrete, and consistent across letters. Write the file with your file tools when done."""


def load_cases(work, arm):
    d = work / 'arms' / arm
    out = {}
    wa = json.loads((work / 'wa_blind_v3.json').read_text())
    for f in sorted((d / 'wa_blind_v3').glob('case-*.json')):
        r = json.loads(f.read_text())
        c = wa[r['idx']]
        ev = r.get('event') or {}
        out[('wa', f'wa{r["idx"]:02}')] = {
            'q': c['q'], 'expect': c.get('expected_fact') or ('Not in the chats: say so plainly.' if not c.get('gold') else ''),
            'answer': {'commands': ev.get('commands'), 'shown': (ev.get('steps_shown') or '')[:3000], 'reply': ev.get('reply')}}
    mx = json.loads((work / 'mixed_google_wa.json').read_text())
    for f in sorted((d / 'mixed_google_wa').glob('case-*.json')):
        r = json.loads(f.read_text())
        c = mx[r['idx']]
        ev = r.get('event') or {}
        out[('mixed', c['id'])] = {
            'q': c['q'], 'expect': f'{c.get("expected_fact")} (source: {c.get("expected_source")})',
            'answer': {'commands': ev.get('commands'), 'shown': (ev.get('steps_shown') or '')[:3000], 'reply': ev.get('reply')}}
    for suite, bank in (('google_owner_dev', 'tasks_owner_dev'), ('google_heldout', 'tasks_heldout')):
        tasks = {t['id']: t for t in json.loads((ROOT / 'benchmarks/bank' / f'{bank}.json').read_text())}
        p = d / f'{suite}.jsonl'
        if not p.is_file():
            continue
        for line in p.open():
            r = json.loads(line)
            t = tasks[r['task']]
            key = (suite, f'{r["task"]}.{r["turn"]}')
            out[key] = {'q': r['q'], 'turns': t['turns'], 'turn': r['turn'], 'expect': t['expect'],
                        'answer': {'commands': r.get('commands'), 'shown': (r.get('shown') or '')[:3000],
                                   'reply': r.get('reply'), 'errors': r.get('errors')}}
    return out


STORES = {'wa': 'base_wa', 'mixed': 'base_mixed', 'google_owner_dev': 'base_google', 'google_heldout': 'base_google'}
EXTRA = {'wa': 'The data is WhatsApp messages (tables messages, chats).',
         'mixed': 'The data holds both Google (mail, files, sheets, events) and WhatsApp (messages, chats); check the '
                  'answer came from the right source.',
         'google_owner_dev': 'Google runs were non-interactive: a turn that stops at a yes card could not continue.',
         'google_heldout': 'Google runs were non-interactive: a turn that stops at a yes card could not continue.'}


def prepare(work, arms):
    per_arm = {a: load_cases(work, a) for a in arms}
    keys = sorted(set().union(*[set(v) for v in per_arm.values()]))
    rng = random.Random(11)
    key_map = {}
    for suite in STORES:
        cases = []
        for (s, cid) in keys:
            if s != suite:
                continue
            letters = list(string.ascii_uppercase[:len(arms)])
            rng.shuffle(letters)
            base = next(per_arm[a][(s, cid)] for a in arms if (s, cid) in per_arm[a])
            case = {'case': cid, 'question': base['q'], 'expect': base['expect'], 'answers': {}}
            if base.get('turns'):
                case['task_turns'] = base['turns']
                case['this_turn'] = base['turn']
            for a, L in zip(arms, letters):
                case['answers'][L] = per_arm[a].get((s, cid), {}).get('answer', {'reply': '(missing)'})
                key_map[f'{suite}|{cid}|{L}'] = a
            case['answers'] = dict(sorted(case['answers'].items()))
            cases.append(case)
        gd = work / 'grading' / suite
        gd.mkdir(parents=True, exist_ok=True)
        (gd / 'packet.json').write_text(json.dumps(cases, indent=1, ensure_ascii=False))
        (gd / 'ask').write_text(f'#!/bin/sh\nIDLI_SANDBOX={work / STORES[suite]} exec {CLI} query "$1"\n')
        (gd / 'ask').chmod(0o755)
        (gd / 'PROMPT.md').write_text(PROMPT.format(extra=EXTRA[suite]))
        print(suite, len(cases), 'cases')
    (work / 'grading' / 'key.json').write_text(json.dumps(key_map, indent=1))


def grade(work):
    def one(suite):
        gd = work / 'grading' / suite
        if (gd / 'grades.json').is_file():
            return suite, 'exists'
        p = subprocess.run(['codex', 'exec', '--skip-git-repo-check', '-C', str(gd), '--sandbox', 'workspace-write',
                            (gd / 'PROMPT.md').read_text()], capture_output=True, text=True, timeout=3600)
        (gd / 'codex.log').write_text(p.stdout[-20000:] + '\n' + p.stderr[-5000:])
        return suite, p.returncode
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(one, STORES):
            print(r)


def score(work):
    key = json.loads((work / 'grading' / 'key.json').read_text())
    tab = {}
    for suite in STORES:
        f = work / 'grading' / suite / 'grades.json'
        if not f.is_file():
            continue
        for g in json.loads(f.read_text()):
            arm = key.get(f'{suite}|{g["case"]}|{g["letter"]}')
            if arm:
                tab.setdefault(arm, {}).setdefault(suite, {'correct': 0, 'partial': 0, 'wrong': 0})[g['grade']] += 1
    for arm, suites in tab.items():
        tot = {k: sum(s[k] for s in suites.values()) for k in ('correct', 'partial', 'wrong')}
        n = sum(tot.values())
        print(f'{arm:22} ' + '  '.join(f'{s}: {v["correct"]}/{v["partial"]}/{v["wrong"]}' for s, v in suites.items()) +
              f'  | all {tot["correct"]}/{tot["partial"]}/{tot["wrong"]} non-wrong {n - tot["wrong"]}/{n}')
    (work / 'grading' / 'scores.json').write_text(json.dumps(tab, indent=1))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['prepare', 'grade', 'score'])
    ap.add_argument('--work-dir', required=True)
    ap.add_argument('--arms', nargs='*')
    a = ap.parse_args()
    w = Path(a.work_dir).expanduser()
    {'prepare': lambda: prepare(w, a.arms), 'grade': lambda: grade(w), 'score': lambda: score(w)}[a.cmd]()
