# Lessons Learned & Future Enhancements

## What Worked Well
- **Security-first design** ensured no rework was needed to satisfy governance questions.
- **Config-driven environments** made it easy to demo dev vs prod differences without code changes.
- **Lightweight model choice** kept demos fast and highlighted cost-awareness.
- **Runbooks & workflows** gave confidence to stakeholders interviewing for operational rigor.

## Challenges Encountered
- Balancing coverage between infrastructure tests and application code required iterative tuning of coverage thresholds.
- Local CDK synths can be noisy without AWS credentials; documenting dry-run steps mitigated confusion.
- Managing sys.path adjustments in tests for CDK imports highlighted the need for future packaging cleanup.

## Future Enhancements
1. **Model Registry Integration**
   - Publish training outputs to SageMaker Model Registry and deploy via approved package ARNs.
2. **Policy-as-Code**
   - Add Conftest/OPA checks to block CDK deploys missing required tags, instance classes, or network settings.
3. **Automated Teardown**
   - Schedule Lambda to power down dev endpoints after hours; include restart runbook.
4. **Advanced Monitoring**
   - Build CloudWatch dashboards summarizing latency, errors, drift metrics; include them in demo collateral.
5. **Payload Governance**
   - Enforce payload size limits and caller IAM tag checks at runtime with unit coverage.

## Interview Talking Points
- Showcases commitment to FinOps, security, and operational readiness.
- Provides a clear backlog demonstrating how candidate would continue maturing the platform post-hire.
