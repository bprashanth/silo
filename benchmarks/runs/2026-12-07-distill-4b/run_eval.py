"""Distilled 4B vs. untuned 4B vs. the 9B, on the same 87 frozen turns as the 26 Nov shootout.

Reuses the shootout runner (same suites, same frozen stores, same Jetson-style llama.cpp flags: -c 8192 -np 1,
q8_0 KV cache, no vision tower) on the current code. The banks and base stores are copied from the 26 Nov work
dir; nothing in them was used to make training data (see benchmarks/distill/make_questions.py).

  core/.venv/bin/python benchmarks/runs/2026-12-07-distill-4b/run_eval.py --work-dir ~/.local/share/silo-distill/eval \
      --arms qwen35_9b_q4 qwen35_4b_base_q4 qwen35_4b_ft_q4
"""
import argparse
import importlib.util
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOOT = HERE.parent / '2026-11-26-jetson-quant-shootout' / 'run_shootout.py'
OLD = Path.home() / '.local/share/silo-owner-pilot/jetson-shootout-2026-11-26'

spec = importlib.util.spec_from_file_location('run_shootout', SHOOT)
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

rs.ARMS.update({
    'qwen35_4b_base_q4': {'label': 'Qwen3.5-4B-Q4_K_M, untuned', 'ctx': 8192, 'qwen35_template': True,
                          'gguf': 'distill/gguf/qwen35-4b-base-Q4_K_M.gguf'},
    'qwen35_4b_ft_q4': {'label': 'Qwen3.5-4B-Q4_K_M, distilled from the 9B (v1)', 'ctx': 8192, 'qwen35_template': True,
                        'gguf': 'distill/gguf/qwen35-4b-ft-v1-Q4_K_M.gguf'},
    # NVIDIA Nemotron-3.5-Bolt-E2B (Gemma-4-E2B derivative, ~2B effective): its own jinja; idli sends
    # enable_thinking=false on every call
    'bolt_e2b_q4': {'label': 'Nemotron-3.5-Bolt-E2B Q4_K_M (NVIDIA build), untuned', 'ctx': 8192,
                    'qwen35_template': False, 'gguf': 'distill/gguf/Nemotron-3.5-Bolt-E2B-Q4_K_M.gguf',
                    'extra_args': ['--reasoning-budget', '0']},
    'bolt_e2b_ft_q4': {'label': 'Nemotron-3.5-Bolt-E2B Q4_K_M, distilled from the 9B (v1)', 'ctx': 8192,
                       'qwen35_template': False, 'gguf': 'distill/gguf/bolt-e2b-ft-v1-Q4_K_M.gguf',
                       'extra_args': ['--reasoning-budget', '0']},
})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work-dir', required=True)
    ap.add_argument('--arms', nargs='+', required=True)
    ap.add_argument('--ft-gguf', help='override the distilled arm GGUF (path under /mnt/seagate/io-models)')
    a = ap.parse_args()
    if a.ft_gguf:
        rs.ARMS['qwen35_4b_ft_q4']['gguf'] = a.ft_gguf
    work = Path(a.work_dir).expanduser()
    work.mkdir(parents=True, exist_ok=True)
    for name in ('wa_blind_v3.json', 'mixed_google_wa.json'):
        if not (work / name).is_file():
            shutil.copy2(OLD / name, work / name)
    for base in ('base_wa', 'base_google', 'base_mixed'):
        if not (work / base / 'store.duckdb').is_file():
            (work / base).mkdir(parents=True, exist_ok=True)
            shutil.copy2(OLD / base / 'store.duckdb', work / base / 'store.duckdb')
    sys.argv = [str(SHOOT), '--work-dir', str(work), '--arms', *a.arms]
    rs.main()


if __name__ == '__main__':
    main()
