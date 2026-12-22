"""FastAPI app. Run: uvicorn app.main:app --reload  then open http://127.0.0.1:8000"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()
if os.getenv("ENV_FILE"):  # e.g. credentials kept outside the repo
    load_dotenv(os.getenv("ENV_FILE"))

from app import audit  # noqa: E402
from app.pipeline import ask  # noqa: E402

app = FastAPI(title="LoanQuery: Talk to Loan Data (SYNTHETIC data, not Mahindra Finance data)")
STATIC = Path(__file__).parent / "static"


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    mode: str = "graph"


@app.post("/ask")
def ask_endpoint(body: AskIn):
    return ask(body.question, mode=body.mode if body.mode in ("graph", "full_schema") else "graph")


@app.get("/audit")
def audit_endpoint(limit: int = 50):
    return audit.recent(min(max(limit, 1), 500))


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
