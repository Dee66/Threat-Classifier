# Deploy Runbook

## Purpose
Document the guarded workflow for promoting a new model or infrastructure change using the manual Deploy pipeline.

## Preconditions
- `main` branch is green (CI passing).
- Release notes updated and stakeholders notified.
- Operator has least-privilege AWS credentials and GitHub permissions.

## Steps
1. **Dry-run validation**
   1. Navigate to GitHub → *Actions* → *Deploy* workflow.
   2. Dispatch workflow with:
      - `environment`: target (dev|staging|prod)
      - `upload_artifacts`: `true` if new model artifacts must be pushed to S3.
      - `execute_deploy`: `false` (dry run)
   3. Review logs for packaging success, CDK synth output, and diff summary.
2. **Stakeholder approval**
   - Share the diff summary and risk assessment with the approver (team lead or peer for dev, leadership for prod).
3. **Execute deployment**
   1. Re-run the workflow with the same parameters but set `execute_deploy=true`.
   2. Confirm the workflow automatically injects `THREAT_DEPLOY_CONFIRM=I_UNDERSTAND_THE_COST`.
   3. Monitor CDK deploy output for stack updates and endpoint status changes.
4. **Post-deploy validation**
   - Invoke the health endpoint via the invoke runbook.
   - Check CloudWatch dashboards for latency/error anomalies.
   - Document outcomes and any follow-up actions.

## Rollback Hook
If validation fails, follow the rollback runbook and record the incident in the release log.
