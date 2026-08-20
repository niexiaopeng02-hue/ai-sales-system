from abc import ABC, abstractmethod


class LeadDiscoveryProvider(ABC):
    @abstractmethod
    async def discover(self, campaign: dict) -> list[dict]: ...


class MockDiscoveryProvider(LeadDiscoveryProvider):
    async def discover(self, campaign: dict) -> list[dict]:
        industry = (campaign.get("target_industries") or ["包装机械"])[0]
        run = campaign["id"][:8]
        profiles = ["high"] * 4 + ["medium"] * 3 + ["low"] * 2 + ["error"]
        rows = []
        for index, profile in enumerate(profiles, 1):
            rows.append({
                "company_name": f"Mock获客候选-{run}-{index:02d}",
                "website": f"https://mock-{run}-{index}.example",
                "region": "华东" if index <= 6 else "华南",
                "industry": industry if profile not in {"low", "error"} else "通用商贸",
                "source_url": f"https://mock-{run}-{index}.example/about",
                "source_type": "mock",
                "profile": profile,
                "discovery_evidence": [{
                    "text": "MockDiscoveryProvider 生成的隔离测试候选，不代表真实企业",
                    "source_url": f"https://mock-{run}-{index}.example/about",
                }],
            })
        if campaign.get("name", "").endswith(" E2E"):
            rows[8].update({
                "company_name": "演示·恒川包装机械有限公司",
                "website": "https://example.invalid/",
                "industry": "包装机械",
                "profile": "high",
            })
        return rows[: campaign.get("daily_limit", 20)]


def get_discovery_provider(mode: str) -> LeadDiscoveryProvider:
    if mode == "mock":
        return MockDiscoveryProvider()
    raise RuntimeError(f"{mode} Discovery Provider 尚未配置；未伪造搜索结果")
