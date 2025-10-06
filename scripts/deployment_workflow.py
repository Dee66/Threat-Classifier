"""Automation helpers for packaging and (optionally) deploying the endpoint.

The script keeps infrastructure actions guarded so we never incur cost by
mistake. By default it packages artifacts and synthesizes the CDK stack. Actual
`cdk deploy` and `cdk destroy` executions require explicit environment
acknowledgements.
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
from pathlib import Path
from typing import Iterable

from alert_triage_classifier.config import AppConfig, load_config
from alert_triage_classifier.packaging import (
    build_model_tarball,
    default_output_path,
    resolve_source_dir,
    upload_to_s3,
)
from infra import cdk_app

LOGGER = logging.getLogger("deployment_workflow")
DEPLOY_CONFIRM_ENV = "THREAT_DEPLOY_CONFIRM"
DESTROY_CONFIRM_ENV = "THREAT_DESTROY_CONFIRM"
CDK_BIN_ENV = "THREAT_CDK_BIN"
CDK_DEFAULT_BIN = "npx"
CDK_COMMAND = "cdk"


def _stack_id(config: AppConfig) -> str:
    return f"ThreatClassifierStack-{config.environment}"


def _package_artifacts(config: AppConfig, *, upload: bool) -> Path:
    source_dir = resolve_source_dir(config, None)
    output_path = default_output_path(config)
    tarball = build_model_tarball(source_dir, output_path)
    if upload:
        upload_to_s3(tarball, config=config, s3_key=config.ml.inference.model_artifact_key)
    return tarball


def _run_subprocess(command: Iterable[str]) -> None:
    LOGGER.info("Executing command: %s", " ".join(command))
    subprocess.run(list(command), check=True)


def synthesize_stack(config: AppConfig) -> None:
    stack_id, _ = cdk_app.synthesize(config)
    LOGGER.info("Synthesized CDK stack %s", stack_id)


def deploy_stack(config: AppConfig, *, upload: bool, execute: bool) -> str:
    tarball = _package_artifacts(config, upload=upload)
    LOGGER.info("Packaged artifacts at %s", tarball)

    stack_id = _stack_id(config)
    synthesize_stack(config)

    if not execute:
        LOGGER.info("Dry run complete; skipping cdk deploy because execution flag was false")
        return stack_id

    confirm = os.getenv(DEPLOY_CONFIRM_ENV)
    if confirm != "I_UNDERSTAND_THE_COST":
        msg = (
            "Deployment execution blocked. Set %s=I_UNDERSTAND_THE_COST to acknowledge SageMaker charges."
            % DEPLOY_CONFIRM_ENV
        )
        raise RuntimeError(msg)

    cdk_bin = os.getenv(CDK_BIN_ENV, CDK_DEFAULT_BIN)
    command = [cdk_bin, CDK_COMMAND, "deploy", stack_id, "--require-approval", "never"]
    _run_subprocess(command)
    return stack_id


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
        deploy_stack(config, upload=args.upload, execute=args.execute)
    elif args.command == "destroy":
        destroy_stack(config, execute=args.execute)
    else:  # pragma: no cover
        raise ValueError(f"Unknown command {args.command}")


if __name__ == "__main__":  # pragma: no cover
    main()
