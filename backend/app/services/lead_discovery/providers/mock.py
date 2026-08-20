from app.services.lead_discovery.providers.base import LeadDiscoveryProvider


class MockDiscoveryProvider(LeadDiscoveryProvider):
    async def discover(self, campaign: dict, limit: int) -> list[dict]:
        industry = (campaign.get("target_industries") or ["包装机械"])[0]
        run = campaign["id"][:8]
        profiles = ["high"] * 4 + ["medium"] * 3 + ["low"] * 2 + ["error"]
        rows = []
        for index, profile in enumerate(profiles, 1):
            website = f"https://mock-{run}-{index}.example"
            rows.append({
                "company_name": f"Mock获客候选-{run}-{index:02d}", "website": website,
                "region": "华东" if index <= 6 else "华南",
                "industry": industry if profile not in {"low", "error"} else "通用商贸",
                "source_url": f"{website}/about", "source_type": "mock", "profile": profile,
                "source_title": "Mock Discovery Result", "source_snippet": "隔离测试候选",
                "source_provider": "mock", "search_query": "mock campaign",
                "discovery_evidence": [{"evidence_text": "MockDiscoveryProvider 生成的隔离测试候选，不代表真实企业",
                                        "text": "MockDiscoveryProvider 生成的隔离测试候选，不代表真实企业",
                                        "source_url": f"{website}/about"}],
            })
        if campaign.get("name", "").endswith(" E2E"):
            rows[8].update({"company_name": "演示·恒川包装机械有限公司",
                            "website": "https://example.invalid/", "industry": "包装机械", "profile": "high"})
        return rows[:limit]
