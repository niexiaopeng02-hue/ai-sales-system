from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from app.api.router import router
from app.api.lead_discovery import router as lead_discovery_router
from app.api.outreach import router as outreach_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import engine

configure_logging()
app = FastAPI(title=settings.app_name, version="0.1.0", description="合规优先的 AI 销售获客管理系统 MVP")
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail), "details": None}})

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": "请求参数校验失败", "details": exc.errors()}})

@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "服务器内部错误", "details": None}})

@app.get("/health", tags=["health"])
def health():
    with engine.connect() as conn: conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok", "ai_provider": settings.llm_provider}

app.include_router(router)
app.include_router(lead_discovery_router)
app.include_router(outreach_router)
