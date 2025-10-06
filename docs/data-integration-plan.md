# Real Data Integration Strategy

This playbook explains how to introduce production telemetry into the Threat Classifier without sacrificing privacy, security, or FinOps discipline. It treats synthetic data as the default and unlocks real samples only when the business and compliance owners approve the guardrails described below.

## Guiding principles

1. **Security-by-design:** All ingestion happens inside private subnets. Each service (Glue, Step Functions, SageMaker) uses VPC endpoints, AWS KMS encryption, and IAM least-privilege roles with explicit `Condition` blocks on S3 prefixes and tags.
2. **Compliance first:** Only pre-approved data classes flow through the pipeline. DLP scans, PII tagging, and legal sign-off are required before promotion from the quarantine bucket.
3. **FinOps awareness:** Tier data storage and processing so we can cap spend-sampled slices for notebooks, Athena query quotas, S3 lifecycle policies, and per-environment cost tags.
4. **MLOps reliability:** Every stage surfaces metrics (drift, volume, schema) to CloudWatch and triggers rollback automation if anomalies appear.

## Architecture overview

| Stage | Purpose | Key Services | Controls |
| --- | --- | --- | --- |
| **Landing (Quarantine)** | Receive raw feeds via secure transfer (e.g., AWS Transfer Family, VPC PrivateLink) | S3 (private), AWS Transfer, KMS | Bucket policy denies public access, object lock, tagging (`DataClass`, `RetentionDays`), automated DLP scan via Lambda |
| **Curation** | Normalize and redact alerts for ML consumption | AWS Glue or AWS DataBrew jobs running in private subnets | Glue connections restricted to VPC, jobs assume `GlueCuratorRole` with S3 prefix restrictions, column-level masking |
| **Validation** | Enforce schema + taxonomy alignment before ML | Step Functions orchestrating Lambda (using `AlertRecord` schema) | Validation failures raise SecurityHub findings, SNS alerts to MLOps/PgM |
| **Feature Store / Prepared** | Store clean, versioned datasets for training & Model Monitor | S3 (versioned), AWS Glue Catalog, optional SageMaker Feature Store (offline) | Artifact immutability via versioned prefixes, automatic KMS re-encryption, lifecycle policies |
| **Analytics Sandbox** | Analysts explore on-demand with guardrails | Athena, Amazon EMR Serverless (optional) | Workgroup query limits, encryption at rest/in transit, identity federation, activity logged to CloudTrail |

All buckets live in the same account as the SageMaker project and are created via CDK with mandatory tags: `App=ThreatClassifier`, `Env={dev|staging|prod}`, `CostCenter=Security`. CDK synthesizes policies to deny access from non-approved VPC endpoints or principals.

## Data intake workflow

1. **Source registration:** Security engineering submits a request describing the telemetry feed (format, cadence, data classes). Compliance reviews the data sharing agreement.
2. **Access provisioning:** Platform creates a dedicated IAM role scoped to a single `s3://threat-classifier-quarantine/<source>/` prefix plus a Secrets Manager secret for API credentials if required.
3. **Landing & DLP scan:** Files land in the quarantine bucket. A S3 event triggers a Lambda that:
   - Runs Macie (or a custom PII detection job) against the object.
   - Emits findings to SecurityHub.
   - Copies only “clean” objects into the curated bucket; violations stay quarantined with a ticket opened in the SOC tracker.
4. **Curation job:** Nightly (or on-demand) AWS Glue job applies mapping templates (serde, timestamp normalization, severity translation) and writes to `s3://threat-classifier-curated/...` with partitioning on `ingest_date` and `tenant`.
5. **Schema gate:** Step Functions invokes the Python validator (`data/validate_dataset.py`) inside a Lambda or container. Failures move the batch to an `error/` prefix and alert Slack + email.
6. **Promotion to prepared zone:** Successful batches receive metadata in the Glue Data Catalog and an event payload is pushed to EventBridge, which triggers downstream training or Model Monitor updates.
7. **Monitoring:**
   - CloudWatch metrics track batch count, rejection rate, and DLP violations.
   - CloudWatch alarms trigger rollback automation (stop training, disable endpoint data capture) if rejection rate > threshold or incoming schema drifts.
   - SageMaker Model Monitor is updated with new baselines once prepared data is accepted.

## Privacy & compliance controls

- **Data minimization:** Only ingest fields required for triage classification. Default to masking payload bodies, keeping metadata (MITRE techniques, asset IDs, severity) when possible.
- **Retention policies:**
  - Quarantine objects auto-delete after 30 days if unused.
  - Curated datasets retain 180 days for drift analysis.
  - Prepared/training datasets retain 365 days, then transition to Glacier Deep Archive for cost savings.
- **Access separation:**
  - Analysts read curated data via Athena (read-only workgroup).
  - Training/inference pipelines assume service roles with `kms:Decrypt` only on project keys.
  - All human access requires SSO with MFA and session tagging.
- **Audit & lineage:** Use AWS Glue Data Catalog column-level lineage, coupled with AWS CloudTrail Lake to answer “who accessed what” questions for auditors.

## Cost optimization levers

- Compress data (Parquet + Snappy) in the curated/prepared zones.
- Apply S3 Intelligent-Tiering or lifecycle transitions after 30/90 days.
- Enforce Athena workgroup query limits and alert on spend via AWS Budgets tied to `CostCenter=Security` tag.
- Batch Glue jobs to off-peak hours and right-size DPUs; evaluate AWS EMR Serverless only if transformations exceed Glue limits.
- Use SageMaker Processing jobs with spot instances for heavy feature engineering, but revert to on-demand for production retraining windows requiring SLA guarantees.

## Implementation roadmap (phased)

| Phase | Outcomes | Notes |
| --- | --- | --- |
| **Phase 0 – Design sign-off** | Architecture reviewed with Security, Compliance, FinOps, and MLOps leads; CDK design complete | Align on data classes, retention, IAM boundaries |
| **Phase 1 – Infrastructure bootstrap** | CDK adds quarantine/curated/prepared buckets, IAM roles, Step Functions skeleton, EventBridge topics | Deployed to dev environment first; include CloudFormation outputs for role ARNs |
| **Phase 2 – DLP & schema gates** | Lambda-based DLP scan, Macie integration, validator Lambda using repository code | Unit tests and integration tests via Nox session (`nox -s data-ingest-tests`, to be added) |
| **Phase 3 – Source onboarding pilot** | Onboard low-volume source (e.g., synthetic SIEM feed) end-to-end | Validate logging, alarms, cost baselines |
| **Phase 4 – Production hardening** | Multi-AZ testing, failover drills, documentation updates, runbook sign-off | Ensure CloudWatch alarms feed OpsCenter and PagerDuty |

## Next steps for this repository

1. Extend the CDK stack (`infra/sagemaker_stack.py`) to provision the S3 buckets, Macie job, and Step Functions template described above.
2. Add Nox sessions that run data pipeline integration tests (trigger validator on sample batch, assert EventBridge payload).
3. Create runbooks (deploy, rollback, data ingestion incident response) referencing this strategy.
4. Work with compliance to populate a `docs/data-classification-matrix.md` enumerating allowed columns per data class.

By following this roadmap, we can safely transition from synthetic data to production telemetry while keeping privacy, cost, and operational resilience front and center.
