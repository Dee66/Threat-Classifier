# Demo Script & Talking Points

## Audience
Engineering leadership, MLOps architects, interview panel.

## Flow (15 minutes)
1. **Problem Statement (1 min)**
   - SOC teams triage noisy alerts; goal is fast severity classification.
   - Emphasize need for governance, cost control, and operational integrity.

2. **Architecture Walkthrough (4 min)**
   - Present diagram (docs/diagrams/shieldcraft_ai_high_level.drawio.md).
   - Highlight VPC-only SageMaker endpoint, KMS-encrypted buckets, IAM least-privilege.
   - Mention Model Monitor schedule and CloudWatch alarms for drift and errors.

3. **Training Story (2 min)**
   - Show `python scripts/create_monitor_baseline.py` output or metrics JSON.
   - Explain majority-class baseline vs TF-IDF uplift and how metrics inform Model Monitor.

4. **CI/CD Guardrails (2 min)**
   - Describe GitHub Actions CI (lint/tests/synth) and manual Deploy workflow with cost acknowledgment.
   - Reference release process doc and approvals.

5. **Live Demo (4 min)**
   - Run `poetry run pytest tests/integration/test_inference_roundtrip.py` to show end-to-end flow.
   - Optionally invoke endpoint (or local handler) with sample payload; display structured response.
   - Point to CloudWatch dashboard (screenshot) showing latency/5XX alarms.

6. **Operations & Runbooks (1 min)**
   - Summarize deploy/invoke/rollback/teardown runbooks.
   - Mention budgets, alerts, and future automation (scheduled shutdown Lambda).

7. **Roadmap & Q&A (1 min)**
   - Discuss governance backlog: model registry, OPA policies, payload limits.
   - Invite questions about trade-offs and cost management.

## Key Messages
- Security-by-design: private networking, KMS, IAM guardrails.
- FinOps awareness: budgets, lightweight models, caching, manual cost acknowledgement.
- Operational maturity: Model Monitor, CloudWatch alarms, runbooks, rollback strategy.

## Artifacts to Have Ready
- CloudWatch dashboard screenshot(s).
- Latest release tag + runbook notes.
- Metrics JSON showing baseline vs uplift.
- ADR summaries for quick reference.
