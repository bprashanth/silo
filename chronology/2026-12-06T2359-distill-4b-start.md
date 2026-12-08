# 2026-12-06 23:59 IST: distilling the 9B into a 4B for small devices (xham_3b branch)

## What the owner wanted

The owner read the APIGen-MT paper (Salesforce, NeurIPS 2025 Datasets and Benchmarks; xLAM-2-fc-r models).
Its claim: small models fine-tuned on verified, multi-turn tool-use data beat much larger general models.
After a first read, the owner asked us to test it for real here. Fine-tune the largest model that fits a
Raspberry Pi or a small Mac on the data we have. Check whether it can replace the 9B in `idli ask`, without
touching the working 9B.

## What we decided first

- **Not xLAM-2-3B itself.** It is trained for JSON function calls against API schemas (BFCL, τ-bench). Our
  9B writes `idli` command lines and SQL, judges records and words the replies. Our 26 Nov shootout had
  already ruled out untuned 4B-class models: Qwen3.5-4B scored 53% non-wrong with 28 CLI errors, against 77%
  and 5 errors for the 9B
  ([run](../benchmarks/runs/2026-11-26-jetson-quant-shootout/README.md)). The transferable idea is the
  paper's *method*: verified task blueprints and rejection-sampled trajectories, then fine-tuning.
- **Student: Qwen3.5-4B.** It is the same family and tokenizer as the 9B, and it has a measured untuned
  baseline. At Q4_K_M it is 2.78 GB, so it fits an 8 GB Mac or a Raspberry Pi 5 (8/16 GB) with room to
  spare.
- **Teacher: the 9B (Q5_K_M) on its own port (8297, `idli-distill-teacher`).** Production `idli-9b` on 8291
  is untouched.

## How the data is made

All of this lives in `benchmarks/distill/`:

1. `make_questions.py` works record-first, APIGen-MT reversed. It samples a WhatsApp message, an email, a
   Drive file (by its card) or a sheet row/count. The teacher writes the question a person would type. The
   record gives the gold strings that must appear in what idli shows or says.
   - Records named in any eval bank are skipped.
   - WhatsApp targets come only from `wa-test` messages whose text is absent from the eval WhatsApp store:
     720 of 1,446.
   - Dev-bank tasks (`tasks_dev`, `tasks_signal_dev`, `tasks_wa_groups_dev`) are added as they are, with no
     gold.
   - v1 has 1,970 questions: 558 WhatsApp, 500 Drive, 434 sheet lookups, 107 sheet counts, 300 mail and
     71 dev-bank tasks.
2. `run_teacher.py` runs the real `idli ask` against a private copy of each training store: Google
   (`silo-smoke`), WhatsApp (`wa-test`), or both merged. It traces every model call through a new opt-in
   hook (`IDLI_CALL_TRACE`, plus `IDLI_NINE_TEMPERATURE` for sampling; both are off by default in
   `core/lib/recstore.py`).
   - A turn passes on no errors, no mapper failure, no dropped reply, and the gold present. A failed turn is
     retried at temperature 0.7, then 0.9.
   - The smoke run passed 12 of 23. The full run passed about 78% of first turns early on.
3. `train_lora.py` builds the training set, trains and merges.
   - It turns each kept call into an example, rendered with the exact chat template llama.cpp serves
     (`qwen35-midsystem.jinja`, thinking off).
   - It drops plans that a repair round replaced, and hot samples with malformed commands.
   - LoRA is r=32 on every linear layer of the language model; the loss is on the answer only (logits for
     the answer positions only).
   - The venv is `~/.local/share/silo-distill/.venv`, with uv-managed Python so Triton and the FLA kernels
     build. Weights and GGUFs are on `/mnt/seagate/io-models/` (exFAT, so no venv there).

## How it will be judged

`benchmarks/runs/2026-12-07-distill-4b/` reruns the 26 Nov shootout's 87 turns on the current code, with
the same suites, frozen stores and Jetson-style llama.cpp flags. There are three arms: the 9B Q4_K_M, the
untuned 4B Q4_K_M and the distilled 4B Q4_K_M. `grade.py` grades blind with codex: answers go under
per-case shuffled letters, facts are checked with read-only SQL, and the key is kept apart. To calibrate
the grader, we re-grade the 26 Nov 9B-Q4 and 4B-Q5 answers and compare with the original grades.

## Open

- The Google training store is the same account as the Google eval store. Different questions and records
  are used, but the student sees the same menu, so a store-level generalization claim needs another account.
- Speed on a real Pi or Mac is not measured. A Pi CPU processes a ~4.5k-token prompt slowly, so prompt
  caching of the menu prefix will matter.
