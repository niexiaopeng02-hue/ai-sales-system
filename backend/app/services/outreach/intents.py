import json

from openai import OpenAI

from app.core.config import settings
from app.schemas import ReplyIntentOutput


def _rules(subject: str, body: str) -> ReplyIntentOutput:
    text = f"{subject}\n{body}".lower()
    rows = [
        ("bounce", ("mail delivery subsystem", "undelivered mail", "delivery status notification", "退信")),
        ("unsubscribe", ("unsubscribe", "remove me", "不要再联系", "退订", "stop")),
        ("auto_reply", ("auto reply", "automatic reply", "out of office", "自动回复")),
        ("pricing", ("price", "pricing", "报价", "价格", "费用")),
        ("technical_question", ("technical", "specification", "参数", "接口", "技术")),
        ("need_more_info", ("more info", "资料", "介绍", "案例")),
        ("later", ("later", "下个月", "以后", "暂时")),
        ("not_interested", ("not interested", "没兴趣", "不需要", "不考虑")),
        ("wrong_contact", ("wrong contact", "找错人", "已离职")),
        ("interested", ("interested", "有兴趣", "可以聊", "安排演示", "demo")),
    ]
    intent = next((name for name, words in rows if any(word in text for word in words)), "unknown")
    risky = intent in {"pricing", "technical_question"} or any(word in text for word in ("合同", "付款", "法律", "交付", "定制范围"))
    actions = {"unsubscribe": "立即退订并停止全部跟进", "bounce": "标记邮箱无效并停止跟进",
               "interested": "由销售人员尽快人工跟进", "auto_reply": "等待人工复核，无需自动回复"}
    return ReplyIntentOutput(intent=intent, confidence=0.95 if intent != "unknown" else 0.4,
                             summary=body.strip()[:300] or subject[:300],
                             recommended_next_action=actions.get(intent, "生成回复草稿并由人工审核"),
                             needs_human=risky or intent in {"interested", "need_more_info"})


def classify_reply(subject: str, body: str) -> ReplyIntentOutput:
    safe = _rules(subject, body)
    if safe.intent in {"unsubscribe", "bounce", "auto_reply"}:
        return safe
    if (settings.ai_provider or settings.llm_provider).lower() != "openai":
        return safe
    if not settings.openai_api_key:
        raise RuntimeError("未配置 OPENAI_API_KEY")
    response = OpenAI(api_key=settings.openai_api_key).responses.parse(
        model=settings.openai_model, reasoning={"effort": "low"},
        input=[{"role": "system", "content": "仅依据邮件正文分类回复意图。价格、合同、付款、交付承诺和不确定技术问题必须 needs_human=true；不要生成发送内容。"},
               {"role": "user", "content": json.dumps({"subject": subject, "body": body}, ensure_ascii=False)}],
        text_format=ReplyIntentOutput)
    if not response.output_parsed:
        raise RuntimeError("AI 未返回有效回复分类")
    return response.output_parsed
