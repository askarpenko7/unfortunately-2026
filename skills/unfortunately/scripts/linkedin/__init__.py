"""LinkedIn collection, classification, and cross-channel email deduplication."""

from .models import (
    EmailEvent,
    LinkedInApplication,
    LinkedInCollection,
    LinkedInMessage,
    LinkedInThread,
)

__all__ = [
    "EmailEvent",
    "LinkedInApplication",
    "LinkedInCollection",
    "LinkedInMessage",
    "LinkedInThread",
]
