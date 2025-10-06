# ADR-001: Baseline Architecture

- **Status:** Accepted
- **Date:** 2025-10-06

## Context

We need an interview-ready architecture that demonstrates enterprise-grade MLOps governance while keeping compute costs low. The system must:

- Confine all SageMaker resources to private subnets with customer-managed KMS keys.
- Provide audit-ready monitoring (Model Monitor, CloudWatch alarms, EventBridge forwarders).
- Support multi-environment deployments (dev/staging/prod) driven by configuration files.
- Avoid public endpoints and minimize operational overhead for a lightweight baseline model.

## Decision

Adopt a SageMaker-centric multi-account topology:

- Use AWS CDK to provision an endpoint per environment inside an existing VPC (private subnets, SGs provided via config).
- Store artifacts and captured data in encrypted S3 buckets (KMS alias supplied via config).
- Emit operational telemetry to CloudWatch, SNS, and EventBridge for drift and health signals.
- Keep the model lightweight (TF-IDF + Logistic Regression) to minimize inference cost during interviews while still demonstrating uplift vs baseline heuristics.

## Consequences

- Scaling to larger models (e.g., DistilBERT) remains straightforward because the governance scaffolding is already in place.
- Private networking implies we must manage VPC endpoints/NAT gateways for outbound access if future features require it.
- CDK stacks must be synthesized for each environment; automation handles this via dedicated workflows.
- Interview narrative can emphasize measurable uplift, cost governance, and security-by-design decisions.
