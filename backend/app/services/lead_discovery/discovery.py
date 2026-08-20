from app.core.config import settings
from app.services.lead_discovery.providers import (LeadDiscoveryProvider,
                                                   MockDiscoveryProvider,
                                                   SearchDiscoveryProvider)
from app.services.lead_discovery.providers.search import build_search_queries


def get_discovery_provider(mode: str) -> LeadDiscoveryProvider:
    selected = settings.lead_discovery_provider if mode == "search" else mode
    if selected == "mock":
        return MockDiscoveryProvider()
    if selected in {"search", "brave"}:
        return SearchDiscoveryProvider()
    raise RuntimeError(f"{selected} Discovery Provider 尚未配置；未伪造搜索结果")


__all__ = ["LeadDiscoveryProvider", "MockDiscoveryProvider", "SearchDiscoveryProvider",
           "build_search_queries", "get_discovery_provider"]
