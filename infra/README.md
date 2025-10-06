# Infrastructure Stack

The `infra/` package contains AWS CDK code that provisions the SageMaker environment.

Key responsibilities:
- VPC-only networking and security groups for training/inference.
- S3 buckets for model artifacts, immutable data-capture prefixes, and monitoring baselines (with lifecycle policies).
- IAM roles with least-privilege policies for SageMaker jobs and automation.
- Environment-aware endpoint configuration (async in dev, scaled redundancy in prod).
- SageMaker Model Monitor schedules, CloudWatch alarms, SNS notifications, and EventBridge integrations for drift detection.
- AWS Budgets guardrail tied to FinOps cost tags.

Run `poetry run cdk synth` (once added) or the forthcoming Nox session to validate changes before deployment. Keep this README updated as the stack evolves.
