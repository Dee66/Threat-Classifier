# SageMaker-specific governance policies
# Enforces approved instance types and configurations

package aws.sagemaker

import rego.v1

# DENY: Production SageMaker endpoints using non-approved instance types
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::SageMaker::EndpointConfig"
	is_production_environment
	not uses_approved_instance_type(resource)
	msg := sprintf("Production SageMaker endpoint must use approved ml.m5 instance types, found: %s", [get_instance_type(resource)])
}

# DENY: SageMaker endpoints without model package ARN in production
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::SageMaker::Model"
	is_production_environment
	not has_model_package_arn(resource)
	msg := sprintf("Production SageMaker model must reference approved Model Package ARN")
}

# DENY: Expensive instance types in dev environment
deny contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::SageMaker::EndpointConfig"
	is_dev_environment
	uses_expensive_instance_type(resource)
	msg := sprintf("Dev environment cannot use expensive instance type: %s", [get_instance_type(resource)])
}

# WARN: Non-cost-optimized instance types
warn contains msg if {
	resource := input.Resources[_]
	resource.Type == "AWS::SageMaker::EndpointConfig"
	not uses_cost_optimized_instance(resource)
	msg := sprintf("Consider using cost-optimized instance type instead of: %s", [get_instance_type(resource)])
}

# Helper functions
approved_prod_instance_types := {
	"ml.m5.large",
	"ml.m5.xlarge",
	"ml.m5.2xlarge",
	"ml.m5.4xlarge"
}

expensive_instance_types := {
	"ml.p3.2xlarge",
	"ml.p3.8xlarge",
	"ml.p3.16xlarge",
	"ml.p4d.24xlarge",
	"ml.g4dn.xlarge",
	"ml.g4dn.2xlarge"
}

cost_optimized_instances := {
	"ml.t3.medium",
	"ml.t3.large",
	"ml.m5.large",
	"ml.m5.xlarge"
}

uses_approved_instance_type(resource) if {
	instance_type := get_instance_type(resource)
	instance_type in approved_prod_instance_types
}

uses_expensive_instance_type(resource) if {
	instance_type := get_instance_type(resource)
	instance_type in expensive_instance_types
}

uses_cost_optimized_instance(resource) if {
	instance_type := get_instance_type(resource)
	instance_type in cost_optimized_instances
}

get_instance_type(resource) := instance_type if {
	production_variants := resource.Properties.ProductionVariants
	some variant in production_variants
	instance_type := variant.InstanceType
}

has_model_package_arn(resource) if {
	containers := resource.Properties.Containers
	some container in containers
	container.ModelPackageName
}

is_production_environment if {
	resource := input.Resources[_]
	tags := resource.Properties.Tags
	some tag in tags
	tag.Key == "Environment"
	contains(tag.Value, "prod")
}

is_dev_environment if {
	resource := input.Resources[_]
	tags := resource.Properties.Tags
	some tag in tags
	tag.Key == "Environment"
	contains(tag.Value, "dev")
}