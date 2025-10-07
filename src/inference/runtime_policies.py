"""
Runtime Inference Policy Enforcement Module

Implements real-time policy validation for SageMaker endpoint requests including:
- Payload size limits (≤ 2KB)
- Caller IAM tag validation
- Request rate limiting
- Security and compliance enforcement

This module integrates with the SageMaker inference handler to provide
runtime governance controls that complement our Policy-as-a-Service framework.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set
from datetime import datetime, timedelta
import hashlib
import os

import boto3
from botocore.exceptions import ClientError, BotoCoreError

# Configure logging
logger = logging.getLogger(__name__)


@dataclass
class PolicyViolation:
    """Represents a runtime policy violation."""
    
    policy_name: str
    violation_type: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    severity: str = "ERROR"  # ERROR, WARNING, INFO


@dataclass
class RequestContext:
    """Context information for an inference request."""
    
    request_id: str
    caller_identity: Optional[Dict[str, Any]] = None
    caller_tags: Dict[str, str] = field(default_factory=dict)
    payload_size: int = 0
    endpoint_name: str = ""
    timestamp: datetime = field(default_factory=datetime.utcnow)
    source_ip: Optional[str] = None


class RuntimePolicyEngine:
    """Runtime policy enforcement engine for SageMaker inference requests."""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize the runtime policy engine.
        
        Args:
            config: Policy configuration dictionary
        """
        self.config = config or self._load_default_config()
        self.sts_client = boto3.client('sts')
        self.cloudwatch = boto3.client('cloudwatch')
        
        # Rate limiting state (in-memory for demo, would use Redis/DynamoDB in production)
        self._rate_limit_state: Dict[str, List[float]] = {}
        
        logger.info("RuntimePolicyEngine initialized with config: %s", 
                   {k: v for k, v in self.config.items() if 'secret' not in k.lower()})
    
    def _load_default_config(self) -> Dict[str, Any]:
        """Load default policy configuration."""
        return {
            "max_payload_size_bytes": 2048,  # 2KB limit
            "required_caller_tags": ["Environment", "CostCenter", "Owner"],
            "allowed_environments": ["dev", "staging", "prod"],
            "rate_limit": {
                "requests_per_minute": 100,
                "requests_per_hour": 1000,
                "burst_limit": 10
            },
            "blocked_ips": [],
            "allowed_content_types": ["application/json", "text/plain"],
            "monitoring": {
                "enable_cloudwatch_metrics": True,
                "metric_namespace": "ThreatIntel/RuntimePolicies"
            }
        }
    
    async def validate_request(self, payload: bytes, context: RequestContext) -> List[PolicyViolation]:
        """Validate an inference request against runtime policies.
        
        Args:
            payload: Raw request payload
            context: Request context information
            
        Returns:
            List of policy violations (empty if valid)
        """
        violations = []
        
        try:
            # Update context with payload information
            context.payload_size = len(payload)
            
            # Run all policy validations
            violations.extend(await self._validate_payload_size(payload, context))
            violations.extend(await self._validate_caller_identity(context))
            violations.extend(await self._validate_rate_limits(context))
            violations.extend(await self._validate_content_security(payload, context))
            
            # Log validation results
            if violations:
                logger.warning("Request %s failed validation: %d violations", 
                             context.request_id, len(violations))
                for violation in violations:
                    logger.warning("Violation: %s - %s", violation.policy_name, violation.message)
            else:
                logger.info("Request %s passed all runtime policy validations", context.request_id)
            
            # Send metrics to CloudWatch
            if self.config.get("monitoring", {}).get("enable_cloudwatch_metrics", False):
                await self._send_validation_metrics(violations, context)
            
        except Exception as e:
            logger.error("Error during policy validation for request %s: %s", 
                        context.request_id, str(e))
            violations.append(PolicyViolation(
                policy_name="runtime_validation_error",
                violation_type="SYSTEM_ERROR",
                message=f"Policy validation system error: {str(e)}",
                details={"error_type": type(e).__name__}
            ))
        
        return violations
    
    async def _validate_payload_size(self, payload: bytes, context: RequestContext) -> List[PolicyViolation]:
        """Validate payload size against configured limits."""
        violations = []
        
        max_size = self.config.get("max_payload_size_bytes", 2048)
        payload_size = len(payload)
        
        if payload_size > max_size:
            violations.append(PolicyViolation(
                policy_name="payload_size_limit",
                violation_type="SIZE_EXCEEDED",
                message=f"Payload size {payload_size} bytes exceeds maximum allowed {max_size} bytes",
                details={
                    "payload_size": payload_size,
                    "max_allowed": max_size,
                    "exceeded_by": payload_size - max_size
                }
            ))
        
        # Warning for payloads approaching the limit
        warning_threshold = max_size * 0.8
        if payload_size > warning_threshold and payload_size <= max_size:
            violations.append(PolicyViolation(
                policy_name="payload_size_warning",
                violation_type="SIZE_WARNING",
                message=f"Payload size {payload_size} bytes approaching limit of {max_size} bytes",
                details={
                    "payload_size": payload_size,
                    "warning_threshold": warning_threshold,
                    "max_allowed": max_size
                },
                severity="WARNING"
            ))
        
        return violations
    
    async def _validate_caller_identity(self, context: RequestContext) -> List[PolicyViolation]:
        """Validate caller identity and required IAM tags."""
        violations = []
        
        try:
            # Get caller identity if not already provided
            if not context.caller_identity:
                context.caller_identity = self.sts_client.get_caller_identity()
            
            # Extract ARN and get caller tags
            caller_arn = ""
            if context.caller_identity:
                caller_arn = context.caller_identity.get("Arn", "")
            
            if not caller_arn:
                violations.append(PolicyViolation(
                    policy_name="caller_identity_required",
                    violation_type="MISSING_IDENTITY",
                    message="Unable to determine caller identity",
                    details={"caller_identity": context.caller_identity}
                ))
                return violations
            
            # Get caller tags (in production, this would query the actual resource tags)
            # For demo purposes, we'll simulate based on ARN patterns
            context.caller_tags = self._extract_caller_tags(caller_arn)
            
            # Validate required tags
            required_tags = self.config.get("required_caller_tags", [])
            missing_tags = [tag for tag in required_tags if tag not in context.caller_tags]
            
            if missing_tags:
                violations.append(PolicyViolation(
                    policy_name="required_caller_tags",
                    violation_type="MISSING_TAGS",
                    message=f"Caller missing required tags: {', '.join(missing_tags)}",
                    details={
                        "missing_tags": missing_tags,
                        "required_tags": required_tags,
                        "caller_tags": context.caller_tags,
                        "caller_arn": caller_arn
                    }
                ))
            
            # Validate environment tag value
            environment = context.caller_tags.get("Environment", "")
            allowed_envs = self.config.get("allowed_environments", [])
            
            if environment and environment not in allowed_envs:
                violations.append(PolicyViolation(
                    policy_name="environment_validation",
                    violation_type="INVALID_ENVIRONMENT",
                    message=f"Environment '{environment}' not in allowed list: {allowed_envs}",
                    details={
                        "environment": environment,
                        "allowed_environments": allowed_envs
                    }
                ))
            
        except ClientError as e:
            logger.error("AWS error during caller validation: %s", str(e))
            violations.append(PolicyViolation(
                policy_name="caller_validation_error",
                violation_type="AWS_ERROR",
                message=f"Error validating caller identity: {e.response['Error']['Code']}",
                details={"aws_error": e.response['Error']}
            ))
        
        return violations
    
    def _extract_caller_tags(self, caller_arn: str) -> Dict[str, str]:
        """Extract or simulate caller tags based on ARN.
        
        In production, this would query the actual resource tags.
        For demo, we simulate based on ARN patterns.
        """
        tags = {}
        
        # Simulate tags based on ARN patterns
        if ":role/" in caller_arn:
            if "dev" in caller_arn.lower():
                tags = {
                    "Environment": "dev",
                    "CostCenter": "ML-PLATFORM", 
                    "Owner": "threat-ml-dev"
                }
            elif "staging" in caller_arn.lower():
                tags = {
                    "Environment": "staging",
                    "CostCenter": "ML-PLATFORM",
                    "Owner": "threat-ml-staging"
                }
            elif "prod" in caller_arn.lower():
                tags = {
                    "Environment": "prod",
                    "CostCenter": "SEC-OPS",
                    "Owner": "threat-ml-prod"
                }
        
        return tags
    
    async def _validate_rate_limits(self, context: RequestContext) -> List[PolicyViolation]:
        """Validate request rate limits per caller."""
        violations = []
        
        try:
            caller_key = self._get_caller_key(context)
            current_time = time.time()
            rate_config = self.config.get("rate_limit", {})
            
            # Initialize rate limit state for new callers
            if caller_key not in self._rate_limit_state:
                self._rate_limit_state[caller_key] = []
            
            # Clean old timestamps (older than 1 hour)
            hour_ago = current_time - 3600
            self._rate_limit_state[caller_key] = [
                ts for ts in self._rate_limit_state[caller_key] if ts > hour_ago
            ]
            
            # Add current request
            self._rate_limit_state[caller_key].append(current_time)
            
            # Check rate limits
            requests_in_hour = len(self._rate_limit_state[caller_key])
            requests_in_minute = len([
                ts for ts in self._rate_limit_state[caller_key] 
                if ts > current_time - 60
            ])
            
            # Validate limits
            if requests_in_hour > rate_config.get("requests_per_hour", 1000):
                violations.append(PolicyViolation(
                    policy_name="hourly_rate_limit",
                    violation_type="RATE_LIMIT_EXCEEDED",
                    message=f"Hourly rate limit exceeded: {requests_in_hour} requests",
                    details={
                        "requests_in_hour": requests_in_hour,
                        "limit": rate_config.get("requests_per_hour", 1000),
                        "caller_key": caller_key
                    }
                ))
            
            if requests_in_minute > rate_config.get("requests_per_minute", 100):
                violations.append(PolicyViolation(
                    policy_name="minute_rate_limit", 
                    violation_type="RATE_LIMIT_EXCEEDED",
                    message=f"Per-minute rate limit exceeded: {requests_in_minute} requests",
                    details={
                        "requests_in_minute": requests_in_minute,
                        "limit": rate_config.get("requests_per_minute", 100),
                        "caller_key": caller_key
                    }
                ))
            
        except Exception as e:
            logger.error("Error during rate limit validation: %s", str(e))
            violations.append(PolicyViolation(
                policy_name="rate_limit_validation_error",
                violation_type="SYSTEM_ERROR", 
                message=f"Rate limit validation error: {str(e)}"
            ))
        
        return violations
    
    def _get_caller_key(self, context: RequestContext) -> str:
        """Generate a unique key for rate limiting based on caller identity."""
        if context.caller_identity:
            account_id = context.caller_identity.get("Account", "unknown")
            user_id = context.caller_identity.get("UserId", "unknown")
            return f"{account_id}:{user_id}"
        
        # Fallback to source IP if available
        if context.source_ip:
            return f"ip:{context.source_ip}"
        
        # Last resort - use endpoint name
        return f"endpoint:{context.endpoint_name}"
    
    async def _validate_content_security(self, payload: bytes, context: RequestContext) -> List[PolicyViolation]:
        """Validate payload content for security concerns."""
        violations = []
        
        try:
            # Basic content validation
            if len(payload) == 0:
                violations.append(PolicyViolation(
                    policy_name="empty_payload",
                    violation_type="INVALID_CONTENT",
                    message="Request payload is empty",
                    severity="WARNING"
                ))
                return violations
            
            # Attempt to parse as JSON for structure validation
            try:
                payload_str = payload.decode('utf-8')
                payload_json = json.loads(payload_str)
                
                # Check for suspicious patterns
                if self._contains_suspicious_content(payload_json):
                    violations.append(PolicyViolation(
                        policy_name="suspicious_content",
                        violation_type="SECURITY_RISK",
                        message="Payload contains potentially suspicious content",
                        details={"content_analysis": "blocked_patterns_detected"}
                    ))
                
            except (UnicodeDecodeError, json.JSONDecodeError):
                # Allow non-JSON payloads but log for monitoring
                logger.info("Non-JSON payload received for request %s", context.request_id)
            
            # Check payload hash against known malicious patterns (demo)
            payload_hash = hashlib.sha256(payload).hexdigest()
            if payload_hash in self._get_blocked_payload_hashes():
                violations.append(PolicyViolation(
                    policy_name="blocked_payload_hash",
                    violation_type="SECURITY_BLOCK",
                    message="Payload matches known malicious pattern",
                    details={"payload_hash": payload_hash}
                ))
            
        except Exception as e:
            logger.error("Error during content security validation: %s", str(e))
            violations.append(PolicyViolation(
                policy_name="content_security_error",
                violation_type="SYSTEM_ERROR",
                message=f"Content security validation error: {str(e)}"
            ))
        
        return violations
    
    def _contains_suspicious_content(self, payload_json: Any) -> bool:
        """Check for suspicious patterns in JSON payload."""
        # Convert to string for pattern matching
        payload_str = json.dumps(payload_json).lower()
        
        # Define suspicious patterns
        suspicious_patterns = [
            '<script', 'javascript:', 'eval(', 'exec(',
            'system(', 'shell_exec', 'file_get_contents',
            'union select', 'drop table', 'delete from'
        ]
        
        return any(pattern in payload_str for pattern in suspicious_patterns)
    
    def _get_blocked_payload_hashes(self) -> Set[str]:
        """Get set of blocked payload hashes.
        
        In production, this would be loaded from a threat intelligence database.
        """
        return {
            # Example blocked hashes (demo purposes)
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",  # Empty string
        }
    
    async def _send_validation_metrics(self, violations: List[PolicyViolation], context: RequestContext):
        """Send validation metrics to CloudWatch."""
        try:
            namespace = self.config.get("monitoring", {}).get("metric_namespace", "ThreatIntel/RuntimePolicies")
            
            # Count violations by type
            violation_counts = {}
            for violation in violations:
                violation_counts[violation.violation_type] = violation_counts.get(violation.violation_type, 0) + 1
            
            # Send metrics
            metric_data = [
                {
                    'MetricName': 'TotalViolations',
                    'Value': len(violations),
                    'Unit': 'Count',
                    'Dimensions': [
                        {'Name': 'EndpointName', 'Value': context.endpoint_name},
                        {'Name': 'Environment', 'Value': context.caller_tags.get('Environment', 'unknown')}
                    ]
                }
            ]
            
            # Add metrics for each violation type
            for violation_type, count in violation_counts.items():
                metric_data.append({
                    'MetricName': f'Violations_{violation_type}',
                    'Value': count,
                    'Unit': 'Count',
                    'Dimensions': [
                        {'Name': 'EndpointName', 'Value': context.endpoint_name},
                        {'Name': 'ViolationType', 'Value': violation_type}
                    ]
                })
            
            # Send payload size metric
            metric_data.append({
                'MetricName': 'PayloadSize',
                'Value': context.payload_size,
                'Unit': 'Bytes',
                'Dimensions': [
                    {'Name': 'EndpointName', 'Value': context.endpoint_name}
                ]
            })
            
            self.cloudwatch.put_metric_data(
                Namespace=namespace,
                MetricData=metric_data
            )
            
        except Exception as e:
            logger.error("Error sending CloudWatch metrics: %s", str(e))


class RuntimePolicyEnforcer:
    """High-level runtime policy enforcement coordinator."""
    
    def __init__(self, policy_engine: Optional[RuntimePolicyEngine] = None):
        """Initialize the policy enforcer.
        
        Args:
            policy_engine: Runtime policy engine instance
        """
        self.policy_engine = policy_engine or RuntimePolicyEngine()
        self.enforcement_mode = os.getenv("RUNTIME_POLICY_MODE", "ENFORCE")  # ENFORCE, WARN, MONITOR
        
        logger.info("RuntimePolicyEnforcer initialized in %s mode", self.enforcement_mode)
    
    async def enforce_policies(self, payload: bytes, context: RequestContext) -> tuple[bool, List[PolicyViolation]]:
        """Enforce runtime policies for an inference request.
        
        Args:
            payload: Request payload
            context: Request context
            
        Returns:
            Tuple of (should_allow_request, violations_list)
        """
        violations = await self.policy_engine.validate_request(payload, context)
        
        # Determine if request should be allowed based on enforcement mode
        should_allow = self._should_allow_request(violations)
        
        # Log enforcement decision
        if not should_allow:
            logger.warning("Request %s BLOCKED by runtime policies: %d violations",
                          context.request_id, len(violations))
        elif violations:
            logger.info("Request %s ALLOWED with %d violations in %s mode",
                       context.request_id, len(violations), self.enforcement_mode)
        
        return should_allow, violations
    
    def _should_allow_request(self, violations: List[PolicyViolation]) -> bool:
        """Determine if request should be allowed based on violations and enforcement mode."""
        if not violations:
            return True
        
        if self.enforcement_mode == "MONITOR":
            # Monitor mode: always allow, just log
            return True
        
        # Check for blocking violations
        blocking_violations = [
            v for v in violations 
            if v.severity == "ERROR" and v.violation_type in {
                "SIZE_EXCEEDED", "RATE_LIMIT_EXCEEDED", "SECURITY_BLOCK", "MISSING_IDENTITY"
            }
        ]
        
        if self.enforcement_mode == "WARN":
            # Warn mode: block only security violations
            return not any(v.violation_type == "SECURITY_BLOCK" for v in blocking_violations)
        
        # Enforce mode: block any error-level violations
        return len(blocking_violations) == 0