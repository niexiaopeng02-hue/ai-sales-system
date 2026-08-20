import os
import socket
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "compose.e2e.yaml"
RUNTIME_CONFIG = dotenv_values(ROOT / ".env.runtime")
EMAIL = os.getenv("E2E_ADMIN_EMAIL") or RUNTIME_CONFIG.get("ADMIN_EMAIL") or "admin@example.com"
PASSWORD = os.getenv("E2E_ADMIN_PASSWORD") or RUNTIME_CONFIG.get("ADMIN_PASSWORD")

if not PASSWORD:
    raise RuntimeError("未找到管理员密码：请配置 .env.runtime，或设置 E2E_ADMIN_PASSWORD")


def require(response: httpx.Response, expected: int = 200):
    if response.status_code != expected:
        raise RuntimeError(
            f"{response.request.method} {response.request.url}: "
            f"{response.status_code} {response.text}"
        )
    return response.json() if response.content else None


def wait_job(client: httpx.Client, job_id: str):
    for _ in range(45):
        job = require(client.get(f"/jobs/{job_id}"))
        if job["status"] in {"succeeded", "completed"}:
            return job
        if job["status"] == "failed":
            raise RuntimeError(job["error_message"])
        time.sleep(1)
    raise TimeoutError(f"任务 {job_id} 超时")


def available_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def compose(
    project: str,
    *args: str,
    env: dict[str, str],
    check: bool = True,
    capture_output: bool = False,
):
    return subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "-p", project, *args],
        cwd=ROOT,
        env=env,
        check=check,
        text=True,
        capture_output=capture_output,
    )


def force_day3_due(project: str, sequence_id: str, message_id: str, env: dict[str, str]):
    code = (
        "from datetime import datetime,timedelta,timezone;"
        "from app.db.session import SessionLocal;"
        "from app.db.models import FollowUpSequence,OutreachMessage;"
        "from app.services.outreach.service import prepare_due_followups;"
        "db=SessionLocal();"
        f"s=db.get(FollowUpSequence,'{sequence_id}');m=db.get(OutreachMessage,'{message_id}');"
        "m.sent_at=datetime.now(timezone.utc)-timedelta(days=4);"
        "s.next_follow_up_at=datetime.now(timezone.utc)-timedelta(seconds=1);"
        "db.commit();"
        "created=prepare_due_followups(db);"
        "assert len(created)==1,created;"
        "db.close()"
    )
    compose(project, "exec", "-T", "backend-e2e", "python", "-c", code, env=env)


def run_flow(base_url: str, test_run_id: str, project: str, env: dict[str, str]):
    with httpx.Client(base_url=base_url, timeout=20) as client:
        health = require(client.get("/health"))
        token = require(
            client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
        )["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        company_name = f"E2E虚构设备企业-{test_run_id}"
        offer_name = f"E2E AI 产品-{test_run_id}"
        csv_data = (
            "name,industry,region,employee_range,description\n"
            f"{company_name},设备制造,华东,50-99,E2E test_run_id={test_run_id}\n"
        ).encode()
        preview = require(
            client.post(
                "/imports/preview",
                files={"file": (f"{test_run_id}.csv", csv_data, "text/csv")},
            )
        )
        imported = require(
            client.post(
                "/imports/companies",
                files={"file": (f"{test_run_id}.csv", csv_data, "text/csv")},
            )
        )
        companies = require(client.get(f"/companies?keyword={test_run_id}"))
        company = companies["items"][0]
        offer = require(
            client.post(
                "/offers",
                json={
                    "name": offer_name,
                    "target_industry": "设备制造",
                    "description": f"端到端测试产品 test_run_id={test_run_id}",
                    "pain_points_json": ["资料分散"],
                    "selling_points_json": ["可追溯"],
                    "status": "active",
                },
            ),
            201,
        )
        analysis_job = require(
            client.post(
                "/analyses",
                json={
                    "company_id": company["id"],
                    "idempotency_key": f"e2e-analysis-{test_run_id}",
                },
            ),
            202,
        )
        wait_job(client, analysis_job["id"])
        analyses = require(client.get(f"/analyses?company_id={company['id']}"))
        draft_job = require(
            client.post(
                "/sales-drafts/generate",
                json={
                    "company_id": company["id"],
                    "offer_id": offer["id"],
                    "channel": "email",
                    "idempotency_key": f"e2e-draft-{test_run_id}",
                },
            ),
            202,
        )
        draft_done = wait_job(client, draft_job["id"])
        draft_id = draft_done["output_json"]["draft_id"]
        draft = require(
            client.post(
                f"/sales-drafts/{draft_id}/decision",
                json={"decision": "approved"},
            )
        )
        follow_up = require(
            client.post(
                "/follow-up-tasks",
                json={
                    "company_id": company["id"],
                    "action_type": "call",
                    "title": f"E2E 回访-{test_run_id}",
                    "scheduled_at": (
                        datetime.now(timezone.utc) + timedelta(days=1)
                    ).isoformat(),
                    "status": "pending",
                },
            ),
            201,
        )
        knowledge_offer = require(
            client.post(
                "/offers",
                json={
                    "name": "设备制造企业AI知识库",
                    "target_industry": "设备制造",
                    "description": "E2E 隔离产品",
                    "pain_points_json": ["资料复杂"],
                    "selling_points_json": ["来源可追溯"],
                    "status": "active",
                },
            ),
            201,
        )
        discovery_campaign = require(
            client.post(
                "/lead-discovery/campaigns",
                json={
                    "name": "机械自动化设备企业 E2E",
                    "target_market": "设备制造",
                    "target_industries": ["包装机械", "自动化设备"],
                    "target_regions": ["华东"],
                    "keywords": ["产品中心"],
                    "excluded_keywords": [],
                    "min_score": 65,
                    "daily_limit": 10,
                    "source_mode": "mock",
                },
            ),
            201,
        )
        discovery_job = require(
            client.post(f"/lead-discovery/campaigns/{discovery_campaign['id']}/run"),
            202,
        )
        discovery_done = wait_job(client, discovery_job["id"])
        candidates = require(client.get("/lead-discovery/candidates?page_size=100"))["items"]
        qualified = max((item for item in candidates if item["status"] == "qualified"),
                        key=lambda item: item["overall_score"])
        if qualified["overall_score"] < 80:
            raise RuntimeError("隔离 E2E 未生成 High Lead")
        imported_candidate = require(
            client.post(f"/lead-discovery/candidates/{qualified['id']}/import"),
            201,
        )
        outreach_company_id = imported_candidate["company_id"]
        outreach_email = f"sales-{test_run_id[:10]}@e2e-example.com"
        require(client.post("/contact-points", json={
            "company_id": outreach_company_id, "type": "email", "value": outreach_email,
            "is_public_business": True, "source_url": "https://e2e.invalid/contact",
            "verification_status": "verified", "consent_status": "unknown",
        }), 201)
        account = require(client.post("/outreach/email-accounts", json={
            "name": f"E2E Mock Mail-{test_run_id}", "email_address": "sender@e2e-example.com",
            "display_name": "E2E Sender", "smtp_host": "smtp.e2e.invalid", "smtp_port": 587,
            "smtp_username": "sender@e2e-example.com", "smtp_password_env_key": "E2E_SMTP_PASSWORD",
            "smtp_use_tls": True, "imap_host": "imap.e2e.invalid", "imap_port": 993,
            "imap_username": "sender@e2e-example.com", "imap_password_env_key": "E2E_IMAP_PASSWORD",
            "imap_use_ssl": True, "is_active": True,
        }), 201)
        outreach_campaign = require(client.post("/outreach/campaigns", json={
            "name": f"E2E Outreach-{test_run_id}", "status": "active",
            "product_id": knowledge_offer["id"], "min_lead_score": 80,
            "allowed_industries": [], "daily_send_limit": 10, "followup_enabled": True,
            "followup_days": [0, 3, 7, 14], "auto_approve_followups": False,
            "sender_account_id": account["id"],
        }), 201)
        enrollment = require(client.post(
            f"/outreach/campaigns/{outreach_campaign['id']}/enroll",
            json={"company_id": outreach_company_id, "recipient_email": outreach_email,
                  "manual_override": False},
        ), 201)
        initial_draft = enrollment["draft"]
        require(client.post(f"/sales-drafts/{initial_draft['id']}/decision",
                            json={"decision": "approved"}))
        initial_send = require(client.post(f"/outreach/drafts/{initial_draft['id']}/send",
            json={"idempotency_key": f"e2e-send-0-{test_run_id}"}))
        initial_message = initial_send["message"]
        duplicate_send = require(client.post(f"/outreach/drafts/{initial_draft['id']}/send",
            json={"idempotency_key": f"e2e-send-0-retry-{test_run_id}"}))
        if duplicate_send["created"] or duplicate_send["message"]["id"] != initial_message["id"]:
            raise RuntimeError("Mock 邮件发送幂等检查失败")

        force_day3_due(project, enrollment["sequence"]["id"], initial_message["id"], env)
        approval_queue = require(client.get("/outreach/approval-queue"))
        followup_draft = next(row for row in approval_queue
                              if row["follow_up_sequence_id"] == enrollment["sequence"]["id"]
                              and row["follow_up_step"] == 1)
        require(client.post(f"/sales-drafts/{followup_draft['id']}/decision",
                            json={"decision": "approved"}))
        followup_send = require(client.post(f"/outreach/drafts/{followup_draft['id']}/send",
            json={"idempotency_key": f"e2e-send-day3-{test_run_id}"}))
        require(client.post("/outreach/mock-inbound", json={
            "outbound_message_id": followup_send["message"]["id"], "sender_email": outreach_email,
            "subject": "Re: 想进一步了解", "body": "有兴趣，请发一份演示安排。",
        }), 201)
        timeline = require(client.get(f"/outreach/companies/{outreach_company_id}/timeline"))
        if timeline["contact_status"] != "interested" or timeline["sequences"][0]["status"] != "stopped":
            raise RuntimeError("Interested 回复未停止 Follow-up")

        second_email = f"unsubscribe-{test_run_id[:10]}@e2e-example.com"
        second_company = require(client.post("/companies", json={
            "name": f"E2E退订企业-{test_run_id}", "industry": "设备制造", "region": "华东",
            "website": "https://unsubscribe.e2e.invalid", "description": "E2E unsubscribe scenario",
            "crm_status": "prospect",
        }), 201)
        require(client.post("/contact-points", json={
            "company_id": second_company["id"], "type": "email", "value": second_email,
            "is_public_business": True, "source_url": "https://unsubscribe.e2e.invalid/contact",
            "verification_status": "verified", "consent_status": "unknown",
        }), 201)
        second_enrollment = require(client.post(
            f"/outreach/campaigns/{outreach_campaign['id']}/enroll",
            json={"company_id": second_company["id"], "recipient_email": second_email,
                  "manual_override": True},
        ), 201)
        require(client.post(f"/sales-drafts/{second_enrollment['draft']['id']}/decision",
                            json={"decision": "approved"}))
        second_send = require(client.post(
            f"/outreach/drafts/{second_enrollment['draft']['id']}/send",
            json={"idempotency_key": f"e2e-send-unsub-{test_run_id}"}))
        require(client.post("/outreach/mock-inbound", json={
            "outbound_message_id": second_send["message"]["id"], "sender_email": second_email,
            "subject": "退订", "body": "请退订，不要再联系。",
        }), 201)
        second_timeline = require(client.get(f"/outreach/companies/{second_company['id']}/timeline"))
        if second_timeline["contact_status"] != "unsubscribed" or second_timeline["sequences"][0]["status"] != "stopped":
            raise RuntimeError("退订未停止 Follow-up")
        return {
            "test_run_id": test_run_id,
            "health": health["status"],
            "preview_valid": preview["valid"],
            "imported": imported["success"],
            "analysis_score": analyses[0]["score"],
            "draft_status": draft["status"],
            "follow_up": follow_up["status"],
            "lead_discovery": discovery_done["output_json"],
            "candidate_count": len(candidates),
            "candidate_imported": imported_candidate["candidate"]["status"],
            "outreach_high_score": qualified["overall_score"],
            "outbound_idempotent": not duplicate_send["created"],
            "day3_followup_sent": followup_send["message"]["status"],
            "reply_status": timeline["contact_status"],
            "unsubscribe_status": second_timeline["contact_status"],
        }


def main():
    test_run_id = uuid.uuid4().hex
    project = f"ai-sales-e2e-{test_run_id[:10]}"
    port = available_port()
    env = {**os.environ, "E2E_API_PORT": str(port)}
    started = False
    result = None
    cleanup_error = None
    try:
        compose(
            project,
            "up",
            "--build",
            "-d",
            "--wait",
            "backend-e2e",
            "worker-e2e",
            env=env,
        )
        started = True
        result = run_flow(f"http://127.0.0.1:{port}", test_run_id, project, env)
    finally:
        try:
            compose(project, "down", "--remove-orphans", env=env, check=False)
        except Exception as exc:
            cleanup_error = str(exc)
        remaining = compose(
            project,
            "ps",
            "-q",
            env=env,
            check=False,
            capture_output=True,
        ).stdout.strip()
        isolated_database_removed = not remaining
        if result:
            print({**result, "isolated_database_removed": isolated_database_removed})
        if cleanup_error or not isolated_database_removed:
            raise RuntimeError(
                cleanup_error or "临时 E2E 容器仍存在，请检查 Docker 状态"
            )
        if not started:
            print({"test_run_id": test_run_id, "isolated_database_removed": True})


if __name__ == "__main__":
    main()
