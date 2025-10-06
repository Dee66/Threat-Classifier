# Invoke Runbook

## Purpose
Verify endpoint availability and capture latency/accuracy signals after each deployment.

## Preconditions
- Endpoint is deployed in the target environment.
- Operator has network access to the private VPC (e.g., via jump host or VPN).
- Sample payload available (e.g., `tests/data/sample_request.json`).

## Steps
1. **Retrieve endpoint name and region**
   - Obtain from CDK outputs (`ThreatClassifierStack-<env>:EndpointName`).
2. **Assume IAM role (if required)**
   - Use `aws sts assume-role` for the environment’s delegated access role.
3. **Invoke endpoint**
   ```bash
   aws sagemaker-runtime invoke-endpoint \
     --endpoint-name <endpoint> \
     --content-type application/json \
     --body fileb://tests/data/sample_request.json \
     /tmp/response.json
   ```
4. **Review response**
   - Confirm `top_label` and scores look reasonable.
   - Ensure `health.status` is `OK` and metadata is populated.
5. **Check CloudWatch metrics**
   - Open the SageMaker endpoint dashboard to confirm low latency and zero 5XX errors.
6. **Log results**
   - Record latency, request ID, and any anomalies in the release log.

## Troubleshooting
- If invocation fails, capture the error payload, re-run with debug logging enabled, and escalate per rollback runbook.
