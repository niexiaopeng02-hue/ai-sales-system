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
        subject = f"关于{company['name']}销售资料与客户跟进的一个建议" if channel == "email" else None
        if input_data.get("outreach"):
            machinery = "知识库" in offer["name"]
            opening = f"您好，我看到{company['name']}公开资料中涉及{company.get('industry') or '多类产品与应用场景'}。"
            pain = "设备型号、参数和非标方案较多时，售前答疑往往需要工程师反复参与。" if machinery else "海外询盘分散在邮件、报价和跟进记录中时，销售容易遗漏下一步动作。"
            solution = f"我们在做“{offer['name']}”，可先把现有资料和流程整理成一个小范围试点，验证是否能缩短重复回复和跟进时间。"
            cta = "如果这个场景与贵司接近，是否方便用十分钟交流一下现有做法？"
            return SalesContentOutput(subject=subject, opening=opening, pain_point=pain, solution=solution,
                                      cta=cta, content="\n\n".join((opening, pain, solution, cta)))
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
        offer_name = input_data.get("offer", {}).get("name", "")
        focus = ("机械自动化企业：围绕型号参数、非标定制、工程师售前、资料分散，推荐设备知识库。"
                 if "知识库" in offer_name else
                 "外贸制造企业：围绕询盘整理、客户分类、报价、邮件、跟进和 CRM 流程。")
        response = self.client.responses.parse(model=self.model, reasoning={"effort": "low"}, input=[
            {"role": "system", "content": f"生成克制、真实、个性化的 B2B 邮件草稿。只引用输入证据，不补充未知事实，不夸大或承诺结果。{focus} 输出 subject、opening、pain_point、solution、cta 和拼装后的 content。中文 120-220 字，英文 80-150 词；只写一个企业观察、一个痛点、一个方案和一个简单 CTA。"},
            {"role": "user", "content": json.dumps(input_data, ensure_ascii=False)}], text_format=SalesContentOutput)
        if not response.output_parsed:
            raise RuntimeError("OpenAI 未返回可验证的结构化草稿")
        return response.output_parsed

def get_ai_provider() -> AIProvider:
    return OpenAIProvider() if settings.llm_provider.lower() == "openai" else MockAIProvider()
