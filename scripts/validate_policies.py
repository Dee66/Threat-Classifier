#!/usr/bin/env python3
"""Policy-as-a-Service validation script for CDK deployments.

Validates CloudFormation templates against OPA policies using Conftest
before allowing deployment to proceed.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List


class PolicyValidationError(Exception):
    """Raised when policy validation fails."""
    pass


class PolicyValidator:
    """Validates CloudFormation templates against governance policies."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.policies_dir = project_root / "policies"
        self.conftest_config = project_root / ".conftest.yaml"
        self.logger = logging.getLogger(__name__)

    def validate_template(self, template_path: Path) -> Dict[str, Any]:
        """Validate a CloudFormation template against OPA policies."""
        if not template_path.exists():
            raise FileNotFoundError(f"Template not found: {template_path}")

        if not self._check_conftest_available():
            raise PolicyValidationError("Conftest not available. Install with: brew install conftest")

        self.logger.info(f"Validating template: {template_path}")
        
        try:
            result = subprocess.run(
                [
                    "conftest",
                    "verify",
                    "--config", str(self.conftest_config),
                    "--policy", str(self.policies_dir),
                    str(template_path),
                    "--output", "json"
                ],
                capture_output=True,
                text=True,
                check=False,  # Don't raise on non-zero exit
                cwd=self.project_root
            )
            
            return self._parse_conftest_output(result)
            
        except subprocess.SubprocessError as e:
            raise PolicyValidationError(f"Policy validation failed: {e}")

    def validate_cdk_templates(self, cdk_out_dir: Path) -> Dict[str, Any]:
        """Validate all CloudFormation templates in CDK output directory."""
        if not cdk_out_dir.exists():
            raise FileNotFoundError(f"CDK output directory not found: {cdk_out_dir}")

        template_files = list(cdk_out_dir.glob("*.template.json"))
        if not template_files:
            raise FileNotFoundError(f"No CloudFormation templates found in: {cdk_out_dir}")

        results = {}
        total_violations = 0
        total_warnings = 0

        for template_file in template_files:
            self.logger.info(f"Validating CDK template: {template_file.name}")
            result = self.validate_template(template_file)
            results[template_file.name] = result
            
            total_violations += result.get("violations", 0)
            total_warnings += result.get("warnings", 0)

        summary = {
            "total_templates": len(template_files),
            "total_violations": total_violations,
            "total_warnings": total_warnings,
            "results": results
        }

        if total_violations > 0:
            self._log_violations(results)
            raise PolicyValidationError(f"Policy validation failed with {total_violations} violations")

        if total_warnings > 0:
            self._log_warnings(results)

        return summary

    def _check_conftest_available(self) -> bool:
        """Check if conftest CLI is available."""
        try:
            subprocess.run(["conftest", "--version"], capture_output=True, check=True)
            return True
        except (subprocess.SubprocessError, FileNotFoundError):
            return False

    def _parse_conftest_output(self, result: subprocess.CompletedProcess) -> Dict[str, Any]:
        """Parse conftest JSON output."""
        try:
            if result.stdout:
                output = json.loads(result.stdout)
            else:
                output = {}
                
            violations = 0
            warnings = 0
            details = []
            
            if isinstance(output, list):
                for item in output:
                    if "failures" in item:
                        violations += len(item["failures"])
                        details.extend(item["failures"])
                    if "warnings" in item:
                        warnings += len(item["warnings"])
                        details.extend(item["warnings"])
            
            return {
                "violations": violations,
                "warnings": warnings,
                "details": details,
                "raw_output": output,
                "stderr": result.stderr
            }
            
        except json.JSONDecodeError as e:
            self.logger.error(f"Failed to parse conftest output: {e}")
            return {
                "violations": 1 if result.returncode != 0 else 0,
                "warnings": 0,
                "details": [f"Failed to parse policy output: {result.stderr}"],
                "raw_output": result.stdout,
                "stderr": result.stderr
            }

    def _log_violations(self, results: Dict[str, Any]) -> None:
        """Log policy violations."""
        self.logger.error("=== POLICY VIOLATIONS DETECTED ===")
        for template_name, result in results.items():
            if result.get("violations", 0) > 0:
                self.logger.error(f"\nTemplate: {template_name}")
                for detail in result.get("details", []):
                    if isinstance(detail, dict) and "msg" in detail:
                        self.logger.error(f"  - {detail['msg']}")
                    else:
                        self.logger.error(f"  - {detail}")

    def _log_warnings(self, results: Dict[str, Any]) -> None:
        """Log policy warnings."""
        self.logger.warning("=== POLICY WARNINGS ===")
        for template_name, result in results.items():
            if result.get("warnings", 0) > 0:
                self.logger.warning(f"\nTemplate: {template_name}")
                for detail in result.get("details", []):
                    if isinstance(detail, dict) and "msg" in detail:
                        self.logger.warning(f"  - {detail['msg']}")
                    else:
                        self.logger.warning(f"  - {detail}")


def main() -> None:
    """Main entry point for policy validation."""
    parser = argparse.ArgumentParser(description="Validate CloudFormation templates against governance policies")
    parser.add_argument(
        "--template",
        type=Path,
        help="Path to CloudFormation template file"
    )
    parser.add_argument(
        "--cdk-out",
        type=Path,
        default=Path("cdk.out"),
        help="Path to CDK output directory (default: cdk.out)"
    )
    parser.add_argument(
        "--fail-on-warnings",
        action="store_true",
        help="Fail validation if warnings are found"
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging"
    )
    
    args = parser.parse_args()
    
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    
    logger = logging.getLogger(__name__)
    project_root = Path(__file__).parent.parent
    
    try:
        validator = PolicyValidator(project_root)
        
        if args.template:
            # Validate single template
            result = validator.validate_template(args.template)
            if result["violations"] > 0:
                logger.error(f"Policy validation failed with {result['violations']} violations")
                sys.exit(1)
            elif result["warnings"] > 0 and args.fail_on_warnings:
                logger.error(f"Policy validation failed with {result['warnings']} warnings")
                sys.exit(1)
            else:
                logger.info("Policy validation passed")
        else:
            # Validate all CDK templates
            summary = validator.validate_cdk_templates(args.cdk_out)
            logger.info(f"Validated {summary['total_templates']} templates")
            
            if summary["total_warnings"] > 0 and args.fail_on_warnings:
                logger.error(f"Policy validation failed with {summary['total_warnings']} warnings")
                sys.exit(1)
            else:
                logger.info("All policy validations passed")
                
    except (PolicyValidationError, FileNotFoundError) as e:
        logger.error(f"Policy validation error: {e}")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()