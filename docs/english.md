# ARI · Autonomous Research Institute

**[Try the interactive demo →](https://yoshida223361.github.io/ARI/)** · Japanese interface · No download, sign-in or API key required

[日本語](../README.md) · [Offline demo](../demo/README.md) · [Provider setup](providers.md) · [Experiment protocol](../bench/PREREGISTRATION.md) · [Results](benchmark.md)

ARI is a Python toolkit for checking whether a research report agrees with its evidence. An analyst can trace a conclusion to each comparison, inspect dissenting reviews, and run a follow-up with the previous result on record.

**A report can cite every source and still get the conclusion wrong.** In a synthetic calibration example, a new method beats the raw sensor in both batches. Against a simple offset in batch B, absolute error increases by 0.423 °C. The original validator accepted a deliberately false statement that all four comparisons improved when it included all four IDs. ARI now builds the numerical conclusion from checked, structured claims and labels the model's prose as unverified.

**Who did what.** The owner reports leading the original concept, requirements and research organization design. The owner asked for the regression to be reproduced, repeated comparisons on separate tasks and reporting of failures. Generative AI wrote all the code. AI also designed implementation details, wrote the tasks, specified scoring rules, ran the experiments and prepared the documentation. [Attribution](human-ai-collaboration.md)

[![Replay of the adverse fourth comparison](replay.png)](https://yoshida223361.github.io/ARI/)

## Explore a study

[Open the demo](https://yoshida223361.github.io/ARI/) or use `demo/index.html` in the extracted repository for offline access. The demo replays five saved synthetic studies, including a deliberately misleading statement. It uses scripted reviews and does no live inference.

To recompute the example, use Python 3.11+ from the repository root. The runtime and offline checks use the standard library.

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/checked
python -m ari verify runs/checked --data examples/sensors.csv
python -m unittest discover -s tests -v
python -m bench.analysis
```

Open `runs/checked/report.html`. The finding is `mixed` because one comparison crosses the adverse threshold while others improve. The review decision is `limited`, indicating exploratory use. The last command checks the saved model decisions and reconstructs the aggregates without loading models.

## What changed in the experiments

- **Injected errors.** Among 720 incorrect submissions, the original editor check caught 60 and the current one caught 240 on the same text and citation fields. With an additional machine-readable submission table, the combined check caught 600. Both prose-only error families escaped detection in all 120 cases. All 720 controls passed. This grid measures consistency on designed faults. [Breakdown](numeric.md)
- **Model decisions.** Across 100 synthetic English questions and three seeds, using four roles lowered accuracy relative to a single direct answer in both small local models. Qwen2.5 went from 59.7% to 52.0% and SmolLM2 from 56.7% to 51.7%. Neither paired comparison reached 5% significance after Holm correction. These were constrained binary decisions by one model per condition. They do not measure end-to-end scientific merit.
- **Complete studies.** On four public examples and three seeds, the original and enhanced CLIs each completed and verified 10 of 12 attempts with Qwen. In a separate integration check, routing reproducibility to SmolLM2 and other roles to Qwen completed 3 of 4 studies. Failures are included in the [traces](../bench/raw).
- **Workflow selection.** Skipping the editor when reviewers agreed saved 25 of 144 calls on validation, but false acceptances rose from zero to five. The original policy rejected every valid claim in that partition as well. The candidate stayed on hold. [Decision record](../bench/results/selection.json)

![Paired changes in accuracy on the 100-question test](comparison.svg)

## Scope

ARI supports paired measurements, imported estimates with intervals and the synthesis of supplied source summaries. Two reviewers receive separate requests. Their errors may still be correlated. Model calls require an explicit team configuration and opt-in. Even aggregates or source summaries can disclose sensitive information. Check [what is sent and when charges can apply](providers.md).

`series` keeps the study fixed. For synthetic paired studies, `explore` chooses bounded follow-ups from the preceding evidence. The operator supplies the inputs, allowed methods and budget. Scientific interpretation and deployment decisions remain human responsibilities. ARI grew out of a private horse-racing analysis system. Its operating figures are excluded from ARI's results.

[Architecture](architecture.md) · [Reproduction](reproduction.md) · [Limitations](limitations.md) · [Changes](../CHANGELOG.md)
