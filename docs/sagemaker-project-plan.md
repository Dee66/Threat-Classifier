# SageMaker Project Plan

## Overview
This plan tracks milestones, owners, and success metrics for the Threat Classifier initiative. It is interview-ready, highlighting governance and operational integrity.

## Milestones
| Milestone | Owner | Status | Notes |
|-----------|-------|--------|-------|
| Baseline inference MVP | Team | ✅ Complete | Private VPC endpoint with lightweight model and data capture. |
| Monitoring foundation | Team | ✅ Complete | Model Monitor schedule, CloudWatch alarms, EventBridge routing. |
| CI/CD Guardrails | Team | ✅ Complete | Lint/tests/synth CI, manual Deploy workflow with approvals. |
| Runbooks & Documentation | Team | 🚧 In Progress | Deploy/invoke/rollback/teardown runbooks drafted for interviews. |
| Governance Enhancements | Team | 🚧 In Progress | Model registry integration, policy-as-code guardrails. |

## Workstreams
1. **Model Lifecycle**
   - Improve training automation (managed jobs, hyperparameter tuning).
   - Publish artifacts to SageMaker Model Registry with approval workflows.

2. **Operations & FinOps**
   - Automate teardown of idle dev endpoints.
   - Expand dashboards (cost, latency, drift) and capture screenshots for demos.

3. **Security & Compliance**
   - Implement Policy-as-a-Service checks (OPA/Conftest) for CDK deployments.
   - Enforce runtime payload policies (size limits, IAM tag validation).

## Timeline
- **Week 1:** Baseline architecture, inference service, synthetic data.
- **Week 2:** Monitoring stack, CI/CD guardrails, release process documentation.
- **Week 3+:** Governance mandates, advanced automation, interview collateral.

## Risk & Mitigations
- **Risk:** Demo environments incur unexpected cost.
  - **Mitigation:** Budgets + alerts, manual deploy confirmations, teardown runbook.
- **Risk:** Governance gaps exposed during interviews.
  - **Mitigation:** ADRs, runbooks, policy backlog documented here.

## Next Checkpoint
- Complete remaining governance tasks (model registry, OPA policies).
- Capture cloud dashboards and integrate into demo script.
- Rehearse end-to-end deployment + rollback using runbooks.
