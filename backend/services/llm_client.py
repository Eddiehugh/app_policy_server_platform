import json
import os
from typing import Any, Dict

from openai import OpenAI


BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL_NAME = "qwen-plus"
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "45"))


def _build_client() -> OpenAI:
    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DASHSCOPE_API_KEY 未配置")
    return OpenAI(api_key=api_key, base_url=BASE_URL, timeout=LLM_TIMEOUT_SECONDS, max_retries=0)


def call_qwen_json(system_prompt: str, user_prompt: str) -> Dict[str, Any]:
    client = _build_client()
    completion = client.chat.completions.create(
        model=MODEL_NAME,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    content = completion.choices[0].message.content if completion.choices else ""
    if not content:
        raise RuntimeError("模型未返回内容")
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.replace("json", "", 1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"模型返回非JSON: {content}") from exc
