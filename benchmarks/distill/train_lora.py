"""LoRA a small Qwen3.5 on the teacher's verified model calls, then merge for GGUF conversion.

Every kept call is one example: the exact messages idli sent, rendered with the same chat template llama.cpp
serves (qwen35-midsystem, thinking off), and the teacher's JSON answer as the target. Loss is on the answer only.

  build:  python train_lora.py --build RUN_DIR [RUN_DIR...] --sft sft.jsonl
  train:  python train_lora.py --sft sft.jsonl --base /mnt/seagate/io-models/Qwen3.5-4B-HF --out ADAPTER
  merge:  python train_lora.py --merge ADAPTER --base ... --out MERGED
"""
import argparse
import hashlib
import json
import math
import random
import re
import time
from collections import Counter
from pathlib import Path

TEMPLATE = '/mnt/seagate/io-models/idli9b-bench/templates/qwen35-midsystem.jinja'


def call_kind(c):
    sys = c['messages'][0]['content'] if c['messages'][0]['role'] == 'system' else ''
    if 'commands' in json.dumps(c.get('schema', {})):
        return 'mapper'
    if sys.startswith('You are Idli, answering'):
        return 'compose'
    if 'label' in json.dumps(c.get('schema', {})) or 'answer' in json.dumps(c.get('schema', {})):
        return 'judge'
    return 'other'


REPAIR = 'Your commands for this request failed'


def clean_plan(out):
    """A plan whose every command is a well-formed idli line (hot samples can pass with junk in a flag)."""
    import shlex
    try:
        cmds = json.loads(out).get('commands', [])
        for c in cmds:
            toks = shlex.split(c)
            if not toks or toks[0] != 'idli' or any(re.search(r'[\]}]\s*[{\]}]|^\W+$', t) for t in toks[1:]):
                return False
        return True
    except Exception:
        return False


def build(runs, sft):
    rows, seen, dropped = [], set(), Counter()
    for run in runs:
        for line in open(Path(run) / 'results.jsonl'):
            r = json.loads(line)
            for t in r['turns']:
                if not t or t['result'] != 'pass':
                    continue
                calls = t['calls']
                kinds = [call_kind(c) for c in calls]
                if any(k == 'mapper' and not clean_plan(c['out']) for c, k in zip(calls, kinds)):
                    dropped['junk_plan_turn'] += 1
                    continue
                keep = []
                for i, c in enumerate(calls):  # a plan that a repair round replaced was wrong: drop it
                    nxt = next((d for d, k in zip(calls[i + 1:], kinds[i + 1:]) if k == 'mapper'), None)
                    if kinds[i] == 'mapper' and nxt and REPAIR in nxt['messages'][-1]['content']:
                        dropped['repaired_plan'] += 1
                        continue
                    keep.append(c)
                for c in keep:
                    key = hashlib.sha1(json.dumps(c['messages'], sort_keys=True).encode()).hexdigest()
                    if key in seen:  # the same call (e.g. a judge on the same record) once only
                        continue
                    seen.add(key)
                    rows.append({'messages': c['messages'], 'out': c['out'], 'kind': call_kind(c),
                                 'src': r['kind'], 'id': r['id']})
    random.Random(3).shuffle(rows)
    with open(sft, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print('dropped', dict(dropped))
    print(len(rows), 'examples ->', sft, dict(Counter(r['kind'] for r in rows)), dict(Counter(r['src'] for r in rows)))


def train(sft, base, out, epochs, lr, r_lora, cap, accum, val_frac, template):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, get_peft_model
    tok = AutoTokenizer.from_pretrained(base)
    tmpl = open(template).read() if template != 'model' else None  # 'model': the student's own chat template
    model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.bfloat16, device_map='cuda')
    skip = ('vision', 'visual', 'audio', 'lm_head', 'embed')
    targets = sorted(n for n, m in model.named_modules()
                     if isinstance(m, torch.nn.Linear) and not any(k in n for k in skip))
    print('LoRA targets:', len(targets), sorted({t.split('.')[-1] for t in targets}), flush=True)
    model = get_peft_model(model, LoraConfig(r=r_lora, lora_alpha=2 * r_lora, lora_dropout=0.05,
                                             target_modules=targets, task_type='CAUSAL_LM'))
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model.print_trainable_parameters()

    def encode(r):
        prompt = tok.apply_chat_template(r['messages'], chat_template=tmpl, tokenize=False,
                                         add_generation_prompt=True, enable_thinking=False)
        if tmpl:  # qwen35-midsystem: the answer then <|im_end|>
            target = r['out'] + '<|im_end|>'
        else:  # whatever the student's own template puts after an assistant answer
            full = tok.apply_chat_template(r['messages'] + [{'role': 'assistant', 'content': r['out']}],
                                           tokenize=False, enable_thinking=False)
            assert full.startswith(prompt), 'template renders history differently from the prompt'
            target = full[len(prompt):]
        pi = tok(prompt, add_special_tokens=False).input_ids
        ti = tok(target, add_special_tokens=False).input_ids
        if len(pi) + len(ti) > cap:  # keep the answer whole; cut the middle of the prompt
            keep = cap - len(ti)
            pi = pi[:keep // 2] + pi[-(keep - keep // 2):]
        return pi + ti, ti

    def lm_loss(ids, ti):  # logits for the answer positions only: the full vocab x prompt would not fit
        n = len(ti)
        logits = model(input_ids=torch.tensor([ids]).cuda(), logits_to_keep=n + 1).logits[0, :-1].float()
        return torch.nn.functional.cross_entropy(logits, torch.tensor(ti).cuda())

    rows = [json.loads(l) for l in open(sft)]
    enc = [encode(r) for r in rows]
    nval = max(20, int(len(enc) * val_frac))
    val, enc = enc[:nval], enc[nval:]
    print(f'{len(enc)} train / {len(val)} val examples; mean {sum(len(e[0]) for e in enc) / len(enc):.0f} tokens',
          flush=True)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
    total = epochs * len(enc) // accum
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / 30) * 0.5 * (1 + math.cos(math.pi * min(s, total) / max(total, 1))))

    def val_loss():
        model.eval()
        tot, n = 0.0, 0
        with torch.no_grad():
            for ids, labels in val:
                tot += lm_loss(ids, labels).item()
                n += 1
        model.train()
        return tot / n

    print(f'val loss before: {val_loss():.4f}', flush=True)
    model.train()
    step, t0, run = 0, time.time(), []
    for ep in range(epochs):
        random.Random(ep).shuffle(enc)
        for ids, labels in enc:
            loss = lm_loss(ids, labels) / accum
            loss.backward()
            run.append(loss.item() * accum)
            step += 1
            if step % accum == 0:
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                opt.step(); sched.step(); opt.zero_grad()
            if step % 100 == 0:
                print(f'ep{ep} step{step}/{epochs * len(enc)} loss={sum(run) / len(run):.4f} '
                      f'lr={sched.get_last_lr()[0]:.2e} {time.time() - t0:.0f}s', flush=True)
                run = []
        print(f'epoch {ep} val loss: {val_loss():.4f}', flush=True)
        model.save_pretrained(out)
    tok.save_pretrained(out)
    print('adapter saved ->', out, flush=True)


def merge(adapter, base, out):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import PeftModel
    model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.bfloat16)
    model = PeftModel.from_pretrained(model, adapter).merge_and_unload()
    model.save_pretrained(out, safe_serialization=True)
    AutoTokenizer.from_pretrained(base).save_pretrained(out)
    copy_untrained(base, out)
    print('merged ->', out)


def copy_untrained(base, out):
    """Carry over language-side tensors the CausalLM class does not load (Qwen3.5's mtp.* next-token head): the
    config still declares them and llama.cpp refuses the GGUF without them. They were never trained."""
    import glob
    from safetensors import safe_open
    from safetensors.torch import save_file
    have = set()
    for f in glob.glob(f'{out}/*.safetensors'):
        with safe_open(f, 'pt') as s:
            have |= set(s.keys())
    extra = {}
    for f in glob.glob(f'{base}/*.safetensors'):
        with safe_open(f, 'pt') as s:
            for k in s.keys():
                if k.startswith('mtp.') and k not in have:
                    extra[k] = s.get_tensor(k)
    if not extra:
        return
    save_file(extra, f'{out}/model-extra.safetensors', metadata={'format': 'pt'})
    idx = Path(out) / 'model.safetensors.index.json'
    if idx.is_file():
        j = json.loads(idx.read_text())
    else:
        j = {'metadata': {}, 'weight_map': {k: 'model.safetensors' for k in have}}
    j['weight_map'].update({k: 'model-extra.safetensors' for k in extra})
    idx.write_text(json.dumps(j, indent=1))
    print('copied', len(extra), 'untrained tensors from base')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', nargs='*')
    ap.add_argument('--sft')
    ap.add_argument('--base', default='/mnt/seagate/io-models/Qwen3.5-4B-HF')
    ap.add_argument('--out')
    ap.add_argument('--merge')
    ap.add_argument('--epochs', type=int, default=2)
    ap.add_argument('--lr', type=float, default=1e-4)
    ap.add_argument('--r', type=int, default=32)
    ap.add_argument('--cap', type=int, default=8192)
    ap.add_argument('--accum', type=int, default=16)
    ap.add_argument('--val-frac', type=float, default=0.03)
    ap.add_argument('--template', default=TEMPLATE, help="chat template file, or 'model' for the student's own")
    a = ap.parse_args()
    if a.build:
        build(a.build, a.sft)
    elif a.merge:
        merge(a.merge, a.base, a.out)
    else:
        train(a.sft, a.base, a.out, a.epochs, a.lr, a.r, a.cap, a.accum, a.val_frac, a.template)
