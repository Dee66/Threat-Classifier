"""Production-ready SageMaker deployment stack with FinOps guardrails."""

from __future__ import annotations

import logging

import aws_cdk as cdk
from alert_triage_classifier.config import AppConfig
from aws_cdk import (
    CfnOutput,
    Stack,
    Tags,
    aws_budgets as budgets,
    aws_cloudwatch as cw,
    aws_cloudwatch_actions as cw_actions,
    aws_events as events,
    aws_events_targets as events_targets,
    aws_kms as kms,
    aws_logs as logs,
)
from constructs import Construct

from .context import StackContext, StatusEmitter
from .iam_roles import IamResources, provision_iam_roles
from .networking import NetworkingResources, provision_networking
from .sagemaker_endpoint import SageMakerEndpointResources, provision_sagemaker_endpoint
from .sagemaker_registry import ModelRegistryResources, provision_model_registry
from .sagemaker_monitoring import ModelMonitoringResources, configure_model_monitoring
from .sns_topics import resolve_notification_topics
from .storage_resources import StorageResources, provision_storage

logger = logging.getLogger(__name__)


class SageMakerStack(Stack):
    """Primary infrastructure stack for the training + inference surfaces."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        app_config: AppConfig,
        context: StackContext | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)
        self.app_config = app_config
        self.context = context or StackContext(app_config=app_config)
        self.status = StatusEmitter(self, logger)

        self.kms_alias_arn = f"arn:aws:kms:{self.region}:{self.account}:{self.context.aws.kms_key_alias}"
        self.storage_kms_key = kms.Key.from_key_arn(self, "StorageKmsKey", self.context.storage.kms_key_id)

        self._apply_cost_tags()

        self.sns_topics = resolve_notification_topics(self, self.context, self.status)
        self.event_bus = events.EventBus.from_event_bus_arn(
            self,
            "OperationsEventBus",
            self.context.monitoring.eventbridge_bus,
        )

        self.networking: NetworkingResources = provision_networking(self, self.context, self.status)
        self.storage: StorageResources = provision_storage(
            self,
            self.context,
            self.status,
            storage_kms_key=self.storage_kms_key,
        )
        self.iam: IamResources = provision_iam_roles(
            self,
            self.context,
            self.status,
            storage=self.storage,
            kms_alias_arn=self.kms_alias_arn,
            sns_topics=self.sns_topics,
        )

        self.registry: ModelRegistryResources = provision_model_registry(
            self,
            self.context,
            self.status,
        )

        self._grant_storage_access()

        self.endpoint_resources: SageMakerEndpointResources = provision_sagemaker_endpoint(
            self,
            self.context,
            self.status,
            networking=self.networking,
            storage=self.storage,
            iam_resources=self.iam,
        )
        self.monitoring_resources: ModelMonitoringResources = configure_model_monitoring(
            self,
            self.context,
            self.status,
            networking=self.networking,
            storage=self.storage,
            iam_resources=self.iam,
            endpoint_resources=self.endpoint_resources,
        )

        self._configure_cloudwatch_alarms()
        self._configure_stepfunctions_monitoring()
        self._configure_finops_budget()
        self._register_operational_events()
        self._export_stack_outputs()
        self.status.signal("STACK", "SageMaker stack synthesis complete")

    # ------------------------------------------------------------------
    # Tagging & shared utilities
    # ------------------------------------------------------------------
    def _apply_cost_tags(self) -> None:
        for key, value in self.context.tags().items():
            Tags.of(self).add(key, value)

    # ------------------------------------------------------------------
    # Storage grants
    # ------------------------------------------------------------------
    def _grant_storage_access(self) -> None:
        self.storage.data_capture_bucket.grant_read_write(self.iam.execution_role)
        if self.iam.monitoring_role is not None:
            self.storage.data_capture_bucket.grant_read_write(self.iam.monitoring_role)

    # ------------------------------------------------------------------
    # Monitoring & observability
    # ------------------------------------------------------------------
    def _configure_cloudwatch_alarms(self) -> None:
        endpoint_name = self.app_config.ml.inference.endpoint_name
        variant_name = "Primary"

        alarm_actions = [cw_actions.SnsAction(topic) for topic in self.sns_topics]

        latency_threshold = 250_000 if self.context.environment != "prod" else 150_000
        latency_alarm = cw.Alarm(
            self,
            "P95LatencyAlarm",
            metric=cw.Metric(
                namespace="AWS/SageMaker",
                metric_name="ModelLatency",
                statistic="p95",
                period=cdk.Duration.minutes(1),
                dimensions_map={
                    "EndpointName": endpoint_name,
                    "VariantName": variant_name,
                },
            ),
            evaluation_periods=3,
            datapoints_to_alarm=2,
            threshold=latency_threshold,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        latency_alarm.add_alarm_action(*alarm_actions)
        latency_alarm.add_ok_action(*alarm_actions)

        error_threshold = 1 if self.context.environment != "prod" else 3
        error_alarm = cw.Alarm(
            self,
            "Invocation5XXAlarm",
            metric=cw.Metric(
                namespace="AWS/SageMaker",
                metric_name="Invocation5XXErrors",
                statistic="Sum",
                period=cdk.Duration.minutes(5),
                dimensions_map={
                    "EndpointName": endpoint_name,
                    "VariantName": variant_name,
                },
            ),
            evaluation_periods=1,
            threshold=error_threshold,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        error_alarm.add_alarm_action(*alarm_actions)
        error_alarm.add_ok_action(*alarm_actions)

        if self.monitoring_resources.schedule is not None:
            schedule_name = self.context.monitoring.model_monitor_schedule or self.monitoring_resources.schedule.ref
            monitor_alarm = cw.Alarm(
                self,
                "ModelMonitorViolationAlarm",
                metric=cw.Metric(
                    namespace="aws/sagemaker/ModelQuality",
                    metric_name="Violations",
                    statistic="Sum",
                    period=cdk.Duration.minutes(5),
                    dimensions_map={
                        "MonitoringScheduleName": schedule_name,
                    },
                ),
                evaluation_periods=1,
                threshold=0,
                comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
                treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
            )
            monitor_alarm.add_alarm_action(*alarm_actions)
            monitor_alarm.add_ok_action(*alarm_actions)

        logs.LogGroup(
            self,
            "InferenceAccessLogs",
            retention=logs.RetentionDays.ONE_MONTH if self.context.environment != "prod" else logs.RetentionDays.THREE_MONTHS,
        )
        self.status.signal("CLOUDWATCH", "CloudWatch alarms configured")

    def _configure_stepfunctions_monitoring(self) -> None:
        """Configure CloudWatch alarms and dashboards for Step Functions state machine."""
        state_machine_name = self.app_config.step_functions.state_machine_name
        alarm_actions = [cw_actions.SnsAction(topic) for topic in self.sns_topics]

        # Step Functions execution failure alarm
        execution_failed_alarm = cw.Alarm(
            self,
            "StepFunctionsExecutionFailedAlarm",
            metric=cw.Metric(
                namespace="AWS/States",
                metric_name="ExecutionsFailed",
                statistic="Sum",
                period=cdk.Duration.minutes(5),
                dimensions_map={"StateMachineArn": f"arn:aws:states:{self.region}:{self.account}:stateMachine:{state_machine_name}"},
            ),
            evaluation_periods=1,
            threshold=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        execution_failed_alarm.add_alarm_action(*alarm_actions)
        execution_failed_alarm.add_ok_action(*alarm_actions)

        # Step Functions execution throttled alarm
        execution_throttled_alarm = cw.Alarm(
            self,
            "StepFunctionsExecutionThrottledAlarm",
            metric=cw.Metric(
                namespace="AWS/States",
                metric_name="ExecutionThrottled",
                statistic="Sum",
                period=cdk.Duration.minutes(5),
                dimensions_map={"StateMachineArn": f"arn:aws:states:{self.region}:{self.account}:stateMachine:{state_machine_name}"},
            ),
            evaluation_periods=2,
            threshold=5,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        execution_throttled_alarm.add_alarm_action(*alarm_actions)
        execution_throttled_alarm.add_ok_action(*alarm_actions)

        # CloudWatch dashboard for Step Functions metrics
        dashboard = cw.Dashboard(
            self,
            "StepFunctionsDashboard",
            dashboard_name=f"ThreatClassifier-StepFunctions-{self.context.environment}",
        )

        dashboard.add_widgets(
            cw.GraphWidget(
                title="Step Functions Executions",
                left=[
                    cw.Metric(
                        namespace="AWS/States",
                        metric_name="ExecutionsStarted",
                        statistic="Sum",
                        dimensions_map={"StateMachineArn": f"arn:aws:states:{self.region}:{self.account}:stateMachine:{state_machine_name}"},
                    ),
                    cw.Metric(
                        namespace="AWS/States",
                        metric_name="ExecutionsSucceeded",
                        statistic="Sum",
                        dimensions_map={"StateMachineArn": f"arn:aws:states:{self.region}:{self.account}:stateMachine:{state_machine_name}"},
                    ),
                    cw.Metric(
                        namespace="AWS/States",
                        metric_name="ExecutionsFailed",
                        statistic="Sum",
                        dimensions_map={"StateMachineArn": f"arn:aws:states:{self.region}:{self.account}:stateMachine:{state_machine_name}"},
                    ),
                ],
                width=12,
                height=6,
            ),
            cw.GraphWidget(
                title="Step Functions Execution Duration",
                left=[
                    cw.Metric(
                        namespace="AWS/States",
                        metric_name="ExecutionTime",
                        statistic="Average",
                        dimensions_map={"StateMachineArn": f"arn:aws:states:{self.region}:{self.account}:stateMachine:{state_machine_name}"},
                    ),
                ],
                width=12,
                height=6,
            ),
        )
        self.status.signal("STEPFUNCTIONS_MONITORING", "Step Functions CloudWatch monitoring configured")

    def _configure_finops_budget(self) -> None:
        operations_topic = self.app_config.monitoring.sns_topics.get("operations")
        if not operations_topic:
            logger.warning("Operations SNS topic not configured; skipping budgets notification wiring")
            return

        budgets.CfnBudget(
            self,
            "MonthlyCostBudget",
            budget=budgets.CfnBudget.BudgetDataProperty(
                budget_type="COST",
                time_unit="MONTHLY",
                budget_limit=budgets.CfnBudget.SpendProperty(
                    amount=self.app_config.finops.budget_threshold_usd,
                    unit="USD",
                ),
                cost_types=budgets.CfnBudget.CostTypesProperty(
                    include_tax=True,
                    include_subscription=True,
                    use_amortized=True,
                    use_blended=False,
                ),
                cost_filters={
                    "TagKeyValue": [
                        f"App${self.context.application_name}",
                        f"Env${self.context.environment}",
                    ]
                },
            ),
            notifications_with_subscribers=[
                budgets.CfnBudget.NotificationWithSubscribersProperty(
                    notification=budgets.CfnBudget.NotificationProperty(
                        comparison_operator="GREATER_THAN",
                        threshold=90.0,
                        threshold_type="PERCENTAGE",
                        notification_type="ACTUAL",
                    ),
                    subscribers=[
                        budgets.CfnBudget.SubscriberProperty(
                            address=operations_topic,
                            subscription_type="SNS",
                        )
                    ],
                )
            ],
        )
        self.status.signal("FINOPS", "AWS Budgets threshold configured")

    def _register_operational_events(self) -> None:
        rule = events.Rule(
            self,
            "EndpointStateChangeRule",
            description="Forward SageMaker endpoint state changes to central EventBridge bus",
            event_pattern=events.EventPattern(
                source=["aws.sagemaker"],
                detail_type=["SageMaker Endpoint State Change"],
                detail={"EndpointName": [self.app_config.ml.inference.endpoint_name]},
            ),
        )
        rule.add_target(events_targets.EventBus(self.event_bus))
        rule.node.add_dependency(self.endpoint_resources.endpoint)
        self.status.signal("EVENTBRIDGE", "Endpoint state change forwarding enabled")

    def _export_stack_outputs(self) -> None:
        CfnOutput(
            self,
            "ExecutionRoleArnOutput",
            value=self.iam.execution_role.role_arn,
            export_name=f"{self.stack_name}:ExecutionRoleArn",
        )
        CfnOutput(
            self,
            "EndpointNameOutput",
            value=self.endpoint_resources.endpoint.attr_endpoint_name,
            export_name=f"{self.stack_name}:EndpointName",
        )
        CfnOutput(
            self,
            "ArtifactBucketOutput",
            value=self.storage.artifact_bucket.bucket_name,
            export_name=f"{self.stack_name}:ArtifactBucket",
        )
        CfnOutput(
            self,
            "DataCaptureBucketOutput",
            value=self.storage.data_capture_bucket.bucket_name,
            export_name=f"{self.stack_name}:DataCaptureBucket",
        )
        CfnOutput(
            self,
            "ModelPackageGroupArnOutput",
            value=self.registry.package_group.attr_model_package_group_arn,
            export_name=f"{self.stack_name}:ModelPackageGroupArn",
        )
        self.status.signal("OUTPUTS", "Stack outputs exported for cross-stack references")
