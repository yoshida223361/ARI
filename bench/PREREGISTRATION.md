# ARI-B1 · Local protocol lock

This file fixes the evaluation before validation scoring and the final model runs. It is a local Git record, without an external timestamp or independent human registrar. Pilot and development inference have run. No final answers or item diagnostics were used to tune the workflow. A separate AI context prepared the bank. Its content is synthetic and does not represent a random sample of scientific questions.

## Frozen inputs

| Partition | Items | Reasoning clusters | SHA-256 |
| --- | ---: | ---: | --- |
| Pilot | 6 | 2 | `6ab9eb850c739e64d9deb1915ed093ef1255c11cdcd420ef082925f325dec5b6` |
| Development | 12 | 4 | `6ded17444157bd018edd0639d5f89a177fb7dd76cec9c6dfc665c78b7a95c204` |
| Validation | 12 | 3 | `046f79b486790878ea2765ce619267248df546fbe358761cadbd94aa20445471` |
| Final | 100 | 20 | `78a0d32c1eca571a4fb81ce6a4984bffe4e59856b6a5a162730ca56a4511b03e` |

The baseline checkout is `72c784bda4fff6df9ef215a4e46edf4d317ec55c`. The enhanced claim logic is at `db4e14d`. Freeze the screening implementation, runner, driver and candidate selection with this protocol. The runner sends only the evidence, claim, instructions and prior decisions allowed by the arm. No label, task ID, rationale, domain tag, cluster or error category is sent to a model. Score on a separate pass.

## Main experiment

Binary claim verification using Qwen2.5-1.5B-Instruct and SmolLM2-1.7B-Instruct, official GGUF Q4_K_M. Use node-llama-cpp 3.22.5 with Vulkan, context 4096, 4 CPU threads, temperature 0.4, grammar-constrained single-token decisions. Clear context each call. Base seeds 41, 83 and 127 plus fixed role offsets. Randomized trial order with seed 607. All arms receive identical task text and no computational tools. Independent ballots concern context access only. Calls are serialized to meter cost. No retries for a returned error.

- A gives a direct verdict. B adds self-review with the first verdict. C assigns a check type, takes two isolated reviewer votes and asks an editor to decide. A4 takes four direct samples and breaks ties with the first. These are equal-call controls, not equal input-token controls. Run these four arms for both families.
- On Qwen also run C1 without the second reviewer, CS with the first verdict shown to the auditor, and the policy selected below. CS changes both visibility and wording. This is a diagnostic comparison.
- The 6-item pilot used one seed and eight arms, 48 trials per family. The measured times of 16.6 and 28.2 seconds suggest roughly 20–30 minutes including overhead for both final matrices. Stop a process after 2,700 seconds at the next trial boundary. Pause for resource contention. Resume only unfinished keys after infrastructure interruptions. Keep failure rows. No early stop on accuracy.
- A structured assertion does not exist for most free-text questions. Do not label these ballots as complete original or enhanced ARI studies. Evaluate D, E and the deterministic G on typed inputs separately. F refers to the candidate review policy and only changes the review component. Do not invent downstream gains in other components.

## Decisions and estimands

1. RQ1. Primary contrast is C minus A in all-attempt accuracy within each family. Include B, A4, C1 and CS diagnostics. An invalid or absent response is incorrect. Report answered accuracy, coverage, refusal, completion, unjustified acceptance among all attempts and among invalid claims, and rejection of valid claims. Error detection treats invalid claims as positives. Report precision, recall, F1 and false alarms with denominators.
2. RQ2–3. On externally specified numeric contrasts, compare actual single-model checks of text against local structured checks on matched examples, and the unmodified D editor validator against E on matched injected corruptions. Use at least 1,000 mechanical cases with correct controls. Include polarity, value, unit, comparator, scope, uncertain overclaim, missing adverse evidence, nonexistent evidence, causal upgrade and citation loss. Separate prose-only, ID-only, typed-only and combined gates. Score exact structured consistency separately from scientific truth.
3. RQ4. In synthetic candidate pools instrument repeats of a previously used design/input and previously opposed hypotheses. Compare frozen selection with history, history disabled, and negative feedback disabled. Record eligible candidates, rounds completed, suppressed attempts and dead ends. Do not interpret these engineered challenges as user prevalence.
4. RQ5. Run all 12 development and 12 validation tasks with three seeds on Qwen. Register C as baseline. If two or more reviews agree, test skipping the editor for agreement. If two or more disagree, test an independent direct tiebreak on disagreements with the same fast path for agreement. Proposals are bounded workflow changes. Rank on development only. Require no increases in missing responses, false accepts or total errors and at least two fewer errors or 10% fewer calls. Resolve ties by errors, false accepts, calls and name. On validation require no increase in the three risks. Hold or reject otherwise. Freeze the decision before final inference. If C remains selected, report the identity and run the development winner or consensus as an explicitly unadopted diagnostic. No automatic production deployment.
5. RQ6. Count actual calls and model input/output tokens, record wall time including coordination but excluding model loading and warmup, median, mean, nearest-rank p95, process CPU time and sampled memory. Report any missing telemetry. Missing statistics are never zero-filled.

Average seeds within question. Preserve matching by task and seed. Resample entire reasoning clusters with replacement 10,000 times, seed 947, for percentile 95% intervals on paired differences. Report exact paired sign-flip tests over cluster totals for the two primary contrasts and the preselected policy vs C on Qwen. Holm-adjust this family of three tests, assigning p=1 for an unchanged policy. Flag a 5 percentage point accuracy change as practically material, irrespective of significance. All other contrasts are exploratory. Dependence and the small curated task bank limit population inference. Report sensitivity to first seed and dropping individual clusters. Keep the final evaluation closed to further design tuning. Any future adjustment requires new held-out tasks.
