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


def run_flow(base_url: str, test_run_id: str):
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
        require(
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
        qualified = next(item for item in candidates if item["status"] == "qualified")
        imported_candidate = require(
            client.post(f"/lead-discovery/candidates/{qualified['id']}/import"),
            201,
        )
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
        result = run_flow(f"http://127.0.0.1:{port}", test_run_id)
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
