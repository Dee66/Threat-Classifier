# ADR-003: Deployment & Rollback Strategy

- **Status:** Accepted
- **Date:** 2025-10-06

## Context

Deployments must demonstrate enterprise guardrails (manual approvals, least privilege, audit trail) while keeping the workflow interview-friendly. We also need a clear rollback mechanism that avoids downtime and unexpected spend.

## Decision

- Use a Poetry-driven deployment script (`scripts/deployment_workflow.py`) that packages artifacts, synthesizes CDK stacks, and conditionally runs `cdk deploy`.
- Require manual acknowledgement via `THREAT_DEPLOY_CONFIRM=I_UNDERSTAND_THE_COST` before executing any live deployment.
- Drive releases through GitHub Actions `Deploy` workflow with environment protection rules and reviewer approvals.
- Record each deployment using semantic git tags (`vX.Y.Z`) and capture outputs in runbooks.
- Rollbacks rely on redeploying the previous tag or switching the SageMaker endpoint to the prior approved model package (documented in the rollback playbook).

## Consequences

- Deployments remain auditable and cost-aware, satisfying senior leadership mandates for manual approvals.
- Additional automation (e.g., blue/green endpoints or model registry promotion) can plug into the same script without disrupting guardrails.
- Operators must maintain the runbook to ensure rollback steps stay accurate.
