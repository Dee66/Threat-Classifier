# FAQ

## Latency Expectations
- **Q:** What latency do we target in production?
- **A:** P95 latency alarm thresholds are 250 ms (non-prod) and 150 ms (prod). The lightweight scikit-learn model keeps cold starts low; scaling to larger models would require instance sizing or inference optimization (e.g., async mode).

## Cost Management
- **Q:** How do we prevent runaway costs?
- **A:** Budgets via AWS Budgets, SNS alerts, manual deploy confirmations, and scheduled teardown plans. Async inference and data capture percentages are configurable per environment for cost tuning.

## Scaling Strategy
- **Q:** How would you scale the model for higher throughput?
- **A:** Increase instance count or class, enable auto-scaling policies, or switch to Multi-Model Endpoints. Governance guardrails (private VPC, KMS, IAM) remain unchanged.

## Retraining Cadence
- **Q:** How often do we retrain?
- **A:** Currently manual, triggered when Model Monitor reports drift or monthly review. Plan includes managed SageMaker Pipelines for scheduled retraining once governance sign-off occurs.

## Security Controls
- **Q:** Are we exposed to the public internet?
- **A:** No. Endpoints run in private subnets with network isolation enabled. Monitoring and async jobs reuse the same VPC resources.

## Incident Response
- **Q:** What happens if predictions degrade?
- **A:** Model Monitor alarms trigger SNS notifications; operators follow the rollback runbook, restore previous model, and investigate drift using captured data.

## Future Enhancements
- **Q:** What’s on the roadmap?
- **A:** Model registry integration, policy-as-code enforcement, payload validation, scheduled endpoint shutdown, and advanced dashboards.
