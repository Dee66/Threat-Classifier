"""Automation helpers for packaging and (optionally) deploying the endpoint.

The script keeps infrastructure actions guarded so we never incur cost by
mistake. By default it packages artifacts and synthesizes the CDK stack. Actual
`cdk deploy` and `cdk destroy` executions require explicit environment
acknowledgements.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Iterable

import boto3  # type: ignore[import-not-found]

from alert_triage_classifier.config import AppConfig, load_config
from alert_triage_classifier.packaging import (
    build_model_tarball,
    compute_artifact_sha256,
    default_output_path,
    register_model_package,
    resolve_source_dir,
    upload_to_s3,
)
from infra import cdk_app
from scripts.validate_policies import PolicyValidator

LOGGER = logging.getLogger("deployment_workflow")
DEPLOY_CONFIRM_ENV = "THREAT_DEPLOY_CONFIRM"
DESTROY_CONFIRM_ENV = "THREAT_DESTROY_CONFIRM"
CDK_BIN_ENV = "THREAT_CDK_BIN"
CDK_DEFAULT_BIN = "npx"
CDK_COMMAND = "cdk"


def _stack_id(config: AppConfig) -> str:
    return f"ThreatClassifierStack-{config.environment}"


def _stepfunctions_stack_id(config: AppConfig) -> str:
    return f"ThreatClassifierStepFunctions-{config.environment}"


def _load_metrics(config: AppConfig) -> dict[str, Any] | None:
    metrics_path = config.ml.training.metrics_path_obj
    if not metrics_path.exists():
        return None
    try:
        return json.loads(metrics_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        LOGGER.warning("Metrics file %s is not valid JSON; skipping attachment", metrics_path)
        return None


def _package_metadata(config: AppConfig, artifact: Path) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "environment": config.environment,
        "artifact_sha256": compute_artifact_sha256(artifact),
    }
    metrics = _load_metrics(config)
    if metrics is not None:
        metadata["metrics"] = metrics
    return metadata


def _package_artifacts(config: AppConfig, *, upload: bool, register: bool) -> tuple[Path, str | None]:
    source_dir = resolve_source_dir(config, None)
    output_path = default_output_path(config)
    tarball = build_model_tarball(source_dir, output_path)
    s3_key = config.ml.inference.model_artifact_key.lstrip("/")
    should_upload = upload or register
    model_data_url: str | None = None

    if register and not upload:
        LOGGER.info("Register flag implies upload; will push artifact to S3 before registry publication.")

    if should_upload:
        upload_to_s3(tarball, config=config, s3_key=s3_key)
        model_data_url = f"s3://{config.storage.model_artifacts_bucket}/{s3_key}"

    package_arn: str | None = None
    if register:
        if not model_data_url:
            raise RuntimeError("Model registry registration requires the artifact to be uploaded to S3")
        session = boto3.Session(region_name=config.aws.region)
        sm_client = session.client("sagemaker")
        package_arn = register_model_package(
            sm_client=sm_client,
            config=config,
            model_data_url=model_data_url,
            metadata=_package_metadata(config, tarball),
        )

    return tarball, package_arn


def _run_subprocess(command: Iterable[str]) -> None:
    LOGGER.info("Executing command: %s", " ".join(command))
    subprocess.run(list(command), check=True)


def synthesize_stack(config: AppConfig) -> None:
    stack_id, _ = cdk_app.synthesize(config)
    stepfunctions_stack_id = _stepfunctions_stack_id(config)
    LOGGER.info("Synthesized CDK stacks: %s, %s", stack_id, stepfunctions_stack_id)


def deploy_stack(config: AppConfig, *, upload: bool, execute: bool, register: bool = False) -> None:
    tarball, package_arn = _package_artifacts(config, upload=upload, register=register)
    LOGGER.info("Packaged artifacts at %s", tarball)
    if package_arn:
        LOGGER.info("Registered model package %s", package_arn)

    # Update config with model package ARN if registered
    if package_arn:
        config.ml.inference.model_package_arn = package_arn

    # Synthesize CDK stack
    LOGGER.info("Synthesizing CDK stack")
    cdk_app.synthesize(config)
    
    # Policy-as-a-Service validation
    LOGGER.info("Validating deployment against governance policies")
    project_root = Path(__file__).parent.parent
    validator = PolicyValidator(project_root)
    
    try:
        cdk_out_dir = project_root / "cdk.out"
        validation_summary = validator.validate_cdk_templates(cdk_out_dir)
        LOGGER.info("Policy validation passed: %d templates validated", validation_summary["total_templates"])
        
        if validation_summary["total_warnings"] > 0:
            LOGGER.warning("Policy validation found %d warnings", validation_summary["total_warnings"])
            
    except Exception as e:
        LOGGER.error("Policy validation failed: %s", e)
        LOGGER.error("Deployment blocked by governance policies")
        raise

    # Proceed with deployment if policies pass
    if execute:
        _deploy_with_confirmation(config)
    else:
        LOGGER.info("CDK synthesis and policy validation complete. Use --execute to deploy.")


def destroy_stack(config: AppConfig, *, execute: bool) -> str:
    stack_id = _stack_id(config)
    synthesize_stack(config)

    if not execute:
        LOGGER.info("Dry run completed; skipping cdk destroy because execution flag was false")
        return stack_id

    confirm = os.getenv(DESTROY_CONFIRM_ENV)
    if confirm != "I_UNDERSTAND_THE_RISKS":
        msg = (
            "Destroy execution blocked. Set %s=I_UNDERSTAND_THE_RISKS to confirm teardown." % DESTROY_CONFIRM_ENV
        )
        raise RuntimeError(msg)

    cdk_bin = os.getenv(CDK_BIN_ENV, CDK_DEFAULT_BIN)
    command = [cdk_bin, CDK_COMMAND, "destroy", stack_id, "--force"]
    _run_subprocess(command)
    return stack_id


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deployment automation for the Threat Classifier endpoint")
    subparsers = parser.add_subparsers(dest="command", required=True)

    deploy_parser = subparsers.add_parser("deploy", help="Package artifacts and optionally run cdk deploy")
    deploy_parser.add_argument("--env", dest="env", help="Environment name to load")
    deploy_parser.add_argument("--upload", action="store_true", help="Upload model artifact to S3")
    deploy_parser.add_argument(
        "--register",
        action="store_true",
        help="Register the packaged model in the SageMaker Model Package Group",
    )
    deploy_parser.add_argument("--execute", action="store_true", help="Execute npx cdk deploy (requires confirmation env)")

    destroy_parser = subparsers.add_parser("destroy", help="Optional cdk destroy guardrail")
    destroy_parser.add_argument("--env", dest="env", help="Environment name to load")
    destroy_parser.add_argument("--execute", action="store_true", help="Execute npx cdk destroy (requires confirmation env)")

    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    args = parse_args()
    config = load_config(args.env)

    if args.command == "deploy":
        deploy_stack(config, upload=args.upload, execute=args.execute, register=getattr(args, "register", False))
    elif args.command == "destroy":
        destroy_stack(config, execute=args.execute)
    else:  # pragma: no cover
        raise ValueError(f"Unknown command {args.command}")


if __name__ == "__main__":  # pragma: no cover
    main()
