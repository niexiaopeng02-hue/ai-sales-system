import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).parent / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "test-secret-with-sufficient-length"
os.environ["ADMIN_PASSWORD"] = "test-password-123"

from app.core.security import hash_password
from app.db.base import Base
from app.db.models import User, Workspace
from app.db.session import SessionLocal, engine
from app.main import app
from app.workers.tasks import execute_job

@pytest.fixture(autouse=True)
def database(monkeypatch):
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    monkeypatch.setattr(execute_job, "delay", lambda job_id: None)
    with SessionLocal() as db:
        ws = Workspace(name="测试空间"); db.add(ws); db.flush()
        user = User(workspace_id=ws.id, email="admin@example.com", password_hash=hash_password("test-password-123"), role="admin"); db.add(user)
        other_ws = Workspace(name="其他空间"); db.add(other_ws); db.flush()
        other = User(workspace_id=other_ws.id, email="other@example.com", password_hash=hash_password("test-password-123"), role="admin"); db.add(other); db.commit()
    yield

@pytest.fixture
def client(): return TestClient(app)

@pytest.fixture
def auth(client):
    res = client.post("/auth/login", json={"email":"admin@example.com","password":"test-password-123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}

