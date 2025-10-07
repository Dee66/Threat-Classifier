# Step Functions Orchestrated Inference (VPC-Only Pattern)

## Purpose
This guide captures the secure-by-default, cost-aware orchestration pattern for running asynchronous SageMaker inference behind a Step Functions state machine. Use it when front-line ingestion systems need a throttled, observable workflow instead of directly invoking the endpoint.

**Scope**
- API Gateway → Step Functions → SageMaker Async Inference
- All resources confined to private subnets with centralized egress controls
- Governance hooks for rollback, drift detection, and audit readiness

## Reference Architecture
1. **Ingress Layer (API Gateway)**
   - REST API deployed with a private endpoint inside the VPC using an interface VPC endpoint.
   - Enforces WAF rules, mutual TLS option lookup, and request size cap at 2 KB.
2. **State Machine Orchestration (Step Functions)**
   - `Choice` state evaluates request metadata (tenant tags, classification type) to route allowed workloads.
   - `Task` state triggers SageMaker Async Endpoint via the AWS SDK integration with IAM least-privilege role scoped to the approved Model Package ARN.
   - `Wait` state polls the inference completion S3 prefix with exponential backoff.
   - `Success`/`Failure` states push structured events to EventBridge for downstream observability.
3. **SageMaker Async Endpoint**
   - Endpoint deployed from an approved Model Package ARN, inheriting data capture, Model Monitor schedules, and CloudWatch alarms.
   - Runs inside private subnets with security groups permitting traffic only from the Step Functions VPC ENI.
4. **Result Publication**
   - Final `Task` posts responses to an encrypted SQS queue; downstream services consume via event-driven pattern.
   - Dead-letter queue (SQS) retains failed payload references for 30 days.

## Governance & Guardrails
- **IaC First**: Capture the API Gateway, Step Functions, IAM roles, and monitoring in AWS CDK within `infra/` to ensure repeatability.
- **Least Privilege IAM**: Use scoped policies allowing `sagemaker:InvokeEndpointAsync` only against tagged endpoints hosted from the Model Registry group. Deny wildcard `sagemaker:*`.
- **Cost & Ownership Tags**: Apply `CostCenter`, `App`, `Env`, and `DataSensitivity` tags at every resource construct to align with FinOps reporting.
- **Network Boundaries**: Require all components to use private subnets with dedicated VPC endpoints (SageMaker Runtime, Step Functions, CloudWatch Logs, S3). Deny public internet egress via NACLs and VPC routing.
- **Change Management**: Link state machine revisions to CI/CD change sets; require Change Manager approval before production promotions.

## FinOps Considerations
- **Async Invocation** allows batching and back-off, cutting peak endpoint capacity needs.
- **Capacity Planning**: Scale endpoint instance count using target utilization alarms (e.g., 60% CPU) to right-size ml.m5 instances.
- **Timeout & Retries**: Cap Step Functions retries to avoid runaway costs. Forward unrecoverable failures to the DLQ immediately.
- **S3 Lifecycle**: Configure staging buckets for async outputs with 30/90-day transitions to Glacier Deep Archive.
- **Observability Spend**: Reuse centralized CloudWatch dashboards; set metric filters to only retain actionable logs.

## Monitoring & Operations
- **CloudWatch Alarms**: Track `ExecutionsFailed`, `ExecutionsThrottled`, and SageMaker endpoint latency P95 with SNS notifications feeding the incident channel.
- **Model Monitor Hooks**: Keep data capture enabled so downstream monitoring jobs detect drift even for async requests.
- **CloudTrail & Audit**: Enable Step Functions logging (execution data, events) to CloudWatch Logs with retention 180 days, and ensure CloudTrail data events capture API Gateway and Step Functions activity.
- **Auto-Rollback**: Wire the deployment pipeline to roll back endpoint updates if `ExecutionsFailed` breaches the error budget within 15 minutes post-release.

## Implementation Plan (AWS CDK)
1. Extend the existing `infra/` app with a new `StepFunctionsStack` that accepts VPC, subnets, security groups, and Model Package ARN as parameters.
2. Define the state machine using `aws_stepfunctions` constructs with JSON Path validation for request payloads.
3. Attach an IAM role that imports the SageMaker execution role ARN, limiting actions to the registry-approved endpoints.
4. Create API Gateway Private Integration via `VpcLink` to invoke the state machine with request validation schema.
5. Register resources in Proton or StackSets for consistent multi-account rollout.
6. Add CDK aspect to enforce mandatory tags and deny public subnets at synth-time.

> ✅ Implemented in `infra/stepfunctions_stack.py`. The stack provisions:
> - VPC interface endpoints for Step Functions, API Gateway, SageMaker Runtime, SQS, and CloudWatch Logs.
> - KMS-managed SQS queues (results + DLQ) tagged with FinOps metadata.
> - A least-privilege execution role scoped to the async endpoint, result bucket prefix, and queues.
> - A guarded state machine that validates tenant/payload size, submits async inference, polls S3, and publishes to SQS with logging + X-Ray.

## Verification & Testing
- **Unit Tests**: Use `assertions` module to ensure IAM policies are least-privilege and that logs/alarms exist.
- **Integration Tests**: Run a Step Functions local mock (SAM or Step Functions Local) to validate the control flow before hitting AWS.
- **Canary Execution**: Deploy a dev stack that runs synthetic payloads hourly to confirm end-to-end health.

## Next Actions
- Implement the CDK stack (checklist item 8.2).
- Update deployment automation (checklist item 8.3) to include `cdk synth` for the state machine.
- Expand dashboards and runbooks to incorporate Step Functions metrics and troubleshooting paths.
