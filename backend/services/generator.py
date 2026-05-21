from services.llm_client import call_qwen_json
from services.prompt_loader import load_prompt, render_prompt
from services.text_store import build_context_snippet, load_text_from_payload


COMPLETE_SYSTEM_PROMPT = load_prompt("generation", "complete_system")
DESCRIBE_SYSTEM_PROMPT = load_prompt("generation", "describe_system")


KEY_MAP = {
    "retention": "保存期限",
    "third_party": "第三方共享",
    "minor": "未成年人保护",
    "rights": "用户权利",
}


def generate_clause(payload: dict):
    mode = str(payload.get("mode") or "complete").strip()
    key = str(payload.get("key") or "").strip()
    context = str(payload.get("context") or "").strip()
    description = str(payload.get("description") or "").strip()
    target_text = str(payload.get("target") or "").strip()
    current_text = str(payload.get("current_text") or "").strip()
    text = load_text_from_payload(payload)
    snippet = build_context_snippet(text, max_chars=8000)
    target = target_text or KEY_MAP.get(key, "隐私政策补充条款")
    if mode == "describe":
        user_prompt = render_prompt(
            "generation",
            "describe_user",
            target=target,
            description=description or "未提供",
            context=context or "未提供",
            snippet=snippet or "未提供",
        )
        result = call_qwen_json(DESCRIBE_SYSTEM_PROMPT, user_prompt)
    else:
        user_prompt = render_prompt(
            "generation",
            "complete_user",
            target=target,
            context=context or "未提供",
            current_text=current_text or "未提供",
            snippet=snippet or "未提供",
        )
        result = call_qwen_json(COMPLETE_SYSTEM_PROMPT, user_prompt)
    draft = str((result or {}).get("draft") or "").strip()
    if not draft:
        raise RuntimeError("模型未返回 draft")
    return draft
