import json
from openai import OpenAI
from app.core.config import settings
from app.integrations.contracts import AIProvider
from app.schemas import AnalysisOutput, SalesContentOutput

class MockAIProvider(AIProvider):
    model = "mock-ai-v1"
    def analyze_company(self, input_data: dict) -> AnalysisOutput:
        offers = input_data.get("offers", [])
        offer = offers[0] if offers else {"id": None, "name": "暂无匹配产品"}
        industry = input_data.get("industry") or "未知行业"
        return AnalysisOutput(score=78, recommended_offer=offer["name"], recommended_offer_id=offer.get("id"), pain_points=[f"{industry}企业的信息分散，需进一步访谈确认", "销售线索跟进可能依赖人工记录"], sales_strategy=["先确认现有流程和数据来源", "用小范围试点验证自动化价值"], evidence=[f"企业公开/导入资料：{input_data.get('description') or '暂无详细介绍'}", f"员工规模：{input_data.get('employee_range') or '未知'}"], confidence=0.76)
    def generate_sales_content(self, input_data: dict) -> SalesContentOutput:
        company = input_data["company"]
        offer = input_data["offer"]
        channel = input_data["channel"]
        subject = f"关于{company['name']}业务流程优化的交流建议" if channel == "email" else None
        content = f"您好，我们了解到{company['name']}公开/导入资料显示其业务与{company.get('industry') or '相关领域'}有关。我们提供“{offer['name']}”，希望先了解贵司当前流程与实际需求，再判断是否适合开展小范围试点。以上为 AI 草稿，内容未经发送，请人工审核。"
        return SalesContentOutput(subject=subject, content=content)

class OpenAIProvider(AIProvider):
    def __init__(self):
        if not settings.openai_api_key:
            raise RuntimeError("未配置 OPENAI_API_KEY")
        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model
    def analyze_company(self, input_data: dict) -> AnalysisOutput:
        response = self.client.responses.parse(model=self.model, reasoning={"effort": "low"}, input=[
            {"role": "system", "content": "你是合规的 B2B 销售分析助手。只依据输入，不把未知信息写成事实；每项判断给出依据。"},
            {"role": "user", "content": json.dumps(input_data, ensure_ascii=False)}], text_format=AnalysisOutput)
        if not response.output_parsed:
            raise RuntimeError("OpenAI 未返回可验证的结构化分析")
        return response.output_parsed
    def generate_sales_content(self, input_data: dict) -> SalesContentOutput:
        response = self.client.responses.parse(model=self.model, reasoning={"effort": "low"}, input=[
            {"role": "system", "content": "生成克制、真实、简短的 B2B 销售草稿。仅引用输入事实，不夸大效果，不承诺成交，明确这是待人工审核的 AI 草稿。"},
            {"role": "user", "content": json.dumps(input_data, ensure_ascii=False)}], text_format=SalesContentOutput)
        if not response.output_parsed:
            raise RuntimeError("OpenAI 未返回可验证的结构化草稿")
        return response.output_parsed

def get_ai_provider() -> AIProvider:
    return OpenAIProvider() if settings.llm_provider.lower() == "openai" else MockAIProvider()

