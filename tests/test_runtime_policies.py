"""
Comprehensive tests for runtime inference policy enforcement.

Tests cover all aspects of the runtime policy validation including:
- Payload size validation
- Caller IAM tag validation  
- Rate limiting
- Content security validation
- Policy enforcement modes
- Integration with inference handler
"""

import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.inference.runtime_policies import (
    RuntimePolicyEngine,
    RuntimePolicyEnforcer, 
    RequestContext,
    PolicyViolation
)


class TestPolicyViolation:
    """Test PolicyViolation data class."""
    
    def test_policy_violation_creation(self):
        """Test creating a policy violation."""
        violation = PolicyViolation(
            policy_name="test_policy",
            violation_type="TEST_VIOLATION",
            message="Test violation message",
            details={"key": "value"},
            severity="ERROR"
        )
        
        assert violation.policy_name == "test_policy"
        assert violation.violation_type == "TEST_VIOLATION"
        assert violation.message == "Test violation message"
        assert violation.details == {"key": "value"}
        assert violation.severity == "ERROR"
        assert isinstance(violation.timestamp, datetime)
    
    def test_policy_violation_defaults(self):
        """Test default values for policy violation."""
        violation = PolicyViolation(
            policy_name="test",
            violation_type="TEST",
            message="test message"
        )
        
        assert violation.details == {}
        assert violation.severity == "ERROR"
        assert isinstance(violation.timestamp, datetime)


class TestRequestContext:
    """Test RequestContext data class."""
    
    def test_request_context_creation(self):
        """Test creating a request context."""
        context = RequestContext(
            request_id="test-123",
            payload_size=1024,
            endpoint_name="test-endpoint"
        )
        
        assert context.request_id == "test-123"
        assert context.payload_size == 1024
        assert context.endpoint_name == "test-endpoint"
        assert context.caller_identity is None
        assert context.caller_tags == {}
        assert isinstance(context.timestamp, datetime)


class TestRuntimePolicyEngine:
    """Test RuntimePolicyEngine functionality."""
    
    @pytest.fixture
    def policy_engine(self):
        """Create a policy engine for testing."""
        config = {
            "max_payload_size_bytes": 2048,
            "required_caller_tags": ["Environment", "CostCenter", "Owner"],
            "allowed_environments": ["dev", "staging", "prod"],
            "rate_limit": {
                "requests_per_minute": 10,
                "requests_per_hour": 100,
                "burst_limit": 5
            },
            "monitoring": {"enable_cloudwatch_metrics": False}
        }
        return RuntimePolicyEngine(config)
    
    @pytest.fixture
    def sample_context(self):
        """Create a sample request context."""
        return RequestContext(
            request_id="test-request-123",
            payload_size=1024,
            endpoint_name="threat-classifier-dev",
            caller_tags={
                "Environment": "dev",
                "CostCenter": "ML-PLATFORM", 
                "Owner": "threat-ml-dev"
            }
        )
    
    @pytest.mark.asyncio
    async def test_validate_payload_size_within_limit(self, policy_engine, sample_context):
        """Test payload size validation within limits."""
        payload = b'{"text": "test input"}'
        violations = await policy_engine._validate_payload_size(payload, sample_context)
        
        assert len(violations) == 0
    
    @pytest.mark.asyncio
    async def test_validate_payload_size_exceeds_limit(self, policy_engine, sample_context):
        """Test payload size validation when exceeding limits."""
        # Create payload larger than 2KB limit
        large_payload = b'x' * 3000
        violations = await policy_engine._validate_payload_size(large_payload, sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "payload_size_limit"
        assert violation.violation_type == "SIZE_EXCEEDED"
        assert "3000 bytes exceeds maximum allowed 2048 bytes" in violation.message
        assert violation.severity == "ERROR"
    
    @pytest.mark.asyncio
    async def test_validate_payload_size_warning_threshold(self, policy_engine, sample_context):
        """Test payload size warning when approaching limit."""
        # Create payload approaching limit (80% of 2048 = 1638+)
        warning_payload = b'x' * 1700
        violations = await policy_engine._validate_payload_size(warning_payload, sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "payload_size_warning"
        assert violation.violation_type == "SIZE_WARNING"
        assert violation.severity == "WARNING"
    
    @pytest.mark.asyncio
    async def test_validate_caller_identity_valid_tags(self, policy_engine, sample_context):
        """Test caller identity validation with valid tags."""
        sample_context.caller_identity = {
            "Account": "123456789012",
            "Arn": "arn:aws:iam::123456789012:role/ThreatML-Dev-Role",
            "UserId": "AROABC123DEFGHIJKLMN:user"
        }
        
        violations = await policy_engine._validate_caller_identity(sample_context)
        
        assert len(violations) == 0
    
    @pytest.mark.asyncio
    async def test_validate_caller_identity_missing_tags(self, policy_engine, sample_context):
        """Test caller identity validation with missing required tags."""
        sample_context.caller_identity = {
            "Account": "123456789012",
            "Arn": "arn:aws:iam::123456789012:role/UntaggedRole",
            "UserId": "AROABC123DEFGHIJKLMN:user"
        }
        sample_context.caller_tags = {"Environment": "dev"}  # Missing CostCenter and Owner
        
        violations = await policy_engine._validate_caller_identity(sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "required_caller_tags"
        assert violation.violation_type == "MISSING_TAGS"
        assert "CostCenter" in violation.message
        assert "Owner" in violation.message
    
    @pytest.mark.asyncio
    async def test_validate_caller_identity_invalid_environment(self, policy_engine, sample_context):
        """Test caller identity validation with invalid environment."""
        sample_context.caller_identity = {
            "Account": "123456789012",
            "Arn": "arn:aws:iam::123456789012:role/TestRole",
            "UserId": "AROABC123DEFGHIJKLMN:user"
        }
        sample_context.caller_tags = {
            "Environment": "unauthorized",
            "CostCenter": "ML-PLATFORM",
            "Owner": "threat-ml-dev"
        }
        
        violations = await policy_engine._validate_caller_identity(sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "environment_validation"
        assert violation.violation_type == "INVALID_ENVIRONMENT"
        assert "unauthorized" in violation.message
    
    @pytest.mark.asyncio
    async def test_validate_rate_limits_within_bounds(self, policy_engine, sample_context):
        """Test rate limiting within allowed bounds."""
        violations = await policy_engine._validate_rate_limits(sample_context)
        assert len(violations) == 0
    
    @pytest.mark.asyncio
    async def test_validate_rate_limits_minute_exceeded(self, policy_engine, sample_context):
        """Test rate limiting when per-minute limit is exceeded."""
        caller_key = policy_engine._get_caller_key(sample_context)
        current_time = time.time()
        
        # Simulate 11 requests in the last minute (limit is 10)
        policy_engine._rate_limit_state[caller_key] = [
            current_time - i for i in range(11)
        ]
        
        violations = await policy_engine._validate_rate_limits(sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "minute_rate_limit"
        assert violation.violation_type == "RATE_LIMIT_EXCEEDED"
    
    @pytest.mark.asyncio
    async def test_validate_rate_limits_hour_exceeded(self, policy_engine, sample_context):
        """Test rate limiting when hourly limit is exceeded."""
        caller_key = policy_engine._get_caller_key(sample_context)
        current_time = time.time()
        
        # Simulate 101 requests in the last hour (limit is 100)
        policy_engine._rate_limit_state[caller_key] = [
            current_time - (i * 30) for i in range(101)  # Spread over hour
        ]
        
        violations = await policy_engine._validate_rate_limits(sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "hourly_rate_limit"
        assert violation.violation_type == "RATE_LIMIT_EXCEEDED"
    
    @pytest.mark.asyncio
    async def test_validate_content_security_clean_content(self, policy_engine, sample_context):
        """Test content security validation with clean content."""
        clean_payload = b'{"text": "This is a normal threat intelligence report"}'
        violations = await policy_engine._validate_content_security(clean_payload, sample_context)
        
        assert len(violations) == 0
    
    @pytest.mark.asyncio
    async def test_validate_content_security_suspicious_content(self, policy_engine, sample_context):
        """Test content security validation with suspicious content."""
        suspicious_payload = b'{"text": "SELECT * FROM users WHERE 1=1; DROP TABLE users"}'
        violations = await policy_engine._validate_content_security(suspicious_payload, sample_context)
        
        # Should detect SQL injection pattern
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "suspicious_content"
        assert violation.violation_type == "SECURITY_RISK"
    
    @pytest.mark.asyncio
    async def test_validate_content_security_empty_payload(self, policy_engine, sample_context):
        """Test content security validation with empty payload."""
        empty_payload = b''
        violations = await policy_engine._validate_content_security(empty_payload, sample_context)
        
        assert len(violations) == 1
        violation = violations[0]
        assert violation.policy_name == "empty_payload"
        assert violation.violation_type == "INVALID_CONTENT"
        assert violation.severity == "WARNING"
    
    @pytest.mark.asyncio
    async def test_validate_request_integration(self, policy_engine, sample_context):
        """Test complete request validation integration."""
        valid_payload = b'{"text": "Normal threat intelligence data"}'
        sample_context.payload_size = len(valid_payload)
        sample_context.caller_identity = {
            "Account": "123456789012",
            "Arn": "arn:aws:iam::123456789012:role/ThreatML-Dev-Role",
            "UserId": "AROABC123DEFGHIJKLMN:user"
        }
        
        violations = await policy_engine.validate_request(valid_payload, sample_context)
        
        assert len(violations) == 0
    
    @pytest.mark.asyncio 
    async def test_validate_request_multiple_violations(self, policy_engine, sample_context):
        """Test request validation with multiple policy violations."""
        # Large payload with suspicious content
        large_suspicious_payload = b'x' * 3000 + b'<script>alert("xss")</script>'
        sample_context.payload_size = len(large_suspicious_payload)
        sample_context.caller_tags = {}  # Missing required tags
        
        violations = await policy_engine.validate_request(large_suspicious_payload, sample_context)
        
        # Should have multiple violations
        assert len(violations) >= 2
        violation_types = {v.violation_type for v in violations}
        assert "SIZE_EXCEEDED" in violation_types
        assert "MISSING_TAGS" in violation_types


class TestRuntimePolicyEnforcer:
    """Test RuntimePolicyEnforcer functionality."""
    
    @pytest.fixture
    def policy_enforcer(self):
        """Create a policy enforcer for testing."""
        mock_engine = MagicMock(spec=RuntimePolicyEngine)
        return RuntimePolicyEnforcer(mock_engine)
    
    @pytest.fixture
    def sample_context(self):
        """Create a sample request context."""
        return RequestContext(
            request_id="test-request-456",
            payload_size=512,
            endpoint_name="threat-classifier"
        )
    
    @pytest.mark.asyncio
    async def test_enforce_policies_no_violations(self, policy_enforcer, sample_context):
        """Test policy enforcement with no violations."""
        policy_enforcer.policy_engine.validate_request = AsyncMock(return_value=[])
        
        payload = b'{"text": "test"}'
        should_allow, violations = await policy_enforcer.enforce_policies(payload, sample_context)
        
        assert should_allow is True
        assert len(violations) == 0
    
    @pytest.mark.asyncio
    async def test_enforce_policies_blocking_violations_enforce_mode(self, policy_enforcer, sample_context):
        """Test policy enforcement with blocking violations in ENFORCE mode."""
        policy_enforcer.enforcement_mode = "ENFORCE"
        
        blocking_violation = PolicyViolation(
            policy_name="size_limit",
            violation_type="SIZE_EXCEEDED",
            message="Payload too large",
            severity="ERROR"
        )
        policy_enforcer.policy_engine.validate_request = AsyncMock(return_value=[blocking_violation])
        
        payload = b'{"text": "test"}'
        should_allow, violations = await policy_enforcer.enforce_policies(payload, sample_context)
        
        assert should_allow is False
        assert len(violations) == 1
    
    @pytest.mark.asyncio
    async def test_enforce_policies_warning_violations_warn_mode(self, policy_enforcer, sample_context):
        """Test policy enforcement with warning violations in WARN mode."""
        policy_enforcer.enforcement_mode = "WARN"
        
        warning_violation = PolicyViolation(
            policy_name="rate_limit",
            violation_type="RATE_LIMIT_EXCEEDED",
            message="Rate limit exceeded",
            severity="ERROR"
        )
        policy_enforcer.policy_engine.validate_request = AsyncMock(return_value=[warning_violation])
        
        payload = b'{"text": "test"}'
        should_allow, violations = await policy_enforcer.enforce_policies(payload, sample_context)
        
        assert should_allow is True  # WARN mode allows non-security violations
        assert len(violations) == 1
    
    @pytest.mark.asyncio
    async def test_enforce_policies_monitor_mode(self, policy_enforcer, sample_context):
        """Test policy enforcement in MONITOR mode."""
        policy_enforcer.enforcement_mode = "MONITOR"
        
        blocking_violation = PolicyViolation(
            policy_name="security",
            violation_type="SECURITY_BLOCK", 
            message="Security violation",
            severity="ERROR"
        )
        policy_enforcer.policy_engine.validate_request = AsyncMock(return_value=[blocking_violation])
        
        payload = b'{"text": "test"}'
        should_allow, violations = await policy_enforcer.enforce_policies(payload, sample_context)
        
        assert should_allow is True  # MONITOR mode always allows
        assert len(violations) == 1


class TestRuntimePolicyIntegration:
    """Test integration with inference handler."""
    
    @pytest.mark.asyncio
    async def test_handler_integration_valid_request(self):
        """Test handler integration with valid request."""
        from src.inference.handler_with_policies import ThreatClassificationHandler
        
        handler = ThreatClassificationHandler()
        
        # Mock the model loading and prediction
        handler.loaded = True
        handler.label_encoder = MagicMock()
        handler.label_encoder.inverse_transform.return_value = ["benign"]
        handler.model = MagicMock()
        handler.tokenizer = None  # Use sklearn path
        handler._predict_with_sklearn = MagicMock(return_value=("benign", 0.95))
        
        # Mock policy enforcer to allow request
        handler.policy_enforcer.enforce_policies = AsyncMock(return_value=(True, []))
        
        # Valid small payload
        payload = '{"text": "Normal log entry"}'
        
        result = handler.predict(payload)
        response_data = json.loads(result)
        
        assert response_data["predicted_class"] == "benign"
        assert response_data["confidence"] == 0.95
        assert "request_id" in response_data
    
    @pytest.mark.asyncio
    async def test_handler_integration_blocked_request(self):
        """Test handler integration with blocked request."""
        from src.inference.handler_with_policies import ThreatClassificationHandler
        
        handler = ThreatClassificationHandler()
        
        # Mock policy enforcer to block request
        blocking_violation = PolicyViolation(
            policy_name="size_limit",
            violation_type="SIZE_EXCEEDED",
            message="Payload too large",
            severity="ERROR"
        )
        handler.policy_enforcer.enforce_policies = AsyncMock(
            return_value=(False, [blocking_violation])
        )
        
        # Large payload that should be blocked
        payload = '{"text": "' + 'x' * 3000 + '"}'
        
        with pytest.raises(RuntimeError) as exc_info:
            handler.predict(payload)
        
        assert "Request blocked by runtime policies" in str(exc_info.value)
    
    def test_handler_health_status(self):
        """Test handler health status reporting."""
        from src.inference.handler_with_policies import ThreatClassificationHandler
        
        handler = ThreatClassificationHandler()
        handler.loaded = True
        handler.request_count = 5
        handler.total_inference_time = 0.5
        
        health = handler.get_health_status()
        
        assert health["status"] == "healthy"
        assert health["model_loaded"] is True
        assert health["total_requests"] == 5
        assert health["average_inference_time_ms"] == 100.0  # 0.5s / 5 * 1000
        assert health["policy_enforcement_enabled"] is True


class TestPolicyConfiguration:
    """Test policy configuration and customization."""
    
    def test_default_configuration_loading(self):
        """Test loading default policy configuration."""
        engine = RuntimePolicyEngine()
        
        config = engine.config
        assert config["max_payload_size_bytes"] == 2048
        assert "Environment" in config["required_caller_tags"]
        assert "dev" in config["allowed_environments"]
        assert config["rate_limit"]["requests_per_minute"] == 100
    
    def test_custom_configuration(self):
        """Test custom policy configuration."""
        custom_config = {
            "max_payload_size_bytes": 1024,
            "required_caller_tags": ["CustomTag"],
            "allowed_environments": ["custom"],
            "rate_limit": {"requests_per_minute": 50}
        }
        
        engine = RuntimePolicyEngine(custom_config)
        
        assert engine.config["max_payload_size_bytes"] == 1024
        assert engine.config["required_caller_tags"] == ["CustomTag"]
        assert engine.config["allowed_environments"] == ["custom"]
        assert engine.config["rate_limit"]["requests_per_minute"] == 50


class TestPerformanceAndScaling:
    """Test performance characteristics and scaling behavior."""
    
    @pytest.mark.asyncio
    async def test_rate_limiting_cleanup(self):
        """Test that old rate limiting state is cleaned up."""
        engine = RuntimePolicyEngine()
        context = RequestContext(
            request_id="perf-test",
            caller_identity={
                "Account": "123456789012",
                "UserId": "test-user"
            }
        )
        
        caller_key = engine._get_caller_key(context)
        current_time = time.time()
        
        # Add old timestamps (>1 hour ago)
        old_timestamps = [current_time - 7200 - i for i in range(10)]
        recent_timestamps = [current_time - i for i in range(5)]
        
        engine._rate_limit_state[caller_key] = old_timestamps + recent_timestamps
        
        # Run validation which should clean up old timestamps
        await engine._validate_rate_limits(context)
        
        # Should only have recent timestamps + 1 new one
        assert len(engine._rate_limit_state[caller_key]) == 6
    
    @pytest.mark.asyncio
    async def test_concurrent_validation(self):
        """Test concurrent policy validation."""
        engine = RuntimePolicyEngine()
        
        contexts = [
            RequestContext(
                request_id=f"concurrent-{i}",
                payload_size=100 + i,
                endpoint_name="test"
            ) for i in range(10)
        ]
        
        payloads = [b'{"text": "test"}' for _ in range(10)]
        
        # Run validations concurrently
        tasks = [
            engine.validate_request(payload, context)
            for payload, context in zip(payloads, contexts)
        ]
        
        results = await asyncio.gather(*tasks)
        
        # All should succeed (no violations for small valid payloads)
        assert all(len(violations) == 0 for violations in results)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])