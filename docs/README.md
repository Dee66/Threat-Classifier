# Project Documentation

- [AWS CLI Setup](aws-cli-setup.md) - mandatory profile configuration, MFA, and FinOps tagging guidance.
- [Real Data Integration Strategy](data-integration-plan.md) - privacy-first ingestion roadmap covering quarantine, DLP, and cost controls.
- [Release Process](release-process.md) - branching, approvals, and deployment guardrails.
- [Training Job Manual Steps](training-job-manual.md) - CLI-driven workflow for the baseline model.
- **Architecture Decision Records**
	- [ADR 001: Baseline Architecture](adrs/ADR-001-baseline-architecture.md)
	- [ADR 002: Training Strategy](adrs/ADR-002-training-strategy.md)
	- [ADR 003: Deployment & Rollback](adrs/ADR-003-deploy-rollback.md)
- **Runbooks**
	- [Deploy](runbooks/deploy.md)
	- [Invoke](runbooks/invoke.md)
	- [Rollback](runbooks/rollback.md)
	- [Teardown](runbooks/teardown.md)
- [SageMaker Project Plan](sagemaker-project-plan.md) - milestone tracker and governance backlog.
- [Demo Script & Talking Points](demo-script.md) - interview-ready walkthrough.
- [FAQ](faq.md) - quick answers on latency, cost, scaling, security.
- [Lessons Learned & Future Enhancements](lessons-learned.md) - reflections and roadmap next steps.
- [Step Functions Orchestrated Inference](step-functions-orchestrated-inference.md) - VPC-only async workflow with governance guardrails *(updated with deployed resources).* 

When adding new documents, update this index to keep interview prep and reviewers oriented.
