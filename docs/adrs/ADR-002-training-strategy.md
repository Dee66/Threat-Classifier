# ADR-002: Training Strategy

- **Status:** Accepted
- **Date:** 2025-10-06

## Context

We require a repeatable and inexpensive training flow that highlights experimentation discipline during interviews. The solution must:

- Run locally or in a low-cost SageMaker training job.
- Produce reproducible artifacts (model, tokenizer/config, metrics, metadata).
- Capture baseline heuristic metrics alongside trained model results for value narration.
- Integrate with the packaging and deployment story implemented in this project.

## Decision

- Implement a scikit-learn pipeline (TF-IDF + Logistic Regression) executed via `src/train/train.py`.
- Parameterize hyperparameters through config files (`config/*.yml`) and optional CLI overrides.
- Persist artifacts to an environment-specific S3 bucket path, accompanied by metrics and metadata JSON files.
- Record a majority-class baseline and compute uplift metrics to showcase business impact.
- Reserve future capacity for a managed DistilBERT fine-tuning workflow once budgets allow; placeholders live in notebooks.

## Consequences

- Training remains fast and cost-efficient, supporting frequent demos.
- Metric artifacts can feed Model Monitor baselines and coverage dashboards.
- Migration to a larger model will require additional optimization (spot pricing or distributed training) but the config-driven approach keeps the refactor isolated.
