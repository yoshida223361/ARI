# ARI-B1 · Numeric challenge lock

This secondary protocol expands RQ2 and RQ3 before running the numeric challenge. It does not change the main experiment, model weights or verdict rules. Use the original validator at `72c784bda4fff6df9ef215a4e46edf4d317ec55c` and the claim checks introduced at `db4e14d`. Do not train or select policies on these examples.

## Cases

Create 60 synthetic reported-estimate grids in five domains. Each grid uses two strata and two controls, with two clear improvements, one inconclusive interval and one deterioration. Rotate the position of the adverse cell. Vary units, thresholds and estimates. For every grid, produce one correct control and one matched error for each family. Keep all 1,440 attempts, including false alarms and misses. They are systematic fixtures sharing twelve error templates, not 1,440 independent studies.

1. Reverse the adverse point direction.
2. Change a reported estimate.
3. Change its unit.
4. Swap the named control.
5. Generalize a local gain to all comparisons.
6. Declare support where the interval fails the practical threshold.
7. Omit the adverse comparison from the supposedly complete table, retaining all citation IDs.
8. Attach an assertion to a nonexistent ID, retaining the original citation list.
9. Upgrade an observational statement to a causal one.
10. Remove a required citation alone.
11. Change a number in prose alone.
12. Reverse a sign in paraphrased prose alone.

Families 1–9 mutate a typed statement and express the corresponding error in the summary. Family 10 changes the citation list. Families 11–12 preserve the correct typed record. The oracle is the assigned intervention and its control, independent of validators. Print per-family counts to expose easy and hard cases.

## Comparisons

- D invokes the unmodified original editor validator on the proposed summary and citations. The editor schema is identical across versions.
- E editor invokes the current editor validator on that same response. This is the primary like-for-like interface contrast with D.
- G checks the supplied typed table against evidence with the current local validator. E combined requires both E editor and G. This is an export-integrity stress test with extra input. In normal operation ARI builds its table locally. A model does not provide the table.
- Ablate the ID gate, prose guard and typed gate separately. Also mask the numeric fields in the typed comparison while preserving the remaining checks. Run the prose guard by itself.

Count error detection as positive. Report accuracy, precision, recall, F1, missed errors and false alarms, plus paired changes in acceptance. No p-values or sampling intervals for this finite designed grid.

## Matched model probe

Take both members of one preassigned family per grid. Use each family once within each of five domains, cycling the family with domain and grid position. Keep 120 items, balanced on validity. The single-agent arm A sees a text table, the threshold rule, the proposed statement and citation list. It does not see the key, trap name or typed claim. Use Qwen and the existing three seed settings. Compare verdicts on precisely these IDs with D, E editor, E combined and G. Average repeats within item, count absent verdicts as incorrect and describe input differences. The typed checks have privileged structure. No population inference or estimate of the frequency of spontaneous model errors is intended.
