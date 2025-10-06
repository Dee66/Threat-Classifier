from __future__ import annotations

import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import Environment

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alert_triage_classifier.config import clear_config_cache, load_config
from infra.context import StackContext, StatusEmitter
from infra import networking


@pytest.fixture(scope="function")
def dev_context():
    clear_config_cache()
    config = load_config("dev")
    yield StackContext(app_config=config)
    clear_config_cache()


def test_provision_networking_falls_back_when_lookup_fails(monkeypatch, dev_context):
    app = cdk.App()
    stack = cdk.Stack(
        app,
        "NetworkingTest",
        env=Environment(account=dev_context.aws.account_id, region=dev_context.aws.region),
    )
    status = StatusEmitter(stack)

    def _raise_lookup(cls, *args, **kwargs):
        raise RuntimeError("lookup disabled for test")

    monkeypatch.setattr(networking.ec2.Vpc, "from_lookup", classmethod(_raise_lookup))

    resources = networking.provision_networking(stack, dev_context, status)

    assert resources.vpc.node.id == "AlertClassifierPlaceholderVpc"
    assert len(resources.private_subnets) == len(dev_context.networking.private_subnet_ids)
    assert resources.subnet_selection is not None
    assert all(subnet.subnet_id in dev_context.networking.private_subnet_ids for subnet in resources.private_subnets)
    assert all(
        sg.security_group_id in dev_context.networking.security_group_ids for sg in resources.security_groups
    )
