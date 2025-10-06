# CloudWatch Dashboard Evidence

## Purpose
Capture proof of our VPC-scoped observability posture for interviews and audits. Each screenshot aligns to a quick talking point (latency, error handling, monitoring automation, cost posture).

> **Note:** Replace the placeholder image names with real captures from your AWS account before presenting. Store the actual files under `docs/assets/cloudwatch/`.

---

## 1. Endpoint Health Overview
- **What to capture:** Custom CloudWatch dashboard panel showing invocation count, 5xx error rate, and P95 latency across the `ThreatClassifierEndpoint`.
- **Why it matters:** Demonstrates we watch service-level metrics, enabling rapid rollback decisions.
- **File:** `docs/assets/cloudwatch/endpoint-health.png` _(placeholder)_

## 2. Model Monitor Violations
- **What to capture:** Metric widget or alarm details for `ModelMonitor/RulesViolated` tied to our monitoring schedule.
- **Why it matters:** Proves concept drift detection is wired into alerts, satisfying governance mandates.
- **File:** `docs/assets/cloudwatch/model-monitor-alarms.png` _(placeholder)_

## 3. Cost & Utilization Snapshot
- **What to capture:** Usage report panel that correlates invocations to instance-hour consumption or reserved concurrency.
- **Why it matters:** Supports the FinOps story—decisions balance latency targets and spend.
- **File:** `docs/assets/cloudwatch/cost-utilization.png` _(placeholder)_

## 4. Scheduled Shutdown Evidence (Dev/Staging)
- **What to capture:** CloudWatch Events (EventBridge) or Lambda metrics showing after-hours endpoint scale-down.
- **Why it matters:** Shows automated cost governance for non-prod environments.
- **File:** `docs/assets/cloudwatch/scheduled-shutdown.png` _(placeholder)_

---

## How to Grab the Screenshots
1. Launch the AWS Console using the least-privilege Ops role.
2. Navigate to CloudWatch → Dashboards. Select the `ThreatClassifierOps` dashboard (or equivalent). If it doesn’t exist yet, create widgets reflecting the metrics above.
3. Use the “Actions → Export” feature or the browser screenshot tool while ensuring tenant data isn’t visible.
4. Save PNG files into `docs/assets/cloudwatch/` and update the filenames above.

## Interview Talking Points
- Every dashboard widget ties back to an automated alarm and on-call runbook.
- Data never leaves the VPC; dashboards pull from secured log groups.
- Screenshots are rotated quarterly to prove controls stay active.
