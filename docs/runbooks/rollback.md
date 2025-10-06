# Rollback Runbook

## Purpose
Provide a fast, controlled recovery path when a deployment introduces regressions or incidents.

## Preconditions
- Incident declared or post-deploy validation failed.
- Previous release tag or model package ARN is known.
- Stakeholder approval obtained to initiate rollback.

## Steps
1. **Stabilize environment**
   - Disable traffic generators or clients if needed.
   - Communicate rollback start to stakeholders.
2. **Re-deploy previous version**
   - Option A (Infrastructure change):
     1. Check out previous tag locally: `git checkout vX.Y.Z`.
     2. Run Deploy workflow with `upload_artifacts=false` and `execute_deploy=true`.
   - Option B (Model-only regression):
     1. Identify last known-good model artifact.
     2. Update `config/<env>.yml` to point to prior `model_artifact_key`.
     3. Re-run Deploy workflow (execute) using updated config.
3. **Verify recovery**
   - Execute invoke runbook.
   - Confirm alarms reset (latency/error metrics back within thresholds).
4. **Post-incident documentation**
   - Capture timeline, root cause, and actions in incident log.
   - Create follow-up tickets for preventive improvements.

## Notes
- If rollback fails, escalate to leadership immediately and prepare for endpoint teardown per the teardown runbook.
