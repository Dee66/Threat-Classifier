"""VPC and networking resources."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from aws_cdk import aws_ec2 as ec2
from aws_cdk import Stack

from .context import StackContext, StatusEmitter

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NetworkingResources:
    vpc: ec2.IVpc
    private_subnets: list[ec2.ISubnet]
    security_groups: list[ec2.ISecurityGroup]
    subnet_selection: ec2.SubnetSelection | None


def provision_networking(stack: Stack, context: StackContext, status: StatusEmitter) -> NetworkingResources:
    networking = context.networking
    try:
        vpc = ec2.Vpc.from_lookup(stack, "AlertClassifierVpc", vpc_id=networking.vpc_id)
        logger.debug("Using pre-existing VPC %s from configuration.", networking.vpc_id)
    except Exception as exc:  # pragma: no cover - offline synth/test fallback
        logger.warning("Falling back to placeholder VPC for synth: %s", exc)
        vpc = ec2.Vpc(
            stack,
            "AlertClassifierPlaceholderVpc",
            max_azs=2,
            nat_gateways=0,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="Private", subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            ],
        )

    private_subnets: list[ec2.ISubnet] = []
    for index, subnet_id in enumerate(networking.private_subnet_ids, start=1):
        private_subnets.append(ec2.Subnet.from_subnet_id(stack, f"PrivateSubnet{index}", subnet_id))

    security_groups: list[ec2.ISecurityGroup] = []
    for index, sg_id in enumerate(networking.security_group_ids, start=1):
        security_groups.append(ec2.SecurityGroup.from_security_group_id(stack, f"ExecutionSecurityGroup{index}", sg_id))

    subnet_selection = ec2.SubnetSelection(subnets=private_subnets) if private_subnets else None
    status.signal("EC2", "Networking resources provisioned")
    return NetworkingResources(vpc=vpc, private_subnets=private_subnets, security_groups=security_groups, subnet_selection=subnet_selection)
