from abc import ABC, abstractmethod


class LeadDiscoveryProvider(ABC):
    @abstractmethod
    async def discover(self, campaign: dict, limit: int) -> list[dict]: ...
