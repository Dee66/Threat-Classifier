# Policy-as-a-Service (PaS) Implementation

## Overview
This Policy-as-a-Service implementation uses **Open Policy Agent (OPA)** and **Conftest** to enforce governance controls on AWS CDK deployments. It automatically validates CloudFormation templates against organizational policies before deployment, blocking non-compliant infrastructure changes.

## Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   CDK Synth     │────│ Template Files  │────│  Policy Engine  │
│                 │    │   (cdk.out/)    │    │   (OPA/Rego)    │
└─────────────────┘    └─────────────────┘    └─────────────────┘
                                                        │
                                                        ▼
                              ┌─────────────────┐    ┌─────────────────┐
                              │  Conftest CLI   │────│ Validation      │
                              │                 │    │ Results         │
                              └─────────────────┘    └─────────────────┘
                                        │                     │
                                        ▼                     ▼
                              ┌─────────────────┐    ┌─────────────────┐
                              │ Deploy/Block    │    │ Compliance      │
                              │ Decision        │    │ Report          │
                              └─────────────────┘    └─────────────────┘
```

## Policy Framework

### 1. Governance Policies (`policies/governance.rego`)
- **Required Tagging**: Enforces Owner, Environment, CostCenter tags
- **Naming Conventions**: Validates resource naming patterns
- **Security Controls**: Ensures proper encryption and access controls

### 2. SageMaker Policies (`policies/sagemaker.rego`)
- **Instance Type Controls**: Restricts production to approved instance types
- **Cost Optimization**: Blocks expensive instances in dev/test environments
- **Operational Standards**: Enforces monitoring and lifecycle management

### 3. Configuration Data (`policies/data/governance_config.json`)
- **Approved Instance Types**: By environment (dev/staging/prod)
- **Cost Limits**: Maximum instance costs and quotas
- **Tag Requirements**: Mandatory tags and allowed values

## Integration Points

### 1. Deployment Workflow Integration
The `scripts/deployment_workflow.py` automatically validates policies during:
- CDK synthesis
- Pre-deployment validation
- Template generation

```python
# Policy validation in deployment
validator = PolicyValidator(project_root)
validation_summary = validator.validate_cdk_templates(cdk_out_dir)
```

### 2. Pre-commit Hook
The `.githooks/pre-commit` hook runs validation on:
- Policy syntax checking
- Template validation
- Configuration validation

### 3. CI/CD Integration
Policies integrate with GitHub Actions and other CI systems through:
- Conftest CLI validation
- Exit code enforcement
- Detailed violation reporting

## Usage

### Manual Validation
```bash
# Validate all templates in cdk.out/
conftest verify --policy policies cdk.out/*.template.json

# Validate specific template
conftest verify --policy policies cdk.out/ThreatIntelStack.template.json

# Test policy syntax
opa test policies/
```

### Programmatic Validation
```python
from scripts.validate_policies import PolicyValidator

validator = PolicyValidator(project_root)
result = validator.validate_cdk_templates("cdk.out/")
```

### Deployment Integration
```bash
# Normal deployment with policy validation
python scripts/deployment_workflow.py --env dev --execute

# Policies automatically validated before deployment
# Deployment blocked if violations found
```

## Policy Examples

### Governance Tag Enforcement
```rego
# All resources must have required governance tags
required_governance_tags := {"Owner", "Environment", "CostCenter"}

deny[msg] {
    resource := input.Resources[_]
    not has_all_required_tags(resource)
    msg := sprintf("Resource missing required governance tags: %v", [required_governance_tags])
}
```

### SageMaker Instance Control
```rego
# Production SageMaker endpoints must use approved instances
deny[msg] {
    resource := input.Resources[_]
    resource.Type == "AWS::SageMaker::EndpointConfig"
    is_production_environment(resource)
    not uses_approved_instance_type(resource)
    msg := "Production SageMaker endpoints must use approved instance types (ml.m5.large, ml.m5.xlarge)"
}
```

## Configuration Management

### Environment-Specific Policies
Policies adapt based on environment tags:
- **Development**: Relaxed instance type restrictions, cost warnings
- **Staging**: Moderate restrictions, compliance checking
- **Production**: Strict governance, approved instances only

### Cost Control Integration
- Maximum instance cost limits per environment
- Automatic cost estimation and blocking
- Budget alert integration

## Monitoring and Compliance

### Validation Metrics
- Policy violation counts by type
- Deployment blocking statistics
- Compliance trending over time

### Reporting
- Detailed violation descriptions
- Remediation guidance
- Policy effectiveness metrics

## Troubleshooting

### Common Issues
1. **Policy Syntax Errors**: Use `opa fmt --diff policies/*.rego`
2. **Missing Conftest**: Install via `go install github.com/open-policy-agent/conftest@latest`
3. **Template Parsing**: Ensure valid CloudFormation JSON syntax

### Debug Mode
```bash
# Enable detailed policy evaluation
export OPA_DEBUG=true
conftest verify --policy policies cdk.out/*.template.json
```

## Security Considerations

### Policy Security
- Policies stored in version control with review process
- Immutable policy evaluation environment
- Signed policy packages for production

### Access Control
- Policy modification requires approval
- Deployment pipeline has read-only policy access
- Audit logging for policy changes

## Performance

### Optimization
- Policy caching for repeated evaluations
- Parallel template validation
- Incremental policy updates

### Benchmarks
- ~100ms per template validation
- Scales to hundreds of templates
- Minimal deployment overhead

## Future Enhancements

### Planned Features
1. **Runtime Policy Enforcement**: Active monitoring of deployed resources
2. **Policy Analytics**: Advanced compliance reporting and trending
3. **Custom Policy SDK**: Simplified policy development framework
4. **Integration Expansion**: Additional cloud providers and services

### Extensibility
- Plugin architecture for custom policies
- External data source integration
- Policy marketplace for common patterns

## Support and Maintenance

### Policy Updates
- Regular review of policy effectiveness
- Alignment with organizational changes
- Security and compliance requirement updates

### Documentation
- Policy rationale and business justification
- Implementation guides and examples
- Troubleshooting and FAQ maintenance