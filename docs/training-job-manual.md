# Training Job Manual Steps

This guide documents how to launch the baseline training pipeline without fully automated SageMaker jobs—ideal for interviews where demonstrating governance and cost awareness matters.

## Prerequisites
- Python 3.11 environment managed by Poetry (`poetry install`).
- AWS credentials with permissions to read/write the configured training buckets.
- Configuration file (`config/<env>.yml`) populated with training parameters and S3 locations.

## Steps
1. **Activate environment**
   ```bash
   poetry shell
   ```
2. **Kick off training**
   ```bash
   poetry run python src/train/train.py --env dev
   ```
   - Generates artifacts under `artifacts/<env>/model`.
   - Persists metrics to `artifacts/<env>/metrics.json`.
   - Logs include baseline heuristic comparison and uplift.
3. **Review outputs**
   - `artifacts/<env>/model.tar.gz` (packaged via packaging script).
   - `artifacts/<env>/metrics.json` for accuracy, F1, baseline metrics.
   - `artifacts/<env>/training_metadata.json` for reproducibility details.
4. **Upload artifacts (optional)**
   ```bash
   poetry run python scripts/package_model_artifacts.py --env dev --upload --verbose
   ```
   - Uses KMS-encrypted S3 buckets per config.
   - Applies cost and ownership tags automatically.
5. **Record run**
   - Update release notes with dataset version, metrics, and artifact S3 key.

## Notes
- These steps remain local to avoid unintended SageMaker charges. Converting to a managed training job involves wrapping this script in a SageMaker Processing/Training job definition using the same config inputs.
