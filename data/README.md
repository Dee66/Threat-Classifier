# Data Directory

This folder hosts all datasets used by the Threat Classifier.

- `taxonomy.json` - Canonical taxonomy describing alert categories, severities, data classes, and default response actions. This fuels deterministic synthetic generation and downstream monitoring baselines.
- `sample.csv` - Checked-in synthetic seed dataset (100 alerts) generated with the CLI for notebooks, unit tests, and model monitor baselines.
- `../docs/data-integration-plan.md` - End-to-end strategy for safely onboarding real telemetry (privacy, ingestion, FinOps guardrails).
- `raw/` - Source material captured from production-like telemetry (kept out of version control).
- `synthetics/` - Generated datasets produced via `data/generate_synth.py` for local experimentation and unit tests.
- `model_monitor/` - Baseline statistics and captured inference payloads consumed by SageMaker Model Monitor jobs.

## Synthetic data workflow

1. Review or update `taxonomy.json` to reflect the alert catalog you want to simulate (weights must sum to 1 per section).
2. Generate a dataset locally:
	```bash
	poetry run python data/generate_synth.py --count 500 --format csv
	```
	This emits stratified alerts under `data/synthetics/alerts.csv` by default.
3. Promote approved samples into `data/sample.csv` (tracked) or external object storage (untracked) depending on interview flow.
4. Validate datasets before use:
	```bash
	poetry run python data/validate_dataset.py data/sample.csv
	```
	This enforces the `AlertRecord` schema (pydantic) and cross-checks against the taxonomy so Model Monitor baselines stay consistent.
5. When real data is needed, align with the controls in [`docs/data-integration-plan.md`](../docs/data-integration-plan.md) before enabling ingestion.

The generator keeps everything VPC-friendly by default, uses only synthetic data, and exposes knobs (`--seed`, `--lookback-hours`) to reproduce training sets for Model Monitor baselines and FinOps-aware scaling studies.

> Real data SHOULD NOT be committed to the repository. Store only synthetic examples and schema contracts here.
