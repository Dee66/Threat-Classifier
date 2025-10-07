# Threat Classifier - Delivery Checklist

<!-- PROGRESS:START -->
<div align="left" style="margin:1rem 0;">
	<strong>Status:</strong> <span>100% complete (68/68 items)</span>
	<div style="display:flex; align-items:center; gap:0.75rem; margin-top:0.35rem;">
		<div style="flex:1; height:14px; background:#1f2933; border-radius:999px; overflow-hidden;">
			<div style="width:100%; height:100%; background:linear-gradient(90deg, #10b981, #22d3ee);"></div>
		</div>
		<code style="background:#0f172a; color:#ecfeff; padding:0.1rem 0.55rem; border-radius:999px; font-weight:600;">100%</code>
	</div>
</div>
<!-- PROGRESS:END -->

---

## 1. Environment & Tooling 🛠️
- [x] Confirm Python 3.11 toolchain installed locally
- [x] Initialize Poetry project (lock dependencies, configure scripts)
- [x] Configure virtualenv creation inside project (`poetry config virtualenvs.in-project true`)
- [x] Add Nox for runnable sessions (lint, tests, package)
- [x] Define default Nox sessions (`lint`, `tests`, `format`, `package`, `deploy`)
- [x] Document AWS CLI v2.27.50 requirement and profile setup

---

## 2. Project Scaffolding 🧱
- [x] Finalize repo structure (infra/, src/, data/, tests/, docs/, notebooks/)
- [x] Populate README with setup + demo steps (Poetry, Nox, CDK, AWS CLI)

---

## 3. Data Strategy 📊
- [x] Design synthetic alert taxonomy (severities, categories, templates)
- [x] Implement `data/generate_synth.py` (CLI to emit stratified CSV/JSONL)
- [x] Produce seed dataset (`data/sample.csv`) checked into repo
- [x] Define data validation and schema contracts
- [x] Outline path for future real data integration (privacy, ingestion)

---

## 4. Model Development 🤖
- [x] Implement `src/train/train.py` (initial cost-aware baseline)
- [x] Add config-driven hyperparameters (epochs, lr, batch size)
- [x] Persist model artifacts (model.tar.gz with tokenizer + config)
- [x] Capture training metrics (accuracy, macro-F1) to JSON/CloudWatch logs
- [x] Create baseline heuristic for comparison and document uplift
- [x] Notebook placeholders: 01-EDA, 02-Offline-Eval with TODO cells

> _Note:_ The first iteration ships a lightweight TF-IDF + Logistic Regression model to keep local costs low. A managed DistilBERT fine-tune remains on the roadmap once SageMaker orchestration is in place.

---

## 5. Testing & Quality Gates ✅
- [x] Unit tests for schema + handler happy/unhappy paths
- [x] Add integration test stub (local invocation) with fixtures
- [x] Configure pytest + coverage thresholds
- [x] Set up linting (ruff/black or equivalent via Nox)
- [x] Validate CDK synth in CI (npx cdk synth via Poetry script)

---

## 6. Inference Service 🚀
- [x] Build `src/inference/schema.py` with pydantic request/response models
- [x] Implement `src/inference/handler.py` (load model, preprocess, postprocess)
- [x] Provide local inference entry point for unit tests
- [x] Add logging and error handling (schema errors, timeouts, unexpected)
- [x] Package inference code for SageMaker-compatible container structure

---

## 7. Infrastructure (CDK) 🏗️
- [x] Flesh out `infra/sagemaker_stack.py` (S3 bucket, IAM roles, log groups)
- [x] Define SageMaker Model, EndpointConfig, Endpoint (cost-aware instance types per environment)
- [x] Enable data capture S3 prefix + retention policy
- [x] Add CloudWatch alarms (5xx rate, latency P95, invocation anomalies)
- [x] Tag resources (App, Env, CostCenter) for visibility
- [x] Export stack outputs (bucket name, endpoint name, role ARN)

---

## 8. Step Functions Orchestrated Inference 🧩
- [x] Document the VPC-only Step Functions pattern (API Gateway → State Machine → async SageMaker) with security/FinOps guardrails
- [x] Provision the Step Functions state machine via CDK with least-privilege IAM and cost tags
- [x] Extend deployment automation to synth/test the state machine without triggering production deploys
- [x] Add CloudWatch dashboards and alarms for state-machine success/failure metrics routed to existing topics
- [x] Enable CloudTrail logging and update runbooks to trace Step Functions executions

---

## 9. Deployment & Operations 🔁
- [x] Implement packaging script for model artifact upload
- [x] Create training job automation (optional) or manual CLI steps
- [x] Script deployment flow (package → cdk deploy) with guardrails
- [x] Document rollback playbook (revert EndpointConfig / delete endpoint)
- [x] Provide teardown automation (Makefile/Nox session)
- [x] Capture CloudWatch dashboards screenshots for demo

---

## 10. CI/CD 🔄
- [x] Create `.github/workflows/ci.yml` (lint + tests + cdk synth)
- [x] Add `.github/workflows/deploy.yml` (manual approval, environment protection)
- [x] Configure caching for Poetry/Nox in workflows
- [x] Document release process (tags or branches) for interview discussion

---

## 11. Senior Leader Mandates · Governance & Risk Controls 🛡️
- [x] Establish Model Monitor baseline dataset and constraint file with a processing job
- [x] Add SageMaker Model Monitor `CfnMonitoringSchedule` to `infra/sagemaker_stack.py`
- [x] Configure CloudWatch alarm to surface Model Monitor violations and route alerts
- [x] Define SageMaker Model Package Group via CDK for artifact lineage
- [x] Publish trained models to the Registry from packaging/training automation before deploy
- [x] Deploy endpoints from approved Model Package ARNs instead of ad-hoc S3 artifacts
- [x] Provision scheduled Lambda to shut down tagged dev endpoints after-hours
- [x] Document or automate the restart path for bringing the endpoint back online on demand
- [x] Apply S3 lifecycle policies for artifact/data buckets to enforce 90-day retention
- [x] Establish Policy-as-a-Service (PaS) guardrail (OPA/Conftest) that blocks CDK deploys missing governance controls
- [x] Author OPA policy ensuring production SageMaker endpoints use the approved ml.m5 instance class
- [x] Implement runtime inference policy checks (payload ≤ 2KB, caller IAM tag) with unit test coverage

---

## 12. Documentation & Interview Prep 📚
- [x] Draft ADRs (baseline architecture, training strategy, deploy/rollback)
- [x] Write runbooks (deploy, invoke, rollback, teardown)
- [x] Update SageMaker Project Plan with progress checkpoints
- [x] Prepare demo script + talking points (architecture, trade-offs, cost)
- [x] Add FAQ section (latency, cost, scaling, retraining cadence)
- [x] Capture lessons learned / future enhancements section
