"""Async-first Detector contract shared by future adapters and baselines."""

import asyncio
from abc import ABC, abstractmethod

from ..policy import Policy
from ..types import Detection


class Detector(ABC):
    @abstractmethod
    async def adetect(self, text: str, policy: Policy, *, propagate: bool = True) -> Detection:
        """Detect PII; errors and cancellation must propagate to the caller."""

    def detect(self, text: str, policy: Policy, *, propagate: bool = True) -> Detection:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.adetect(text, policy, propagate=propagate))
        raise RuntimeError("detect() cannot run inside an event loop; await adetect() instead")
