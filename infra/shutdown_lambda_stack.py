"""Lambda functions for automated endpoint lifecycle management."""

from __future__ import annotations

import logging

import aws_cdk as cdk
from alert_triage_classifier.config import AppConfig
from aws_cdk import (
    CfnOutput,
    Stack,
    Tags,
    aws_events as events,
    aws_events_targets as targets,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
)
from constructs import Construct

from .context import StackContext, StatusEmitter

logger = logging.getLogger(__name__)


class ShutdownLambdaStack(Stack):
    """Provision Lambda functions for endpoint lifecycle automation."""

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

        if self.app_config.finops.auto_shutdown_enabled:
            self.shutdown_function = self._create_shutdown_function()
            self.restart_function = self._create_restart_function()
            self._create_schedules()
            self._export_outputs()
            self.status.signal("LAMBDA", "Endpoint lifecycle automation configured")
        else:
            self.status.signal("LAMBDA", "Auto-shutdown disabled; skipping Lambda provisioning")

    def _apply_cost_tags(self) -> None:
        for key, value in self.context.tags().items():
            Tags.of(self).add(key, value)

    def _create_shutdown_function(self) -> lambda_.Function:
        role = iam.Role(
            self,
            "EndpointShutdownRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole")
            ],
        )

        endpoint_name = self.app_config.ml.inference.endpoint_name
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ManageTaggedEndpoints",
                actions=[
                    "sagemaker:DescribeEndpoint",
                    "sagemaker:StopEndpoint",
                    "sagemaker:UpdateEndpoint",
                    "sagemaker:ListTags",
                ],
                resources=[f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{endpoint_name}"],
                conditions={
                    "StringEquals": {
                        "sagemaker:TagKeys": ["AutoShutdown", "Environment"],
                    }
                },
            )
        )

        function_code = '''
import json
import boto3
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    """Shutdown tagged SageMaker endpoints during off-hours."""
    sagemaker = boto3.client('sagemaker')
    endpoint_name = event.get('endpoint_name')
    
    if not endpoint_name:
        logger.error("endpoint_name not provided in event")
        return {"statusCode": 400, "body": "endpoint_name required"}
    
    try:
        # Check if endpoint exists and has AutoShutdown tag
        response = sagemaker.describe_endpoint(EndpointName=endpoint_name)
        
        tags_response = sagemaker.list_tags(ResourceArn=response['EndpointArn'])
        tags = {tag['Key']: tag['Value'] for tag in tags_response.get('Tags', [])}
        
        if tags.get('AutoShutdown') != 'true':
            logger.info(f"Endpoint {endpoint_name} does not have AutoShutdown=true tag, skipping")
            return {"statusCode": 200, "body": "Endpoint not configured for auto-shutdown"}
        
        if response['EndpointStatus'] == 'InService':
            # Scale down to 0 instances by updating endpoint config
            sagemaker.update_endpoint(
                EndpointName=endpoint_name,
                EndpointConfigName=response['EndpointConfigName']
            )
            logger.info(f"Initiated shutdown for endpoint {endpoint_name}")
            return {"statusCode": 200, "body": f"Endpoint {endpoint_name} shutdown initiated"}
        else:
            logger.info(f"Endpoint {endpoint_name} is not InService, current status: {response['EndpointStatus']}")
            return {"statusCode": 200, "body": f"Endpoint status: {response['EndpointStatus']}"}
            
    except Exception as e:
        logger.error(f"Error managing endpoint {endpoint_name}: {str(e)}")
        return {"statusCode": 500, "body": f"Error: {str(e)}"}
'''

        function = lambda_.Function(
            self,
            "EndpointShutdownFunction",
            runtime=lambda_.Runtime.PYTHON_3_11,
            handler="index.lambda_handler",
            code=lambda_.Code.from_inline(function_code),
            role=role,
            timeout=cdk.Duration.minutes(5),
            log_retention=logs.RetentionDays.ONE_MONTH,
            environment={
                "ENDPOINT_NAME": endpoint_name,
            },
        )

        for key, value in self.context.tags().items():
            Tags.of(function).add(key, value)

        return function

    def _create_restart_function(self) -> lambda_.Function:
        role = iam.Role(
            self,
            "EndpointRestartRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole")
            ],
        )

        endpoint_name = self.app_config.ml.inference.endpoint_name
        role.add_to_policy(
            iam.PolicyStatement(
                sid="RestartTaggedEndpoints",
                actions=[
                    "sagemaker:DescribeEndpoint",
                    "sagemaker:UpdateEndpoint",
                    "sagemaker:ListTags",
                ],
                resources=[f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{endpoint_name}"],
                conditions={
                    "StringEquals": {
                        "sagemaker:TagKeys": ["AutoShutdown", "Environment"],
                    }
                },
            )
        )

        function_code = '''
import json
import boto3
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    """Restart tagged SageMaker endpoints during business hours."""
    sagemaker = boto3.client('sagemaker')
    endpoint_name = event.get('endpoint_name')
    
    if not endpoint_name:
        logger.error("endpoint_name not provided in event")
        return {"statusCode": 400, "body": "endpoint_name required"}
    
    try:
        response = sagemaker.describe_endpoint(EndpointName=endpoint_name)
        
        tags_response = sagemaker.list_tags(ResourceArn=response['EndpointArn'])
        tags = {tag['Key']: tag['Value'] for tag in tags_response.get('Tags', [])}
        
        if tags.get('AutoShutdown') != 'true':
            logger.info(f"Endpoint {endpoint_name} does not have AutoShutdown=true tag, skipping")
            return {"statusCode": 200, "body": "Endpoint not configured for auto-shutdown"}
        
        if response['EndpointStatus'] in ['OutOfService', 'Failed']:
            # Update endpoint to bring back online
            sagemaker.update_endpoint(
                EndpointName=endpoint_name,
                EndpointConfigName=response['EndpointConfigName']
            )
            logger.info(f"Initiated restart for endpoint {endpoint_name}")
            return {"statusCode": 200, "body": f"Endpoint {endpoint_name} restart initiated"}
        else:
            logger.info(f"Endpoint {endpoint_name} status: {response['EndpointStatus']}, no action needed")
            return {"statusCode": 200, "body": f"Endpoint status: {response['EndpointStatus']}"}
            
    except Exception as e:
        logger.error(f"Error managing endpoint {endpoint_name}: {str(e)}")
        return {"statusCode": 500, "body": f"Error: {str(e)}"}
'''

        function = lambda_.Function(
            self,
            "EndpointRestartFunction",
            runtime=lambda_.Runtime.PYTHON_3_11,
            handler="index.lambda_handler",
            code=lambda_.Code.from_inline(function_code),
            role=role,
            timeout=cdk.Duration.minutes(5),
            log_retention=logs.RetentionDays.ONE_MONTH,
            environment={
                "ENDPOINT_NAME": endpoint_name,
            },
        )

        for key, value in self.context.tags().items():
            Tags.of(function).add(key, value)

        return function

    def _create_schedules(self) -> None:
        """Create EventBridge schedules for shutdown and restart."""
        endpoint_name = self.app_config.ml.inference.endpoint_name

        # Shutdown schedule
        shutdown_rule = events.Rule(
            self,
            "EndpointShutdownSchedule",
            schedule=events.Schedule.expression(self.app_config.finops.shutdown_schedule),
            description=f"Automated shutdown for {endpoint_name} during off-hours",
        )
        shutdown_rule.add_target(
            targets.LambdaFunction(
                self.shutdown_function,
                event=events.RuleTargetInput.from_object({"endpoint_name": endpoint_name}),
            )
        )

        # Restart schedule
        restart_rule = events.Rule(
            self,
            "EndpointRestartSchedule",
            schedule=events.Schedule.expression(self.app_config.finops.restart_schedule),
            description=f"Automated restart for {endpoint_name} during business hours",
        )
        restart_rule.add_target(
            targets.LambdaFunction(
                self.restart_function,
                event=events.RuleTargetInput.from_object({"endpoint_name": endpoint_name}),
            )
        )

        for resource in (shutdown_rule, restart_rule):
            for key, value in self.context.tags().items():
                Tags.of(resource).add(key, value)

        self.status.signal("EVENTBRIDGE", "Endpoint lifecycle schedules configured")

    def _export_outputs(self) -> None:
        CfnOutput(
            self,
            "ShutdownFunctionArn",
            value=self.shutdown_function.function_arn,
            export_name=f"{self.stack_name}:ShutdownFunctionArn",
        )
        CfnOutput(
            self,
            "RestartFunctionArn",
            value=self.restart_function.function_arn,
            export_name=f"{self.stack_name}:RestartFunctionArn",
        )