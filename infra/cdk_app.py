# Entry point for CDK app

from __future__ import annotations

from typing import Tuple

import aws_cdk as cdk
from alert_triage_classifier.config import AppConfig, get_config

from infra import SageMakerStack, StepFunctionsStack, ShutdownLambdaStack
from infra.cloudtrail_stack import CloudTrailStack


def build_app(config: AppConfig | None = None) -> Tuple[cdk.App, str, AppConfig]:
    """Construct the CDK app and associated stack id for the provided config."""

    resolved_config = config or get_config()
    app = cdk.App()

    stack_env = cdk.Environment(account=resolved_config.aws.account_id, region=resolved_config.aws.region)
    stack_id = f"ThreatClassifierStack-{resolved_config.environment}"

    # Deploy CloudTrail first for comprehensive audit logging
    if resolved_config.monitoring.cloudtrail_enabled:
        CloudTrailStack(app, f"ThreatClassifierCloudTrail-{resolved_config.environment}", app_config=resolved_config, env=stack_env)
    
    SageMakerStack(app, stack_id, app_config=resolved_config, env=stack_env)
    StepFunctionsStack(app, f"ThreatClassifierStepFunctions-{resolved_config.environment}", app_config=resolved_config, env=stack_env)
    ShutdownLambdaStack(app, f"ThreatClassifierShutdown-{resolved_config.environment}", app_config=resolved_config, env=stack_env)
    return app, stack_id, resolved_config


def synthesize(config: AppConfig | None = None) -> Tuple[str, AppConfig]:
    """Synthesize the CDK app, returning the stack id and resolved config."""

    app, stack_id, resolved_config = build_app(config)
    app.synth()
    return stack_id, resolved_config


if __name__ == "__main__":
    synthesize()
