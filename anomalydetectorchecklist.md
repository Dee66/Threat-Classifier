Access Anomaly Detector - Delivery Checklist
<div align="left" style="margin:1rem 0;"> <strong>Status:</strong> <span>0% complete (0/75 items)</span> <div style="display:flex; align-items:center; gap:0.75rem; margin-top:0.35rem;"> <div style="flex:1; height:14px; background:#1f2933; border-radius:999px; overflow-hidden;"> <div style="width:0%; height:100%; background:linear-gradient(90deg, #10b981, #22d3ee);"></div> </div> <code style="background:#0f172a; color:#ecfeff; padding:0.1rem 0.55rem; border-radius:999px; font-weight:600;">0%</code> </div> </div>
1. Environment & Tooling 🛠️
[ ] Confirm Python 3.11 toolchain installed locally

[ ] Initialize Poetry project with NLP/NER specific dependencies (e.g., spaCy, Hugging Face)

[ ] Define default Nox sessions (lint, tests, format, e2e_security, package)

[ ] Document AWS CLI v2.27.50 requirement and restricted IAM profile setup.

[ ] Document mandatory usage of AWS Secrets Manager for all model/endpoint credentials.

2. Project Scaffolding 🧱
[ ] Finalize repo structure (infra/, src/detector/, src/enrichment/, data/, tests/)

[ ] Populate README detailing the Security & Compliance Automation objective.

3. Security Log Ingestion & Tagging 🗄️
[ ] Define input sources (e.g., CloudTrail/VPC Flow Logs) and ingestion contract (EventBridge/SQS).

[ ] Define target entities (IAM Role ARNs, IP Addresses, VPC IDs, KMS Key IDs) for NER training.

[ ] Implement synthetic log generator (data/generate_logs.py) for reproducible training/testing.

[ ] Define final compliance output schema (entity_id, entity_type, risk_score, log_id).

[ ] Outline data retention and immutability policies for raw security logs.

4. NER Model Development & Training 🏷️
[ ] Implement src/train/ner_train.py for fine-tuning a small language model for entity extraction.

[ ] Implement data preparation for NER tagging and sequence labeling.

[ ] Define and implement the Anomaly Scoring logic (statistical deviation, rare entity combos).

[ ] Capture training metrics (F1-score for NER, precision/recall for anomaly) to JSON/CloudWatch.

[ ] Notebook placeholders: 01-Entity-Labeling, 02-Anomaly-Profiling.

5. Testing & Quality Gates ✅
[ ] Unit tests for entity extraction accuracy and labeling consistency.

[ ] Unit tests for Anomaly Scoring calculation.

[ ] Integration test stub for the full log ingestion → scoring flow.

[ ] Configure pytest + coverage thresholds.

[ ] Define quality gate: NER F1-score ≥ Baseline for CI pass.

6. Real-Time Enrichment Handler 🚨
[ ] Define inference service API contract for log enrichment.

[ ] Implement src/inference/enrichment_handler.py (log parsing, NER tagging, anomaly scoring).

[ ] Ensure KMS encryption and secure loading for all model artifacts.

[ ] Add structured logging for audit trail traceability.

[ ] Package inference code for secure containerization (e.g., Fargate/Lambda inside a private VPC).

7. Infrastructure (CDK) 🏗️
[ ] Flesh out infra/security_detector_stack.py (VPC resources, IAM roles, KMS keys).

[ ] Define deployment using private subnets and VPC Endpoints only.

[ ] Define service configuration (Fargate/Lambda) with required least-privilege IAM.

[ ] Tag every resource (App, Env, CostCenter) for audit and FinOps.

[ ] Add CloudWatch alarms for invocation errors and log volume anomalies.

8. Compliance Workflow Orchestration ⛓️
[ ] Document the Step Functions log ingestion → scoring → alert flow.

[ ] Provision the state machine via CDK to handle log ingestion, entity extraction, and final scoring.

[ ] Integrate service endpoints to route the final anomaly/entity output to Security Hub and EventBridge.

[ ] Implement retry logic and DLQs for handling failed log processing (preserving the audit trail).

[ ] Add CloudWatch dashboards and alarms for state machine success/failure metrics.

9. Deployment & Operations 🔁
[ ] Implement automated packaging script for model artifact upload.

[ ] Script deployment flow (package → cdk deploy) with guardrails.

[ ] Document rollback playbook (revert model package ARN, revert endpoint).

[ ] Provide teardown automation (Makefile/Nox session).

[ ] Capture CloudWatch dashboards screenshots for demo (showing event flow).

10. CI/CD 🔄
[ ] Create .github/workflows/ci.yml (lint + tests + cdk synth).

[ ] Add a security artifact validation stage in CI (e.g., check entity list for accidental PII inclusion).

[ ] Add .github/workflows/deploy.yml with manual approval and environment protection.

11. Senior Leader Mandates · Security & Audit 🔒
[ ] Enforce VPC-only access for all compute resources (Fargate, Lambda, SageMaker).

[ ] Enforce KMS Customer-Managed Keys (CMKs) for encrypting S3 artifacts and feature stores.

[ ] Define IAM Permission Boundary for the service role enforcing least-privilege and mandatory tagging.

[ ] Define Audit Path assurance: verify logs and outputs flow to Security Hub/CloudTrail without modification.

[ ] Apply S3 lifecycle policies for raw log buckets to enforce long-term retention.

[ ] Establish Policy-as-a-Service (PaS) guardrail that blocks CDK deploys missing KMS configuration.

12. Documentation & Interview Prep 📚
[ ] Draft ADR: NER Strategy & Anomaly Scoring rationale.

[ ] Write runbooks (deploy, invoke, rollback, Audit Trail Tracing).

[ ] Prepare demo script + talking points emphasizing Compliance Automation and Data Security.

[ ] Add FAQ section (KMS usage, VPC flow, event latency, False Positive strategy).

[ ] Capture lessons learned / future enhancements section.