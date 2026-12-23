# ARI · Autonomous Research Institute

[日本語](../README.md) · [Provider setup](providers.md) · [Test suite](../tests)

ARI is a Python toolkit for running a research protocol with one model or a team of models. It records the plan, computes or imports evidence locally, requests two separate reviews and links the final interpretation to the underlying comparisons.

**Why keep every comparison?** In a synthetic calibration study, the adaptive correction beats the raw sensor in two batches. Against a simple offset in batch B, it increases absolute error by 0.423 °C on average. Dropping the last comparison would change the story. ARI requires the editor to cite every planned comparison before finalizing a report.

![A report showing three gains and one adverse result](preview.png)

## Reproduce the example

Use Python 3.11 or newer from the repository root. The runtime uses only the standard library.

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/sensors
python -m ari verify runs/sensors --data examples/sensors.csv
```

Open `runs/sensors/report.html`. The finding is `mixed` because some effects clear the positive margin and another clears the negative margin. The separate review decision is `limited`. Offline mode uses scripted prose and makes zero model calls.

| Mode | Plan | Input | What ARI does |
| --- | --- | --- | --- |
| Paired measurements | [Sensors](../examples/sensors.json) | [CSV](../examples/sensors.csv) | Checks paired mean gains against column totals, then bootstraps pairs within each batch |
| Higher is better | [Materials](../examples/materials.json) | [CSV](../examples/materials.csv) | Reverses the sign convention to keep positive gains favorable |
| External estimates | [Telescope](../examples/astronomy.json) | [JSON](../examples/estimates.json) | Checks coverage and applies thresholds to reported intervals. Upstream estimates remain unverified |
| Source synthesis | [Urban ecology](../examples/ecology.json) | [JSON](../examples/observations.json) | Preserves attributed, conflicting observations without voting or pooling |

All examples are synthetic. The paired analysis assumes independent units within a stratum. Its exploratory 95% percentile intervals use 2,000 resamples with seed 0 and no multiplicity adjustment. Supply domain-specific estimates when this design is inappropriate.

## Run with models

Edit [the example team](../examples/team.json) to match your model server. Assign all four roles to one provider or mix providers. See [configuration and data handling](providers.md) before enabling calls.

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/live --team examples/team.json --allow-models
```

- The planner receives the study and any handoff before analysis. For a single live run, omit `hypothesis`, `rival` and `falsifier` together to ask the planner to propose them.
- Methods and reproducibility reviewers receive the same evidence in separate concurrent requests. The more restrictive decision wins. A negative result alone does not invalidate a study.
- The editor receives both critiques and must return a complete set of valid evidence IDs. Citation validation checks the ID list. Human readers still need to assess the text.
- Paired CSV rows remain local. Plans, aggregate results, submitted source summaries, imported estimates, previous answers and follow-up context can reach the selected providers. Review sensitive material and permissions before use.

## Repeat, inspect and test

```sh
python -m ari series examples/sensors.json examples/sensors.csv examples/sensors-next.csv -o runs/series
python -m ari status runs/series/round-002
python -m ari list runs/series --search calibration
python -m unittest discover -s tests -v
```

`series` fixes a study and its input sequence before the first call. A follow-up inherits the previous result fingerprint, limitations and next question. An `invalid` decision halts the series. Use `run --parent PATH` for a revised study in a fresh directory.

Pause with `--until plan`, `--until evidence` or `--until reviews`. Resume with the same settings and output directory, omitting `--until`. Saved responses are checked and reused. A call lost before its response was saved may be billed again on retry.

`verify` checks file fingerprints and rebuilds the record and report using the original implementation. `--data` also reruns the local analysis. These hashes detect accidental changes. Anyone able to rewrite the entire archive could recompute them. A successful replay alone cannot establish independent replication.

A local smoke test combined Qwen2.5 Instruct 1.5B with 0.5B for the reproducibility review, using structured decoding. All roles completed and the numeric replay matched. A reviewer still misinterpreted a loss. Treat the report as exploratory and inspect the evidence directly.

Generative AI assisted development. The public examples and accompanying reports use invented measurements and summaries.
