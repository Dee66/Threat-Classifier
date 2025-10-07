# Policy-as-a-Service (PaS) Governance Controls for CDK Deployments
# Ensures all AWS resources meet governance requirements before deployment

package aws.governance

import rego.v1

# DENY: Resources without required governance tags
deny contains msg if {
	resource := input.Resources[_]
	resource.Type in governance_required_resources
	not has_required_tags(resource)
	msg := sprintf("Resource %s missing required governance tags (Owner, Environment, CostCenter)", [resource.Type])
}

# DENY: S3 buckets without encryption
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::S3::Bucket"
	not has_bucket_encryption(resource)
	msg := sprintf("S3 Bucket must have encryption enabled for governance compliance")
}

# DENY: S3 buckets without lifecycle policies
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::S3::Bucket"
	not has_lifecycle_configuration(resource)
	msg := sprintf("S3 Bucket must have lifecycle configuration for cost governance")
}

# DENY: SageMaker endpoints without data capture
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::SageMaker::EndpointConfig"
	not has_data_capture_config(resource)
	msg := sprintf("SageMaker EndpointConfig must enable data capture for model monitoring")
}

# DENY: CloudTrail without encryption
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::CloudTrail::Trail"
	not has_cloudtrail_encryption(resource)
	msg := sprintf("CloudTrail must use KMS encryption for audit log protection")
}

# DENY: Lambda functions without log retention
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::Lambda::Function"
	not has_log_group_with_retention(resource)
	msg := sprintf("Lambda function must have CloudWatch log group with defined retention")
}

# DENY: Resources without cost center tag in production
deny contains msg if {
	resource := input.Resources[_]
	resource.Type in cost_tracking_resources
	is_production_environment
	not has_cost_center_tag(resource)
	msg := sprintf("Production resource %s must have CostCenter tag for FinOps tracking", [resource.Type])
}

# Helper functions
governance_required_resources := {
	"AWS::S3::Bucket",
	"AWS::SageMaker::Endpoint",
	"AWS::SageMaker::EndpointConfig",
	"AWS::SageMaker::Model",
	"AWS::Lambda::Function",
	"AWS::CloudTrail::Trail",
	"AWS::StepFunctions::StateMachine",
	"AWS::KMS::Key"
}

cost_tracking_resources := {
	"AWS::SageMaker::Endpoint",
	"AWS::SageMaker::EndpointConfig",
	"AWS::Lambda::Function",
	"AWS::StepFunctions::StateMachine"
}

has_required_tags(resource) if {
	tags := resource.Properties.Tags
	has_tag(tags, "Owner")
	has_tag(tags, "Environment")
	has_tag(tags, "CostCenter")
}

has_tag(tags, key) if {
	some tag in tags
	tag.Key == key
	tag.Value != ""
}

has_bucket_encryption(resource) if {
	resource.Properties.BucketEncryption
}

has_lifecycle_configuration(resource) if {
	resource.Properties.LifecycleConfiguration
}

has_data_capture_config(resource) if {
	resource.Properties.DataCaptureConfig
}

has_cloudtrail_encryption(resource) if {
	resource.Properties.KMSKeyId
}

has_log_group_with_retention(resource) if {
	# Check if there's a corresponding log group with retention
	log_group := input.Resources[_]
	log_group.Type == "AWS::Logs::LogGroup"
	log_group.Properties.RetentionInDays
}

has_cost_center_tag(resource) if {
	tags := resource.Properties.Tags
	has_tag(tags, "CostCenter")
}

is_production_environment if {
	# Check if any resource has Environment=prod tag
	resource := input.Resources[_]
	tags := resource.Properties.Tags
	some tag in tags
	tag.Key == "Environment"
	contains(tag.Value, "prod")
}