# Auto_XResearch_Loop 5.5

**An automated research workflow with enhanced explainability analysis for Codex.** Use paired errors, activation differences and conflicting findings from the literature to choose the next experiment. Start with an objective, baseline, execution environment and budget.

**English** · [简体中文](README.zh-CN.md)　|　[Changes](CHANGELOG.md) · [MIT](LICENSE) · [Bilingual technical report](REPORT.md) · [BibTeX](CITATION.bib) · [Citation file](CITATION.cff)

**WenlongYu**　·　Singapore Management University

[Try the demo](#try-the-demo) · [Install](#install) · [Use in Codex](#use-in-codex) · [30 XAI methods](#choose-a-method) · [Reproduce the example](#reproduce-the-example) · [Review a project](#review-a-project) · [Automation](#automation) · [Cite](#cite)

## Review the next batch

> Use $auto-research-loop to review verified development results at each batch or stage boundary. Investigate critical group harm early. Look for evidence against the leading explanation and propose the cheapest comparison that could change our decision. Show which unsubmitted trials to keep, replace or retire and why.

1. **Find the failure.** Check precision and recall at the locked threshold. Separate repaired cases from new errors, then compare groups and matched controls. A method can improve the probability of success while harming some observations. Report both effects, missing pairs and uncertainty.
2. **Choose a test.** The default explainability lead looks for missing controls, weak coverage and evidence of harm. It can combine methods within the declared capabilities and effort limit. An activation difference suggests a hypothesis. A matched intervention tests it. Reserve independent confirmation data for the final decision.
3. **Ask a question that changes the plan.** Give priority to conflicts, repeated failures and costly decisions. If explanation fidelity rises while recall falls, which studies report the same trade-off under comparable thresholds? Which negative control would distinguish a shortcut from a calibration shift? The host can reuse a prior reading or search primary sources, record counterevidence and propose a local test. If access is missing, the question stays open.

[Evidence review](references/evidence_review.md) · [Literature workflow](references/literature_decision.md) · [Review modes](references/adaptive_planning.md) · [Role handoffs](references/role_workflow.md)

**Default cadence.** In `batch` mode, review after five verified development results, five new or revised analyses, or a batch or stage boundary. Count results and analyses separately. Set `planning.mode` to `stage` to wait for boundaries or `live` for each material update. Risk checks can trigger an earlier review. The host verifies the preview against the ledger and safeguards, protects running jobs, pinned proposals and confirmation trials, and checks approval and budget before dispatch.

### Adjust depth and timing

Add this field under `local_overrides` in `configs/research_system.json` or override it for one event in the existing usage snapshot. Keep all other fields. This example assumes the execution environment has verified paired predictions and group labels.

```json
{"evidence_review":{"profile":"deep","capabilities":["predictions","paired","groups"],"priority":"auto","literature_mode":"adaptive"}}
```

Inspect `evidence_review` in `flow-next` for the review order, methods, controls, missing inputs, research questions and counterevidence queries. Choose `light / balanced / deep` for default relative effort limits of 2 / 5 / 9. Independently choose `adaptive / stage / manual` for proactive questions, questions at review boundaries or manual registration. Once a checkpoint exists, batch review also responds to changes in verified readings and withdrawals. `replan` waits for proposed or pending questions to be handled. The authorized host runs searches and model calls. See the [handoff protocol in Chinese](references/evidence_review.md).

## Try the demo

**Would you accept a model that corrects four mistakes and introduces two?** In this synthetic case, both new mistakes occur in the group that matters most. The explanations also score higher in that group.

[![Synthetic comparison of accuracy, group effects and uncertainty. Click to open the HTML file on GitHub.](docs/review-en.png)](docs/index.html)

[Open the bilingual HTML file](docs/index.html) · [Inspect the paired scores](examples/xai_compare/pairs.csv) · [Inspect the activation table](examples/xai_probe/activations.csv)

GitHub shows the source of an HTML file. Click **Download raw file** and open the saved `index.html` in a browser, or open `docs/index.html` in a local checkout. This one file includes the synthetic data and all scripts. It works offline without a server, model, GPU or GitHub Pages.

1. Select **critical**. Two of four predictions regress. Both belong to one of just two independent subjects.
2. Switch to explanation quality. Fidelity rises by 0.15 in this group. Across the full dataset, one fidelity pair is missing. Accuracy and fidelity have different denominators.
3. Select the activation exercise. Inspect the feature, neuron and control concept. This is a separate synthetic dataset. It cannot explain the errors in step 1.

| Slice | Correct, baseline → candidate | Fixed / newly wrong | Change in accuracy | Mean change in fidelity |
|---|---:|---:|---:|---:|
| All | 8/12 → 10/12 | 4 / 2 | +16.67 pp | +0.0727 (11 pairs) |
| standard | 4/8 → 8/8 | 4 / 0 | +50 pp | +0.0286 (7 pairs) |
| critical | 4/4 → 2/4 | 0 / 2 | −50 pp | +0.1500 (4 pairs) |

The overall 95% bootstrap interval is approximately −33.33 to +66.67 percentage points after resampling six subjects. The estimate is too imprecise to support a general improvement claim. Freeze the group definition, threshold and acceptable loss, then replicate on new subjects before deciding. Individual counterexamples remain part of the record.

## Install

Use Python 3.10+ on Linux or macOS with `fcntl` and a time zone database. The comparison tools use the standard library. Run the following once if your Codex host scans `~/.agents/skills` and the target folder is unused. For a custom host, substitute the path it actually scans. See [Codex skill locations](https://developers.openai.com/codex/skills/). A private repository requires GitHub access.

```sh
SKILLS_DIR="$HOME/.agents/skills"
mkdir -p "$SKILLS_DIR"
git clone https://github.com/YuWLong666/Auto_XResearch_Loop.git "$SKILLS_DIR/auto-research-loop"
cd "$SKILLS_DIR/auto-research-loop"
python3 -c 'import sys, fcntl, zoneinfo; print(sys.version)'
python3 scripts/xai_demo.py
```

For **Code → Download ZIP**, extract the folder containing [SKILL.md](SKILL.md), rename it `auto-research-loop` and place it directly in your host's skills directory. A distribution ZIP may already contain that folder. Keep [scripts](scripts/), [assets](assets/) and [references](references/) together. Reload the host and check that `$auto-research-loop` appears. For an existing installation, check active campaigns before [updating](references/maintenance.md). The offline demo works without installation.

## Use in Codex

Paste this in a project session. Replace the illustrative environment, limits and goals with your own. Use a connection alias and keep credential values out of messages and reports.

```text
$auto-research-loop
Inspect the current project and its existing experiment ledger. Ask together for
any missing server alias, permitted work directory, baseline and evaluation command.
Use validation recall as the primary metric. Require precision ≥ 0.90 and no more
than 2 percentage points of recall loss in the critical group. Confirm on a held-out split.
Limit the run to 3 trials and 2 GPU-hours. Reserve one trial for confirmation.
Show a dry run first. Keep weights, activations and individual predictions remote.
```

For a result that already exists, try a narrower request.

```text
$auto-research-loop
Compare r002 with r001 at the locked validation threshold. Separate repairs from
new errors. Test whether background activation differs for matched FP and TN cases.
Return the smallest falsifying control, its cost and a local HTML review. Do not submit jobs.
```

## Choose a method

[Project-level selection](scripts/xai_focus.py) starts from open issues and verified development evidence. If overall accuracy rises but recall falls in a critical group, inspect matched errors and recheck the paired loss. If neuron responses also differ, compare targeted ablation with a random change of equal magnitude. With only summaries, first identify missing inputs. Keep counterexamples visible.

The [study planner](references/xai_v5.md) combines localization, semantics, mechanism, stability, performance, shortcut detection and optimization. Declare accessible inputs and a relative effort limit in the [study file](examples/xai_v5/study.json). Omit `methods` to maximize goal coverage, then minimize effort and the number of methods. Supply a list to set priorities explicitly. These commands inspect a method, design a study and review the [existing simulation](examples/xai_v5/evidence.json). Planning launches no experiment. Review leaves missing observations unresolved.

```sh
python3 scripts/project_system.py xai-lab methods --method tcav
python3 scripts/project_system.py xai-lab plan --study examples/xai_v5/study.json
python3 scripts/project_system.py xai-lab review --study examples/xai_v5/study.json --results examples/xai_v5/evidence.json
```

### 30 methods and their controls

The [catalog](assets/xai_methods.json) covers performance, concepts, visualization, intervention, representation and optimization. Each card lists required inputs, metrics, steps and limitations. The support column identifies the part implemented here.

- **Table** · [Paired comparison](scripts/xai_compare.py) computes binary error transitions, group metrics and accuracy intervals. It pairs supplied fidelity scores separately. [Blinded review](scripts/xai_blind.py) aggregates two actual rating sheets. The project supplies independent reviewers, blinding and additional controls.
- **PyTorch** · [Optional functions](scripts/xai_torch.py) compute two localization maps, attention rollout, single-fraction region deletion and concept directional derivatives. Supply tensors, a score function or concept vectors as applicable. Full curves and repeated fitting require project code.
- **Design** · The skill provides a protocol and reviews results. The project evaluator performs the measurement. See the [extended guide](references/interpretability_methods.md) for principal components, matrix decomposition and testing causal hypotheses.

| Method ID | Analysis | Support | Control or check |
|---|---|---|---|
| `paired_effect` | Paired changes in performance | Table | Repeat the baseline and resample independent units |
| `threshold_audit` | Thresholds and error costs | Design | Original threshold and matched operating point |
| `calibration` | Probability calibration | Design | Raw probabilities and a constant event rate |
| `slice_audit` | Critical groups and counterexamples | Table | Within-group baseline and size-matched random groups |
| `rule_slice` | Shallow rules for local decisions | Design | Single-feature rule and coverage-matched random slice |
| `label_alignment` | Concept and attribute alignment | Design | Shuffle within groups and preserve unknowns |
| `human_review` | Blinded attributes and decision utility | Table | No-explanation arm and independent reviewers |
| `paraphrase` | Concept paraphrase stability | Design | Repeat original wording and test unrelated wording |
| `matched_random` | Concepts versus random directions | Design | Match capacity, training steps and initialization |
| `concept_map` | Spatial concept activation maps | Design | Shift maps within images and check center bias |
| `gradcam` | Grad-CAM localization | PyTorch | Shuffle gradient channels or change the target |
| `hirescam` | HiResCAM-style location-wise attribution | PyTorch | Same-target Grad-CAM and shuffled locations |
| `rollout` | Attention rollout | PyTorch | Shuffle valid positions while retaining masks |
| `integrated_gradients` | [Integrated Gradients](https://proceedings.mlr.press/v70/sundararajan17a.html) | Design | Vary references and compare input × gradient |
| `saliency_sanity` | Model dependence of saliency maps | Design | Randomize parameters and repeat unchanged inference |
| `deletion` | Deletion and insertion curves | PyTorch | Low-response regions, equal-area random regions and sham edits |
| `permutation` | Conditional permutation importance | Design | Identity permutation and unrelated feature groups |
| `channel_ablation` | Single and grouped channel ablation | Design | Match random channels by layer, count and scale |
| `concept_correction` | Concept correction and propagation | Design | Matched random and wrong-direction edits |
| `activation_patch` | Paired activation patching | Design | Self-patching and matched random replacements |
| `tcav` | [TCAV concept sensitivity](https://proceedings.mlr.press/v80/kim18d.html) | PyTorch | Fit on train, validate on disjoint units and shuffle labels |
| `activation_atlas` | Top-activating examples by unit | Design | Source-matched low responses and random units |
| `sae_audit` | Sparse autoencoder features | Design | Original path, full reconstruction and frequency-matched deletions |
| `linear_probe` | Linear probe on frozen features | Design | Shuffle training labels and use a source-only probe |
| `cka` | Linear CKA for representation similarity | Design | Shuffle sample pairs and repeat the same layer |
| `loss_conflict` | Gradient conflicts across objectives | Design | Repeat the primary loss with identical batches and steps |
| `checkpoint_drift` | Checkpoint drift and training replay | Design | Repeat a fixed checkpoint and match training steps |
| `low_rank` | Weight update spectrum and low-rank alternatives | Design | Full, zero and rank-matched random updates |
| `robustness` | Paired perturbations and counterfactuals | Design | Identity, unrelated and task-relevant changes |
| `cost_frontier` | Performance versus resource cost | Design | Compare base, capture-only and full analysis on the same hardware |

**Run directly on exported activations.** The [activation probe](scripts/xai_probe.py) reads scalar feature, neuron or concept columns. It averages differences within independent units, applies two-sided sign flips and adjusts across columns using Holm's method. No model loading is needed. Report association, localization, fidelity and intervention effects separately.

**Activation example.** Eight of nine eligible units contain both FP and TN observations. The average FP − TN differences are +0.50 for `feature_background`, −0.25 for `neuron_07` and 0 for `concept_control`. The first two adjusted p-values are 0.0234375. Sign flips assume independent units and sign exchangeability under the null. Unmatched units, selection and confounding limit interpretation. Use `--contrast FN` with a fresh analysis ID for FN − TP. [Probe assumptions and controls](examples/xai_probe/README.md)

## Reproduce the example

The bundled `examples/demo_project` preserves a 4.0 snapshot. Run `render` on a copy to refresh its views. The following example runs from the skill root, creates an isolated project, copies two **synthetic** tables, previews and imports each analysis, obtains the recommended review actions, renders the dashboard and checks the result. It prints the path to open. No research job is launched.

```sh
(
set -e
DEMO=$(mktemp -d)
python3 scripts/project_system.py init --project-root "$DEMO" \
  --project-id demo_research --example --apply
cp examples/xai_compare/pairs.csv examples/xai_probe/activations.csv "$DEMO/results/summaries/"

python3 scripts/xai_compare.py --input "$DEMO/results/summaries/pairs.csv" \
  --project-id demo_research --example --run-id r002 --baseline-run-id r001 \
  --analysis-id dia002 --source-ref results/summaries/pairs.csv \
  --split-role development --threshold 0.5 --threshold-selected-on demo_protocol \
  --unit image --independent-unit subject > "$DEMO/dia002.json"

python3 scripts/xai_probe.py --input "$DEMO/results/summaries/activations.csv" \
  --project-id demo_research --example --run-id r002 --analysis-id dia003 \
  --source-ref results/summaries/activations.csv \
  --split-role development --contrast FP > "$DEMO/dia003.json"

for id in dia002 dia003; do
  python3 scripts/project_system.py xai-import --project-root "$DEMO" --analysis "$DEMO/$id.json"
  python3 scripts/project_system.py xai-import --project-root "$DEMO" --analysis "$DEMO/$id.json" --apply
done
python3 scripts/project_system.py xai-brief --project-root "$DEMO"
python3 scripts/project_system.py flow-next --project-root "$DEMO" --event results
python3 scripts/project_system.py render --project-root "$DEMO"
python3 scripts/project_system.py doctor --project-root "$DEMO"
echo "$DEMO/htmls/research_system/interpretability.html"
)
```

<details>
<summary><strong>Use your own data and verify its origin</strong></summary>

- Register the real runs first. Replace project, run, split, unit and protocol values. Remove `--example` for real evidence. Preserve a fresh analysis ID for changed inputs. Keep thresholds fixed before comparison.
- [Paired CSV](examples/xai_compare/pairs.csv) needs unique `sample_id`, repeated `independent_id` where applicable, binary `label` and scores `baseline_score` and `score` in [0,1]. Optional `group` and paired `baseline_fidelity` and `fidelity` columns use a common definition. Leave missing scores blank. The tool accepts up to 2 MiB, 10,000 observations and 16 groups, with a further resampling limit. Use the project evaluator for larger designs. [Specification](references/xai_compare.md)
- [Probe CSV](examples/xai_probe/activations.csv) needs `sample_id`, `independent_id`, `outcome`, `is_example` and 1–16 finite numeric columns prefixed with `feature_`, `neuron_` or `concept_`. Use a single run, threshold and split. Binary classification assumptions do not automatically transfer to other tasks.
- Run the tools where the observations are permitted. Import only a small JSON analysis. `matched_local_csv` means the first evidence reference resolved to a local CSV with matching SHA-256. `reference_only` leaves verification pending. Neither outcome validates the study design. Group names and small aggregates can be sensitive.
- Without `--apply`, `xai-import` previews a single record. Repeating an identical import is idempotent. An ID conflict, inconsistent counts or a mismatched local digest requires investigation. Render again after a successful import.

</details>

## Review a project

| Location in the research project | Purpose |
|---|---|
| `htmls/research_system/index.html` | Navigate the local project, experiments, literature, reproduction and review pages. |
| `htmls/research_system/interpretability.html` | Select an analysis, inspect coverage, group changes, uncertainty and activations, then carry the evidence into a draft. |
| `results/summaries/interpretability.json` | Read the diagnostic records and their source references. |
| `Summary_Plan/CATALOG.md` | Follow results, open problems, next steps and history. |
| `registry/artifacts.json` | Locate remote artifacts without copying their contents. |

The full project dashboard and most detailed operator notes are in Chinese. Keep its adjacent files together. The standalone demo is bilingual. In a project, select a row and add it to a proposed check. Export the JSON for review. `receive --draft FILE` records a draft and `respond --response FILE` records the actual response. A click grants no execution permission. [Feedback protocol](references/planning_interface.md)

## Automation

1. **Intake.** The host checks existing configuration, objectives, allowed paths, deployment, quotas and a small end-to-end run. The project controller owns job identity and cost accounting.
2. **After results.** `flow-next --event results` returns actions. The host handles the actual handoff. By default [xai_director](references/xai_director.md) reviews evidence and proposes an experiment to the director, planner or engineer. Honor project opt-outs or use `--skip-xai` on the event. `xai-brief` prioritizes affected groups and missing evidence in `diagnostic_triage`. Consult the full record before a decision.
3. **Adaptation.** Reuse previous evidence when unchanged. When new research could change the choice, the host can search primary sources with available network access, test a method against a cheaper baseline and evaluate the selection policy on held-out evidence before adopting or reverting it.
4. **Independent checks.** The [integrity monitor](references/assurance.md) reviews operational alerts. A scientific auditor reviews major changes and final claims. If the host cannot delegate independently, disclose self-review. The CLI alone does not spawn agents, train models or provide a persistent scheduler.
5. **Stop and resume.** Respect user stops, deadlines, budgets, configured stagnation and exhausted candidates. Confirm a first success independently. When model quota runs out, preserve pending work and reconcile existing receipts. Send `$auto-research-loop Continue` to resume eligible work under the same limits. Continuous unattended work requires an approved controller and model service.

Large weights, raw activations and individual records stay on the execution side by default. Use [transfer limits](references/storage_contract.md) and [project naming rules](references/naming.md). Keep actual reports, credentials and private runs out of this software repository.

## Verify and explore

Run from the repository root. The browser-script tests also use Node.js. The first command checks that the saved demo matches a fresh run. Maintainers can regenerate it with `python3 scripts/xai_demo.py --write`.

```sh
python3 scripts/xai_demo.py
python3 -B -m unittest discover -s scripts -p 'test_*.py' -q
```

[Quick start](QUICK_START.md) · [Role handoffs](references/role_workflow.md) · [Stop conditions](references/runtime.md) · [Quota recovery](references/model_recovery.md) · [Project dashboard](references/dashboard.md) · [Validation](VALIDATION.md) · [Changes](CHANGELOG.md)

## Cite

Please cite [the technical report](REPORT.md) when using this project in research. [Download BibTeX](CITATION.bib) · [GitHub citation metadata](CITATION.cff). Record the code commit separately in your experiment log for reproducibility.

> WenlongYu (2026). *[Using Explainability to Design Controlled Experiments in Auto XResearch Loop](REPORT.md).* Technical report, Singapore Management University.

```bibtex
@techreport{WenlongYu2026AutoXResearchLoop,
  author      = {{WenlongYu}},
  title       = {Using Explainability to Design Controlled Experiments in {Auto XResearch Loop}},
  institution = {Singapore Management University},
  type        = {Technical Report},
  year        = {2026},
  month       = dec,
  url         = {https://github.com/YuWLong666/Auto_XResearch_Loop/blob/main/REPORT.md}
}
```

Released under the [MIT License](LICENSE).
