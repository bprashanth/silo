# 2026-12-08 11:00 IST: distilled 4B matches the 9B on the idli ask eval; Bolt-E2B close behind

This follows [the start of the run](2026-12-06T2359-distill-4b-start.md). The full setup and numbers are in the
[run note](../benchmarks/runs/2026-12-07-distill-4b/README.md).

## What the owner wanted along the way

- Midway, the owner asked to also try NVIDIA Nemotron-3.5-Bolt-E2B, in parallel or afterwards. We trained it on
  the same data, at the same time as the 4B.
- The owner asked how grading works and asked for the report to describe it at a high level. They did not want
  a comparison with the 26 Nov grader.
- The owner asked why fine-tuning had not been tried before. We found no recorded decision. Three things stood
  in the way:
  - there was no verified data and no call trace;
  - prompts kept changing, and a tuned model is tied to the prompt it learned;
  - the 9B already fit the 8 GB Jetson.
- The owner needed the box once. Both training runs were paused with SIGSTOP and resumed without loss. The 4B
  finished first, then Bolt.

## What happened

- **Teacher:** 1,182 of 1,970 questions passed verification, giving 2,221 training examples (half planner
  calls, half reply wording).
- **Grader check:** re-grading the 26 Nov answers kept their ranking.
- **4B training:** held-out loss fell from 0.58 to 0.26 after one epoch. A second epoch nudged it up to 0.28.
- **Bolt training:** held-out loss fell from 1.48 to 0.34.
- **Three snags, all fixed and recorded in the run note:**
  - The merge dropped Qwen's mtp tensors, so llama.cpp refused the GGUF.
  - A full page cache caused GPU out-of-memory errors on unified memory.
  - Bolt used up its reply budget in a thinking channel whenever a JSON schema was set. Fixed with
    `--reasoning-budget 0`; the first Bolt eval was discarded.

## What we observed (87 frozen turns, blind codex grading, five arms in one packet)

| Arm | C/P/W | Non-wrong | Turns with CLI errors |
|---|---|---:|---:|
| 9B Q4 (5.3 GB) | 37/18/32 | 55 | 7 |
| distilled 4B Q4 (2.8 GB) | 41/21/25 | 62 | 1 |
| untuned 4B Q4 | 29/20/38 | 49 | 10 |
| distilled Bolt Q4 (3.4 GB) | 36/15/36 | 51 | 2 |
| untuned Bolt Q4 | 13/21/53 | 34 | 34 |

- **Distilled 4B vs the 9B:** on par. Case by case it was better on 18 and worse on 12 (p 0.36).
- **Tuning:** clearly helped both students.
- **4B vs Bolt:** the distilled 4B beats the distilled Bolt (19 better, 7 worse, p 0.03).
- **Expectations:** before the results we wrote down that matching the 9B would be a surprise. It matched.
  Fewer command errors was the expected win, and it came (1 turn against 7).
- **Speed:** on a 4-core CPU proxy, a turn takes minutes, mostly spent reading the ~5k-token planner prompt. So a
  Pi needs a shorter prompt, better prompt caching or an accelerator. A Mac's GPU was not measured.

## Open

- **Second account.** The Google training and eval data share one account. Confirm on a second account before
  claiming the result generalizes.
- **Training choices:** keep a per-epoch adapter and try one epoch. Add calendar, definition and refusal targets.
- **Real hardware.** Measure on a real Pi 5 and an 8 GB Mac. Work out how much of the menu prompt can be made a
  stable, cacheable prefix.
- **Owner decision:** whether to pilot the distilled 4B in place of the 9B on a small device (see the review
  queue).
