"""Step Functions stack orchestrating asynchronous SageMaker inference."""

from __future__ import annotations

import logging

import aws_cdk as cdk
from alert_triage_classifier.config import AppConfig
from aws_cdk import (
    CfnOutput,
    Stack,
    Tags,
    aws_ec2 as ec2,
    aws_iam as iam,
    aws_logs as logs,
    aws_s3 as s3,
    aws_sqs as sqs,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as tasks,
)
from constructs import Construct

from .context import StackContext, StatusEmitter
from .networking import provision_networking

logger = logging.getLogger(__name__)


class StepFunctionsStack(Stack):
    """Provision a VPC-scoped Step Functions state machine for async inference."""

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

        self._apply_cost_tags()

        self.networking = provision_networking(self, self.context, self.status)
        self.async_output_bucket = s3.Bucket.from_bucket_name(
            self,
            "AsyncResultBucket",
            self.context.storage.logs_bucket,
        )

        self.dead_letter_queue, self.result_queue = self._provision_queues()
        self.log_group = self._create_log_group()
        self.state_machine_role = self._create_state_machine_role()
        self._provision_interface_endpoints()

        self.state_machine = self._create_state_machine()
        self._export_outputs()
        self.status.signal("STEPFUNCTIONS", "Async inference state machine synthesized")

    # ------------------------------------------------------------------
    # Tagging utilities
    # ------------------------------------------------------------------
    def _apply_cost_tags(self) -> None:
        for key, value in self.context.tags().items():
            Tags.of(self).add(key, value)

    # ------------------------------------------------------------------
    # Supporting resources
    # ------------------------------------------------------------------
    def _provision_queues(self) -> tuple[sqs.Queue, sqs.Queue]:
        config = self.context.step_functions

        dead_letter_queue = sqs.Queue(
            self,
            "AsyncInferenceDlq",
            queue_name=config.dead_letter_queue_name,
            encryption=sqs.QueueEncryption.KMS_MANAGED,
            enforce_ssl=True,
            retention_period=cdk.Duration.days(min(config.result_retention_days * 2, 14)),
            visibility_timeout=cdk.Duration.seconds(max(config.invocation_timeout_seconds, 30)),
        )

        result_queue = sqs.Queue(
            self,
            "AsyncInferenceResultQueue",
            queue_name=config.result_queue_name,
            encryption=sqs.QueueEncryption.KMS_MANAGED,
            enforce_ssl=True,
            retention_period=cdk.Duration.days(config.result_retention_days),
            dead_letter_queue=sqs.DeadLetterQueue(queue=dead_letter_queue, max_receive_count=3),
            visibility_timeout=cdk.Duration.seconds(config.invocation_timeout_seconds + 30),
        )

        for resource in (dead_letter_queue, result_queue):
            for key, value in self.context.tags().items():
                Tags.of(resource).add(key, value)

        self.status.signal("SQS", "Result and DLQ queues provisioned")
        return dead_letter_queue, result_queue

    def _create_log_group(self) -> logs.LogGroup:
        config = self.context.step_functions
        log_group = logs.LogGroup(
            self,
            "StateMachineLogs",
            retention=self._resolve_log_retention(config.log_retention_days),
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        Tags.of(log_group).add("App", self.context.application_name)
        Tags.of(log_group).add("Env", self.context.environment)
        return log_group

    @staticmethod
    def _resolve_log_retention(days: int) -> logs.RetentionDays:
        mapping = {
            1: logs.RetentionDays.ONE_DAY,
            3: logs.RetentionDays.THREE_DAYS,
            5: logs.RetentionDays.FIVE_DAYS,
            7: logs.RetentionDays.ONE_WEEK,
            14: logs.RetentionDays.TWO_WEEKS,
            30: logs.RetentionDays.ONE_MONTH,
            60: logs.RetentionDays.TWO_MONTHS,
            90: logs.RetentionDays.THREE_MONTHS,
            120: logs.RetentionDays.FOUR_MONTHS,
            150: logs.RetentionDays.FIVE_MONTHS,
            180: logs.RetentionDays.SIX_MONTHS,
            365: logs.RetentionDays.ONE_YEAR,
            730: logs.RetentionDays.TWO_YEARS,
            1825: logs.RetentionDays.FIVE_YEARS,
            3650: logs.RetentionDays.TEN_YEARS,
        }
        if days not in mapping:
            msg = f"Unsupported log retention value: {days} days"
            raise ValueError(msg)
        return mapping[days]

    def _create_state_machine_role(self) -> iam.Role:
        inference_settings = self.context.ml.inference
        prefix = inference_settings.async_output_prefix or ""

        role = iam.Role(
            self,
            "StepFunctionsExecutionRole",
            assumed_by=iam.ServicePrincipal("states.amazonaws.com"),
            description="Least-privilege role for orchestrated async inference",
        )

        endpoint_arn = f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{inference_settings.endpoint_name}"
        role.add_to_policy(
            iam.PolicyStatement(
                sid="InvokeAsyncEndpoint",
                actions=["sagemaker:InvokeEndpointAsync"],
                resources=[endpoint_arn],
            )
        )

        list_condition = {"StringLike": {"s3:prefix": [f"{prefix}/*"]}} if prefix else None

        list_statement = iam.PolicyStatement(
            sid="ListAsyncResults",
            actions=["s3:ListBucket"],
            resources=[self.async_output_bucket.bucket_arn],
        )
        if list_condition:
            list_statement.add_conditions(list_condition)
        role.add_to_policy(list_statement)

        read_resources = [self.async_output_bucket.arn_for_objects(f"{prefix}/*") if prefix else self.async_output_bucket.arn_for_objects("*")]
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ReadAsyncResults",
                actions=["s3:GetObject"],
                resources=read_resources,
            )
        )

        self.result_queue.grant_send_messages(role)
        self.dead_letter_queue.grant_send_messages(role)

        self.status.signal("IAM", "State machine IAM role configured")
        return role

    def _provision_interface_endpoints(self) -> None:
        subnet_selection = self.networking.subnet_selection or ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS)
        security_groups = self.networking.security_groups or None
        services = {
            "StepFunctionsVpcEndpoint": ec2.InterfaceVpcEndpointAwsService.STEP_FUNCTIONS,
            "ApiGatewayVpcEndpoint": ec2.InterfaceVpcEndpointAwsService.APIGATEWAY,
            "SageMakerRuntimeVpcEndpoint": ec2.InterfaceVpcEndpointAwsService.SAGEMAKER_RUNTIME,
            "CloudWatchLogsEndpoint": ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_LOGS,
            "SqsEndpoint": ec2.InterfaceVpcEndpointAwsService.SQS,
        }

        for logical_id, service in services.items():
            ec2.InterfaceVpcEndpoint(
                self,
                logical_id,
                vpc=self.networking.vpc,
                service=service,
                private_dns_enabled=True,
                security_groups=security_groups,
                subnets=subnet_selection,
            )
        self.status.signal("VPC", "Interface endpoints provisioned for async workflow")

    # ------------------------------------------------------------------
    # State machine definition
    # ------------------------------------------------------------------
    def _create_state_machine(self) -> sfn.StateMachine:
        config = self.context.step_functions
        inference_settings = self.context.ml.inference
        prefix = inference_settings.async_output_prefix or ""

        failure_state = sfn.Fail(self, "RejectRequest", cause="Tenant or payload guardrail violated")
        success_state = sfn.Succeed(self, "PublishSuccess")

        submit_async = tasks.CallAwsService(
            self,
            "SubmitAsyncInference",
            service="sagemaker",
            action="invokeEndpointAsync",
            iam_resources=[f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{inference_settings.endpoint_name}"],
            parameters={
                "EndpointName": inference_settings.endpoint_name,
                "ContentType.$": "$.metadata.contentType",
                "InferenceId.$": "$.metadata.requestId",
                "InputLocation.$": "$.payload.inputS3Uri",
                "InvocationTimeoutSeconds": config.invocation_timeout_seconds,
            },
            result_path="$.asyncRequest",
        )

        wait_for_completion = sfn.Wait(
            self,
            "WaitForCompletion",
            time=sfn.WaitTime.duration(cdk.Duration.seconds(config.poll_interval_seconds)),
        )

        s3_key_format = f"{prefix}/{{}}/output.json" if prefix else "{}"
        poll_async_result = tasks.CallAwsService(
            self,
            "PollAsyncResult",
            service="s3",
            action="getObject",
            iam_resources=[self.async_output_bucket.arn_for_objects("*")],
            parameters={
                "Bucket": self.async_output_bucket.bucket_name,
                "Key.$": f"States.Format('{s3_key_format}', $.metadata.requestId)",
            },
            result_path="$.pollResult",
        )

        publish_result = tasks.CallAwsService(
            self,
            "PublishResult",
            service="sqs",
            action="sendMessage",
            iam_resources=[self.result_queue.queue_arn],
            parameters={
                "QueueUrl": self.result_queue.queue_url,
                "MessageBody.$": "States.JsonToString($.pollResult)",
            },
            result_path=sfn.JsonPath.DISCARD,
        ).next(success_state)

        complete_branch = submit_async.next(wait_for_completion).next(poll_async_result).next(publish_result)

        payload_limit_bytes = config.payload_size_kb_limit * 1024
        tenant_conditions = [sfn.Condition.string_equals("$.metadata.tenant", tenant) for tenant in config.allowed_tenants]
        combined_condition = sfn.Condition.and_(
            sfn.Condition.number_less_than_equals("$.metadata.payloadBytes", payload_limit_bytes),
            sfn.Condition.or_(*tenant_conditions) if len(tenant_conditions) > 1 else tenant_conditions[0],
        )

        validate_request = sfn.Choice(self, "ValidateRequest")
        validate_request.when(combined_condition, complete_branch)
        validate_request.otherwise(failure_state)

        state_machine = sfn.StateMachine(
            self,
            "AsyncInferenceStateMachine",
            state_machine_name=config.state_machine_name,
            definition=validate_request,
            timeout=cdk.Duration.minutes(30),
            tracing_enabled=config.tracing_enabled,
            logs=sfn.LogOptions(
                destination=self.log_group,
                level=sfn.LogLevel.ALL,
                include_execution_data=False,
            ),
            role=self.state_machine_role,
        )

        for resource in (state_machine,):
            for key, value in self.context.tags().items():
                Tags.of(resource).add(key, value)

        return state_machine

    # ------------------------------------------------------------------
    # Outputs
    # ------------------------------------------------------------------
    def _export_outputs(self) -> None:
        CfnOutput(
            self,
            "StateMachineArn",
            value=self.state_machine.state_machine_arn,
            export_name=f"{self.stack_name}:StateMachineArn",
        )
        CfnOutput(
            self,
            "ResultQueueUrl",
            value=self.result_queue.queue_url,
            export_name=f"{self.stack_name}:ResultQueueUrl",
        )
        CfnOutput(
            self,
            "ResultDlqUrl",
            value=self.dead_letter_queue.queue_url,
            export_name=f"{self.stack_name}:ResultDlqUrl",
        )
