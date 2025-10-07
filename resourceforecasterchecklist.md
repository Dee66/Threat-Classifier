Resource Forecaster - Delivery Checklist
<div align="left" style="margin:1rem 0;"> <strong>Status:</strong> <span>0% complete (0/75 items)</span> <div style="display:flex; align-items:center; gap:0.75rem; margin-top:0.35rem;"> <div style="flex:1; height:14px; background:#1f2933; border-radius:999px; overflow-hidden;"> <div style="width:0%; height:100%; background:linear-gradient(90deg, #10b981, #22d3ee);"></div> </div> <code style="background:#0f172a; color:#ecfeff; padding:0.1rem 0.55rem; border-radius:999px; font-weight:600;">0%</code> </div> </div>
1. Environment & Tooling 🛠️
[ ] Confirm Python 3.11 toolchain installed locally

[ ] Initialize Poetry project with time-series/regression dependencies (e.g., Prophet, Scikit-learn, Pandas)

[ ] Define default Nox sessions (lint, tests, format, e2e_forecast, package)

[ ] Document AWS CLI v2.27.50 requirement and restricted IAM profile setup.

[ ] Document mandatory usage of AWS Secrets Manager for database/API credentials.

2. Project Scaffolding 🧱
[ ] Finalize repo structure (infra/, src/forecaster/, src/data_prep/, tests/)

[ ] Populate README detailing the FinOps & Capacity Planning objective.

3. Historical Data & Features 📊
[ ] Define data source (e.g., Cost and Usage Report (CUR) or historical CloudWatch metrics) via Athena/Glue.

[ ] Define target variable (e.g., daily cost, hourly GPU utilization) for prediction.

[ ] Implement feature engineering for time-series data (e.g., day of week, month, holidays).

[ ] Integrate FinOps tagging metadata (CostCenter, Project) as input features.

[ ] Define data validation checks (e.g., no negative cost values, missing timestamps).

4. Regression Model Development & Training 📉
[ ] Implement src/train/forecaster_train.py for training the regression model.

[ ] Define Hyperparameter Optimization (HPO) strategy for minimizing error.

[ ] Implement back-testing and cross-validation to assess model stability.

[ ] Capture training metrics (MSE, RMSE) and prediction windows to JSON/CloudWatch.

[ ] Notebook placeholders: 01-Data-Exploration, 02-Model-Benchmarking.

5. Testing & Quality Gates ✅
[ ] Unit tests for feature engineering/time-series data prep.

[ ] Unit tests for RMSE calculation against baseline forecasts.

[ ] Integration test stub for the full data retrieval → forecast → recommendations flow.

[ ] Configure pytest + coverage thresholds.

[ ] Define quality gate: Forecast RMSE ≤ Baseline (e.g., 5%) for CI pass.

6. Real-Time Forecasting Service 💲
[ ] Define inference service API contract for budget prediction.

[ ] Implement src/inference/forecaster_handler.py (data prep, model loading, prediction logic).

[ ] Implement the Recommendation Logic (Rightsizing, Savings Plan suggestions).

[ ] Add structured logging for prediction window, actual cost, and forecast error.

[ ] Package inference code for containerization (e.g., Fargate/Lambda).

7. Infrastructure (CDK) 🏗️
[ ] Flesh out infra/forecaster_stack.py (VPC resources, IAM roles).

[ ] Define deployment using private subnets and VPC Endpoints only.

[ ] Define service configuration (Fargate/Lambda) with required least-privilege IAM.

[ ] Add CloudWatch alarms for invocation errors and forecast outlier detection.

[ ] Tag every resource (App, Env, CostCenter) for audit and FinOps.

8. FinOps Workflow Orchestration ⏱️
[ ] Document the Step Functions daily forecast → evaluate → alert flow.

[ ] Provision the state machine via CDK to handle data refresh, forecasting, and alert routing.

[ ] Integrate service endpoints to route budget alerts to AWS Budgets and Cost Explorer playbooks.

[ ] Implement time-based concurrency windows in Step Functions to ensure forecast runs happen during low-load/low-cost periods.

[ ] Add CloudWatch dashboards and alarms for forecast accuracy and budget envelope breaches.

9. Deployment & Operations 🔁
[ ] Implement automated packaging script for model artifact upload.

[ ] Script deployment flow (package → cdk deploy) with guardrails.

[ ] Document rollback playbook (revert model package ARN, revert service version).

[ ] Provide teardown automation (Makefile/Nox session).

[ ] Capture CloudWatch dashboards screenshots for demo (RMSE trending, cost-per-environment).

10. CI/CD 🔄
[ ] Create .github/workflows/ci.yml (lint + tests + cdk synth).

[ ] Add a model fidelity validation stage in CI: fail if regression model RMSE exceeds a defined threshold.

[ ] Add .github/workflows/deploy.yml with manual approval and environment protection.

11. Senior Leader Mandates · FinOps & Capacity 💰
[ ] Define and implement CloudWatch alarm on RMSE drift (triggers forecast model retraining).

[ ] Provision scheduled Lambda to shut down non-prod resources recommended by the forecaster model.

[ ] Establish Budget Envelope PaS Guardrail that blocks CDK deploys if predicted cost exceeds a set threshold.

[ ] Define Rightsizing Playbook assurance: verify recommendations are acted upon/logged for audit.

[ ] Apply S3 lifecycle policies for historical data buckets to enforce retention (long-term cost optimization).

12. Documentation & Interview Prep 📚
[ ] Draft ADR: Forecasting Model Selection & Error Budget rationale.

[ ] Write runbooks (deploy, invoke, rollback, FinOps Reporting).

[ ] Prepare demo script + talking points emphasizing the 40% cost reduction narrative.

[ ] Add FAQ section (model fidelity, data freshness, Savings Plan integration).

[ ] Capture lessons learned / future enhancements section.