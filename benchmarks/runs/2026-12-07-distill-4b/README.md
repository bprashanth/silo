# 2026-12-07: distilling the 9B into small models for `idli ask` (Qwen3.5-4B, Nemotron-3.5-Bolt-E2B)

**Question.** Can a model small enough for a Raspberry Pi 5 or an 8 GB Mac replace the Qwen3.5-9B in `idli ask`,
if we fine-tune it on the 9B's own verified work? The method is APIGen-MT style, not the xLAM model itself:
record-first questions with gold strings, rejection-sampled teacher runs, then LoRA SFT on every model call.

**Answer on this eval.**
- **Quality:**
  - The distilled Qwen3.5-4B (Q4_K_M, 2.8 GB) scored on par with the 9B Q4 (5.3 GB): 62 vs 55 of 87 turns non-wrong.
    Case by case it was better on 18, worse on 12. That is not enough to call it better.
  - Tuning made it clearly better than the untuned 4B.
  - The distilled Bolt-E2B also reached the 9B's level (51 non-wrong), from a much lower start (34), but it is
    clearly behind the distilled 4B.
- **Fit:** both fit a Pi 5 or an 8 GB Mac by memory.
- **Speed:** on CPU alone (a 4-core proxy) a turn takes minutes, so a Pi needs a smaller prompt or an
  accelerator before this is usable in chat. A Mac's GPU was not measured.

## Setup

- **Code:** branch `xham_3b` from `2ac766b`.
  - New: `benchmarks/distill/` and this directory.
  - Opt-in hooks in `core/lib/recstore.py` (`IDLI_CALL_TRACE`, `IDLI_NINE_TEMPERATURE`), both off by default.
  - `run_shootout.py` now takes per-arm `extra_args`.
  - Production `idli-9b` (port 8291) was not touched.
- **Pipeline:** `idli ask --mapper nine_compressed --judge nine_compressed`, `IDLI_CHIPS=0`, rerank on.
- **Serving:** llama.cpp `server-cuda13`, the 26 Nov Jetson flags (`-c 8192 -np 1 -fa on`, q8_0 KV cache, no
  vision tower).
  - Qwen arms use `qwen35-midsystem.jinja` with thinking off.
  - Bolt arms use their own template plus `--reasoning-budget 0` (see Snags).
- **Teacher:** Qwen3.5-9B Q5_K_M on its own port (8297).
- **Students:**
  - Qwen3.5-4B (same family and tokenizer as the teacher).
  - NVIDIA Nemotron-3.5-Bolt-E2B: a Gemma-4-E2B derivative, about 2B effective / 5B total parameters, OpenMDW
    license.
- **Hardware:** DGX (GB10, aarch64, 121 GB unified memory).

## Data (benchmarks/distill)

1. **`make_questions.py`** builds 1,970 questions from sampled records:
   - 558 WhatsApp, 500 Drive files, 434 sheet lookups, 107 sheet counts, 300 mail, and 71 dev-bank tasks.
   - For each record, the teacher writes the question a person would ask. The record supplies gold strings
     (subject, file name, sheet value plus key, message text) that must appear in what idli shows or says.
   - Records named in any eval bank are skipped.
   - WhatsApp targets come from `wa-test` messages absent from the eval WhatsApp store.
2. **`run_teacher.py`** runs the real `idli ask` on private store copies and traces every model call.
   - A turn passes on no command error, no mapper failure, no dropped reply, valid JSON on every call and gold
     present.
   - A failed turn is retried at temperature 0.7, then 0.9.
   - Result: 1,182 of 1,970 first turns passed (60%).
     - By source: dev 70/71, WhatsApp 453/558, Drive files 311/500, sheet counts 71/107, mail 123/300, sheet
       lookups 154/434 (mostly command errors).
3. **`train_lora.py --build`** turned the passing runs into 2,221 training examples:
   - 1,111 planner calls ("mapper"), 1,081 reply-wording calls ("compose"), 21 judge calls and 8 others.
   - Dropped: 116 plans that a repair round replaced, and 90 turns with malformed hot-sampled commands.
   - Gaps: there are no calendar targets, and few definition, yes-card or refusal examples beyond the 71 dev
     tasks.

## Training

- **LoRA:** r=32, alpha 64, on every linear layer of the language model; 2 epochs, lr 1e-4, effective batch 16.
  Loss is on the answer only.
- **Qwen3.5-4B** uses the serving template.
  - Held-out loss: 0.58 before → 0.26 after epoch 1 → 0.28 after epoch 2. The second epoch slightly overfit,
    and its adapter overwrote epoch 1's.
- **Bolt** uses its own template.
  - Held-out loss: 1.48 → 0.337 → 0.337.
- **Run time:** about 4.5 s per example with one model on the GPU, about twice that with both training at
  once. Total was about 18 h wall time, including a pause the owner asked for.
- **Packaging:** merge (on CPU), then `convert_hf_to_gguf.py` to bf16, then `llama quantize` to Q4_K_M.

## Eval and grading

- **Turns:** the same 87 frozen turns as the [26 Nov shootout](../2026-11-26-jetson-quant-shootout/README.md),
  rerun on the current code:
  - WhatsApp blind v3: 20.
  - Mixed Google and WhatsApp: 16.
  - Google owner dev: 19.
  - Google held-out: 32.
- **Grading:** blind, by `grade.py` with codex (`codex exec`), one run per suite.
  - All five arms of a case sit in one packet under letters shuffled per case; the key stays outside the
    packet.
  - The grader checks facts with read-only SQL against that suite's frozen store.
  - It gives one grade per answer, judged from the reply plus the rows shown:
    - correct: has the needed facts;
    - partial: right direction, but something is missing, buried, or it stopped at a yes card;
    - wrong: wrong facts or item, an error, no useful answer, or a needless refusal. A control question whose
      answer is not in the data is correct when it says so plainly.
  - This grader is strict, so compare arms only within this run.
  - A separate three-arm grade of the Qwen arms came out almost the same (9B 36/18/33, tuned 4B 41/17/29), so
    grading is stable across packets.

## Results (five arms graded together)

| Arm (all Q4_K_M) | File | GPU mem | WA 20 | Mixed 16 | Owner dev 19 | Held-out 32 | All 87 C/P/W | Non-wrong | Turns with CLI errors |
|---|---:|---:|---|---|---|---|---|---:|---:|
| Qwen3.5-9B | 5.29 GB | 5,353 MiB | 14/0/6 | 11/1/4 | 4/7/8 | 8/10/14 | 37/18/32 | 55 | 7 |
| **Qwen3.5-4B, distilled** | **2.78 GB** | **3,056 MiB** | 15/1/4 | 11/2/3 | 5/7/7 | 10/11/11 | **41/21/25** | **62** | **1** |
| Qwen3.5-4B, untuned | 2.78 GB | 3,056 MiB | 11/2/7 | 7/0/9 | 3/8/8 | 8/10/14 | 29/20/38 | 49 | 10 |
| Bolt-E2B, distilled | 3.42 GB | 1,834 MiB | 14/0/6 | 9/2/5 | 4/3/12 | 9/10/13 | 36/15/36 | 51 | 2 |
| Bolt-E2B, untuned (NVIDIA GGUF) | 4.09 GB | 1,936 MiB | 2/1/17 | 0/3/13 | 4/6/9 | 7/11/14 | 13/21/53 | 34 | 34 |

Case by case, scoring correct = 2, partial = 1 and wrong = 0, with a two-sided sign test:

| Comparison | Better | Worse | p |
|---|---:|---:|---:|
| Distilled 4B vs 9B | 18 | 12 | 0.36 |
| Distilled Bolt vs 9B | 15 | 21 | 0.41 |
| Distilled 4B vs distilled Bolt | 19 | 7 | 0.03 |
| Distilled vs untuned 4B | 20 | 7 | 0.02 |
| Distilled vs untuned Bolt | 33 | 14 | 0.008 |

Other observations:
- **WhatsApp evidence found (of 16):** 9B 12, distilled 4B 13, distilled Bolt 13, untuned 4B 7, untuned Bolt 2.
- **Reply wording:** the distilled Bolt fell back to the raw rows instead of a worded reply on 9 of 51 Google
  turns, against 3–4 for the Qwen arms.
- **Bolt GPU memory** is low because llama.cpp keeps its per-layer embeddings in host memory: process RSS was
  about 3.4–3.8 GiB.

## Fit and speed on small devices

**Memory:** the distilled 4B needs about 3 GiB including the 8k KV cache, and Bolt about the same in total.
Either fits a Pi 5 (8 or 16 GB) or an 8 GB Mac, leaving room for DuckDB and the OS.

**CPU speed proxy:** `llama bench`, CPU only, 4 threads pinned to the GB10's Cortex-A725 cores (2.8 GHz), Q4_K_M
(`~/.local/share/silo-distill/cpu_bench_4core.txt`):

| Model | Reading a 512-token prompt | Reading a 4,096-token prompt | Writing |
|---|---:|---:|---:|
| 9B | 19.4 tok/s | 14.3 tok/s | 6.6 tok/s |
| distilled 4B | 34.5 tok/s | 21.1 tok/s | 12.2 tok/s |
| distilled Bolt | 27.9 tok/s | 8.8 tok/s | 19.6 tok/s |

**What that means per turn:**
- A planner prompt is about 20k characters (roughly 5k tokens). Only about 9.5k characters of it, the system
  prompt and the start of the menu, are the same from call to call and so can be reused from llama.cpp's
  prompt cache.
- On this proxy the 4B needs about 2–4 minutes per turn, mostly reading the prompt.
- A Pi 5 has slower cores (Cortex-A76) and much lower memory bandwidth, so treat these numbers as a best case.
- Bolt writes faster, but reads long prompts more slowly on CPU.

**Conclusion:** without an accelerator, a Pi is not interactive with today's prompt. A Mac would run these
models on its GPU through Metal, which reads prompts far faster than these CPU cores; that was not measured
here.

## Snags (recorded so they are not repeated)

- **Missing tensors after merging the 4B.** The merged model lacked Qwen3.5's `mtp.*` next-token-prediction
  tensors. The model class used for merging (`AutoModelForCausalLM`) does not load them, but the config
  declares them, so llama.cpp refused the GGUF (`blk.32.attn_norm.weight not found`). `merge()` now copies the
  untouched base tensors back.
- **GPU out of memory with memory free.** GB10 unified memory: after writing large GGUFs, the page cache left
  about 7 GB "free", and CUDA init failed with OUT_OF_MEMORY although 49 GB was "available".
  `sync; echo 3 > /proc/sys/vm/drop_caches` fixed it.
- **Bolt spent its reply budget thinking.** With a `json_schema` response format, llama.cpp let Bolt open its
  thought channel even with `enable_thinking=false`. The reply step's 220 tokens ran out inside it, so the reply
  step failed on 33 of 51 Google turns.
  - The first Bolt eval was discarded and both Bolt arms were rerun with `--reasoning-budget 0`.
  - Anyone serving Bolt for idli needs this flag.
- **Latency in the eval is not clean.** The Qwen arms ran while Bolt trained on the same GPU, so median
  latencies from the eval are not speed numbers. Use the CPU table above.

## Limitations

- **Same Google account.** The Google training store (`silo-smoke`) is the same account as the Google eval
  store. Questions and records differ, but the menu, folder names and people are the same. The WhatsApp data
  was split by message. A claim that this generalizes to another person's account needs a second account.
- **Single runs.** This is one grading pass and one training run, with no seeds varied. A 7-point gap in
  non-wrong answers sits inside the noise the case-by-case comparison shows.
- **Thin coverage.** Calendar, definitions, yes cards and refusals are thin in the training data, and the eval
  has few of them.
- **Speed is a proxy.** It was measured on DGX CPU cores, not on a Pi or a Mac.

## Reproduce

```
V=~/.local/share/silo-distill/.venv/bin/python   # uv-managed Python 3.12 (Triton needs headers)
$V benchmarks/distill/make_questions.py ...                         # -> q_v1.jsonl
$V benchmarks/distill/run_teacher.py --questions q_v1.jsonl --out ~/.local/share/silo-distill/run_v1 --workers 8
$V benchmarks/distill/train_lora.py --build ~/.local/share/silo-distill/run_v1 --sft ~/.local/share/silo-distill/sft_v1.jsonl
$V benchmarks/distill/train_lora.py --sft .../sft_v1.jsonl --out /mnt/seagate/io-models/distill/adapter-4b-v1
$V benchmarks/distill/train_lora.py --sft .../sft_v1.jsonl --base /mnt/seagate/io-models/Nemotron-3.5-Bolt-E2B-BF16 \
    --template model --out /mnt/seagate/io-models/distill/adapter-bolt-v1
CUDA_VISIBLE_DEVICES= $V benchmarks/distill/train_lora.py --merge ADAPTER --base BASE --out MERGED
# then convert_hf_to_gguf.py MERGED --outtype bf16, and `llama quantize ... Q4_K_M`
core/.venv/bin/python benchmarks/runs/2026-12-07-distill-4b/run_eval.py --work-dir ~/.local/share/silo-distill/eval \
    --arms qwen35_9b_q4 qwen35_4b_base_q4 qwen35_4b_ft_q4 bolt_e2b_q4 bolt_e2b_ft_q4
python3 benchmarks/runs/2026-12-07-distill-4b/grade.py prepare|grade|score --work-dir ~/.local/share/silo-distill/eval [--arms ...]
```

## Private inputs and outputs (outside Git)

- **`~/.local/share/silo-distill/`:**
  - `q_v1.jsonl`, `run_v1/` (teacher runs and traces), `sft_v1.jsonl`.
  - The training logs.
  - `eval/arms/<arm>/` (answers per arm).
  - `eval/grading/` (packets, `key.json`, `grades.json`, `scores.json`).
  - `eval/grading_qwen_only/` (the three-arm check).
  - `eval/old_bolt_thinking/` (the discarded Bolt run).
  - `cpu_bench_4core.txt`.
- **`/mnt/seagate/io-models/distill/`:**
  - Adapters: `adapter-4b-v1`, `adapter-bolt-v1`.
  - Merged models: `merged-4b-v1`, `merged-bolt-v1`.
  - GGUFs: `gguf/qwen35-4b-ft-v1-Q4_K_M.gguf`, `gguf/bolt-e2b-ft-v1-Q4_K_M.gguf`, plus the base and bf16 files.

These contain personal mail, Drive, sheet and WhatsApp content: do not commit or share them.
