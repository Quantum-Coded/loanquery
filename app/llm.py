"""LLM call via plain httpx REST (Groq OpenAI-compatible API, or Google Gemini). Model from LLM_MODEL."""
from __future__ import annotations

import os
import re

import httpx

SYSTEM = """You write one SQL query for an analytics database of a SYNTHETIC Indian vehicle-finance NBFC.
Rules:
- Output ONLY the SQL, no explanation, no markdown fences.
- One SELECT statement (CTEs allowed). Never modify data.
- Use only the tables and columns in the schema. Use the JOINS given.
- Dates: today is the AS_OF_DATE given; use DATE 'YYYY-MM-DD' literals.
- String values are lowercase as described (e.g. loan_status = 'npa', payment_status = 'bounced').
- Return the columns the question asks for; for "how many" return a single count column.
"""


class LLMNotConfigured(RuntimeError):
    pass


def _strip(sql: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.*?)```", sql, re.S | re.I)
    return (m.group(1) if m else sql).strip()


def generate_sql(question: str, schema: str, timeout: float = 60.0) -> str:
    provider = os.getenv("LLM_PROVIDER", "groq").lower()
    user = f"SCHEMA:\n{schema}\n\nQUESTION: {question}\nSQL:"
    if provider == "groq":
        key = os.getenv("GROQ_API_KEY")
        if not key:
            raise LLMNotConfigured("GROQ_API_KEY not set")
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=timeout,
                       headers={"Authorization": f"Bearer {key}"},
                       json={"model": os.getenv("LLM_MODEL", "llama-3.3-70b-versatile"), "temperature": 0,
                             "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]})
        r.raise_for_status()
        return _strip(r.json()["choices"][0]["message"]["content"])
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise LLMNotConfigured("GEMINI_API_KEY not set")
        model = os.getenv("LLM_MODEL", "gemini-2.5-flash")
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                       timeout=timeout, headers={"x-goog-api-key": key},
                       json={"systemInstruction": {"parts": [{"text": SYSTEM}]},
                             "contents": [{"role": "user", "parts": [{"text": user}]}],
                             "generationConfig": {"temperature": 0}})
        r.raise_for_status()
        return _strip(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    if provider == "ollama":  # local model, no API key needed
        host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        r = httpx.post(f"{host}/api/chat", timeout=max(timeout, 180),
                       json={"model": os.getenv("LLM_MODEL", "qwen3:8b"), "stream": False, "think": False,
                             "options": {"temperature": 0},
                             "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]})
        r.raise_for_status()
        text = re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.S)
        return _strip(text)
    raise LLMNotConfigured(f"unknown LLM_PROVIDER {provider}")


def llm_configured() -> bool:
    p = os.getenv("LLM_PROVIDER", "groq").lower()
    return p == "ollama" or bool(os.getenv("GROQ_API_KEY") if p == "groq" else os.getenv("GEMINI_API_KEY") if p == "gemini" else None)
