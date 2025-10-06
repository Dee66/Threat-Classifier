# Teardown Runbook

## Purpose
Gracefully dismantle the SageMaker endpoint and associated resources when the environment is no longer needed (e.g., demo cleanup).

## Preconditions
- Approval granted to remove the environment.
- Deployment workflow is healthy.
- Artifacts/metrics exported if required for audit.

## Steps
1. **Notify stakeholders**
   - Confirm no live demos or investigations depend on the endpoint.
2. **Dry-run destroy**
   - Trigger Deploy workflow with command `destroy`, `execute=false` to review stack changes.
3. **Execute teardown**
   - Re-run Deploy workflow with `destroy` and `execute=true` (requires `THREAT_DESTROY_CONFIRM=I_UNDERSTAND_THE_RISKS`).
   - Monitor CDK output to ensure endpoint, config, and model resources are deleted.
4. **Clean up artifacts**
   - Remove temporary S3 prefixes (data capture, async outputs) if retention period elapsed.
   - Archive CloudWatch logs if mandated by governance policy.
5. **Update records**
   - Document teardown in release log with timestamp, resources removed, and approvals.

## Contingencies
- If destroy operation stalls, use AWS Console to inspect CloudFormation stack events, resolve blockers (e.g., bucket not empty), and retry.
