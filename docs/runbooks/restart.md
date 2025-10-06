# Restart Runbook

## Purpose
Provide a controlled, auditable path to bring a cost-suspended SageMaker endpoint back online while honoring security, FinOps, and MLOps guardrails.

## Preconditions
- Endpoint was previously disabled through the teardown automation or scheduled shutdown Lambda.
- Operator assumes the least-privilege `ThreatClassifier-PlatformOps` role (no broad admin credentials).
- Confirm business justification and expected runtime window are documented in the Ops log (keeps FinOps in the loop).
- Latest `main` branch is healthy (CI green) and the deployment artifacts for the target environment are up to date.

## Steps
1. **Safety checks**
   - Review CloudWatch dashboards to verify no outstanding Model Monitor violations or CloudWatch alarms.
   - Confirm the environment subnet routing and security groups remain VPC-only; no public endpoint exposure is introduced by the restart.
2. **Dry-run the restart**
   - From a trusted workstation: `poetry run nox -s deploy -- deploy --env <env>`
   - Inspect the log output for successful packaging, CDK synth, and diff summary. No infrastructure changes are applied during this dry run.
3. **Execute the restart**
   1. Export the cost acknowledgement: `export THREAT_DEPLOY_CONFIRM=I_UNDERSTAND_THE_COST`.
   2. Optional (dev/staging only): add `--upload` if a new model artifact must be pushed to the registry bucket.
   3. Run `poetry run nox -s deploy -- deploy --env <env> --execute [--upload]`.
   4. Monitor the command for stack status. The endpoint remains VPC-scoped and IAM policies from the stack enforce least privilege.
4. **Post-restart validation**
   - Trigger the invoke runbook to run smoke tests (schema validation + inference latency measurement).
   - Confirm the Model Monitor schedule status is `Scheduled` and that data capture resumes under the correct S3 prefix with lifecycle retention.
   - Check CloudWatch dashboards for healthy invocation count, P95 latency, and 5xx error rates.
5. **Cost hygiene follow-up**
   - Document the restart window in the Ops log with an expected shutdown time.
   - If the endpoint is temporary (dev), create or adjust the shutdown Lambda schedule to match the new window.

## Rollback
If validation fails or costs accelerate unexpectedly, export `THREAT_DESTROY_CONFIRM=I_UNDERSTAND_THE_RISKS` and follow the teardown runbook (`nox -s teardown -- --env <env> --execute`). Document the incident and notify stakeholders.
