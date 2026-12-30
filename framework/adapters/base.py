"""Base class for all Adapter plugins."""
from __future__ import annotations
from abc import ABC, abstractmethod
from ..models import Result


class BaseAdapter(ABC):
    """
    An Adapter publishes a Result to an output channel. It contains
    formatting and delivery logic only — no business logic.

    Every Adapter plugin must:
      1. Inherit from BaseAdapter
      2. Implement publish(result) returning True on success, False if skipped
      3. Register itself: @register("adapters", "my_adapter_name")

    Adapters are independent. Adding a new channel (Telegram, Slack, etc.)
    requires zero changes to the framework or other adapters.

    per_haiku: True if each haiku is its own post. Then call self.sent(rec)
    right after each one, so it is never posted twice. False if the whole day
    goes out at once.

    When something goes wrong, raise. Return False only when there is no login.
    """

    per_haiku = False
    ledger = None   # Set by the runner
    name = ""

    def __init__(self, config: dict):
        self.config = config

    def sent(self, rec: dict | None = None) -> None:
        """Remember that this haiku is out, or the whole day if no haiku is given."""
        if self.ledger is not None:
            self.ledger.mark(self.name, rec.get("tag", "") if rec else "_all")

    @abstractmethod
    def publish(self, result: Result) -> bool:
        """
        Publish result to this adapter's channel.

        Returns
        -------
        True  — published successfully
        False — skipped (e.g. missing credentials, nothing to publish)
        """
        ...
