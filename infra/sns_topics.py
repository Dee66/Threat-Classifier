"""SNS topic helpers for notification wiring."""

from __future__ import annotations

from typing import List

from aws_cdk import aws_sns as sns
from aws_cdk import Stack

from .context import StackContext, StatusEmitter


def resolve_notification_topics(stack: Stack, context: StackContext, status: StatusEmitter) -> List[sns.ITopic]:
    """Resolve SNS topics defined in configuration."""

    topics: list[sns.ITopic] = []
    for name, arn in context.monitoring.sns_topics.items():
        identifier = f"Sns{name.title().replace('_', '')}"
        topics.append(sns.Topic.from_topic_arn(stack, identifier, arn))

    status.signal("SNS", f"Resolved {len(topics)} notification topic(s)")
    return topics
