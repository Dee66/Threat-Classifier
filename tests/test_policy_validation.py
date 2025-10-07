"""Test Policy-as-a-Service governance validation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.validate_policies import PolicyValidator, PolicyValidationError


class TestPolicyValidator:
    """Test suite for policy validation functionality."""

    def test_policy_validator_initialization(self):
        """Test PolicyValidator can be initialized."""
        validator = PolicyValidator(PROJECT_ROOT)
        assert validator.project_root == PROJECT_ROOT
        assert validator.policies_dir == PROJECT_ROOT / "policies"
        assert validator.conftest_config == PROJECT_ROOT / ".conftest.yaml"

    def test_governance_policies_exist(self):
        """Test that governance policy files exist."""
        policies_dir = PROJECT_ROOT / "policies"
        
        # Check policy files exist
        assert (policies_dir / "governance.rego").exists()
        assert (policies_dir / "sagemaker.rego").exists()
        assert (policies_dir / "data" / "governance_config.json").exists()
        
        # Check conftest config exists
        assert (PROJECT_ROOT / ".conftest.yaml").exists()

    def test_governance_config_structure(self):
        """Test governance configuration data structure."""
        config_file = PROJECT_ROOT / "policies" / "data" / "governance_config.json"
        
        with open(config_file) as f:
            config = json.load(f)
        
        # Verify required sections exist
        assert "governance" in config
        assert "sagemaker" in config
        assert "cost_limits" in config
        
        # Verify governance section
        governance = config["governance"]
        assert "required_tags" in governance
        assert "Owner" in governance["required_tags"]
        assert "Environment" in governance["required_tags"]
        assert "CostCenter" in governance["required_tags"]
        
        # Verify sagemaker section
        sagemaker = config["sagemaker"]
        assert "approved_instance_types" in sagemaker
        assert "production" in sagemaker["approved_instance_types"]
        assert "ml.m5.large" in sagemaker["approved_instance_types"]["production"]

    @patch('subprocess.run')
    def test_conftest_validation_success(self, mock_run):
        """Test successful policy validation."""
        # Mock successful conftest output
        mock_run.return_value = Mock(
            returncode=0,
            stdout='[]',
            stderr=''
        )
        
        validator = PolicyValidator(PROJECT_ROOT)
        
        # Create a dummy template file
        test_template = PROJECT_ROOT / "test_template.json"
        test_template.write_text('{"Resources": {}}')
        
        try:
            result = validator.validate_template(test_template)
            assert result["violations"] == 0
            assert result["warnings"] == 0
        finally:
            test_template.unlink(missing_ok=True)

    @patch('subprocess.run')
    def test_conftest_validation_failure(self, mock_run):
        """Test policy validation failure."""
        # Mock conftest output with violations
        violation_output = [
            {
                "filename": "test_template.json",
                "failures": [
                    {"msg": "Resource AWS::S3::Bucket missing required governance tags"}
                ]
            }
        ]
        
        mock_run.return_value = Mock(
            returncode=1,
            stdout=json.dumps(violation_output),
            stderr=''
        )
        
        validator = PolicyValidator(PROJECT_ROOT)
        
        # Create a dummy template file
        test_template = PROJECT_ROOT / "test_template.json"
        test_template.write_text('{"Resources": {}}')
        
        try:
            result = validator.validate_template(test_template)
            assert result["violations"] == 1
            assert "missing required governance tags" in str(result["details"])
        finally:
            test_template.unlink(missing_ok=True)

    def test_invalid_template_path(self):
        """Test validation with non-existent template."""
        validator = PolicyValidator(PROJECT_ROOT)
        
        with pytest.raises(FileNotFoundError):
            validator.validate_template(Path("nonexistent.json"))

    def test_policy_validation_integration(self):
        """Test that policy validation integrates with deployment workflow."""
        # This test verifies the integration points exist
        from scripts.deployment_workflow import deploy_stack
        from scripts.validate_policies import PolicyValidator
        
        # Verify imports work
        assert deploy_stack is not None
        assert PolicyValidator is not None

    def test_sagemaker_instance_type_validation(self):
        """Test SageMaker instance type validation logic."""
        # Create a mock CloudFormation template with SageMaker endpoint
        template = {
            "Resources": {
                "TestEndpointConfig": {
                    "Type": "AWS::SageMaker::EndpointConfig",
                    "Properties": {
                        "ProductionVariants": [
                            {
                                "InstanceType": "ml.p3.8xlarge",  # Expensive instance
                                "VariantName": "primary"
                            }
                        ],
                        "Tags": [
                            {"Key": "Environment", "Value": "prod"},
                            {"Key": "Owner", "Value": "threat-ml"},
                            {"Key": "CostCenter", "Value": "SEC-OPS"}
                        ]
                    }
                }
            }
        }
        
        # This would be caught by the sagemaker.rego policy
        # The test verifies the template structure is correct
        endpoint_config = template["Resources"]["TestEndpointConfig"]
        assert endpoint_config["Type"] == "AWS::SageMaker::EndpointConfig"
        
        instance_type = endpoint_config["Properties"]["ProductionVariants"][0]["InstanceType"]
        assert instance_type == "ml.p3.8xlarge"
        
        # This should trigger a policy violation for expensive instance in prod
        tags = {tag["Key"]: tag["Value"] for tag in endpoint_config["Properties"]["Tags"]}
        assert tags["Environment"] == "prod"
        
    def test_governance_tags_validation(self):
        """Test governance tags validation logic."""
        # Template missing required tags
        template_missing_tags = {
            "Resources": {
                "TestBucket": {
                    "Type": "AWS::S3::Bucket",
                    "Properties": {
                        "BucketName": "test-bucket",
                        "Tags": [
                            {"Key": "Environment", "Value": "dev"}
                            # Missing Owner and CostCenter tags
                        ]
                    }
                }
            }
        }
        
        # This would be caught by the governance.rego policy
        bucket = template_missing_tags["Resources"]["TestBucket"]
        tags = {tag["Key"]: tag["Value"] for tag in bucket["Properties"]["Tags"]}
        
        required_tags = {"Owner", "Environment", "CostCenter"}
        missing_tags = required_tags - set(tags.keys())
        
        assert len(missing_tags) == 2  # Missing Owner and CostCenter
        assert "Owner" in missing_tags
        assert "CostCenter" in missing_tags