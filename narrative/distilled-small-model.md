# Can a small model replace the 9B in `idli ask`?

*Agent-written field note, 8 Dec 2026. It covers the
[start](../chronology/2026-12-06T2359-distill-4b-start.md) and
[results](../chronology/2026-12-08T1100-distill-4b-results.md) chronology entries and the
[run note](../benchmarks/runs/2026-12-07-distill-4b/README.md).*

## The question

`idli ask` runs every model call through Qwen3.5-9B. The 26 Nov shootout showed it fits an 8 GB Jetson at Q4. It
also showed that untuned 4B-class models were clearly worse: they made many more command errors and gave many
more wrong answers. The owner read the APIGen-MT paper (the method behind Salesforce's xLAM-2 models). It claims
that small models fine-tuned on verified tool-use data beat much larger general ones. The owner asked us to test
that claim here, aiming at a Raspberry Pi or a small Mac.

## What we did

We did not use xLAM itself, which is trained for a different output format. We used the paper's method on our
own pipeline:

1. **Write questions backwards from records.** We picked real records (a WhatsApp message, an email, a Drive
   file, a sheet row) and had the 9B write the question a person would ask. The record gives strings that a
   correct answer must show.
2. **Keep only the 9B's verified work.** We ran the real `idli ask` with the 9B and kept only the turns that
   ran cleanly and showed the gold. A failed turn was retried hotter. 60% of first turns passed.
3. **Fine-tune small models on every model call in those turns.** That is 1,111 command plans and 1,081 reply
   wordings, used to train Qwen3.5-4B and NVIDIA's Nemotron-3.5-Bolt-E2B.

## What the evidence supports

- **On our 87-turn blind eval, the distilled 4B (2.8 GB) is on par with the 9B (5.3 GB).**
  - It had 62 non-wrong answers against 55, and was better on 18 cases and worse on 12. That is not enough to
    call it better, but it is clearly not worse.
  - Its biggest change is in command writing: 1 turn with a CLI error, against 7 for the 9B and 10 for the
    untuned 4B. The menu syntax is what the training data teaches best.
- **Fine-tuning is what makes small models viable here.**
  - It took the 4B from 49 to 62 non-wrong.
  - It took Bolt from 34 to 51. Bolt also went from 2 to 14 correct out of 20 on WhatsApp.
- **The 4B is the better student.** The distilled 4B beats the distilled Bolt clearly. Bolt also needs a
  serving flag (`--reasoning-budget 0`); without it, it spends its reply budget thinking.
- **Both fit a Pi 5 or an 8 GB Mac by memory,** at about 3 GiB.

## What is still uncertain

- **Generalization.** The training questions came from the same Google account the eval uses, with different
  records and questions. A second account is the real test.
- **Speed on a Pi.** On a 4-core CPU proxy, the 4B reads only about 20–35 tokens a second. The planner prompt
  is about 5k tokens, and only about half of it is a stable prefix that can be cached, so a turn takes minutes.
  A Pi 5 is slower than the proxy.
  - The quality result does not settle speed. A Pi needs a much smaller or more cacheable prompt, or an
    accelerator.
  - A Mac's GPU should be much faster, but we did not measure it.
- **Coverage.** Calendar, definitions, yes cards and refusals were barely in the training data and are thin in
  the eval.
- **Repeatability.** We ran one training run per model and one grading pass.

## What would change the decision

A rerun on a second account that holds the result would make the distilled 4B a real candidate for small-device
deployments. So would a measured Mac latency of a few seconds per turn. The open cost is upkeep: when the
mapper prompt or the menu changes materially, the teacher run and training must be repeated (about a day of DGX
time).
