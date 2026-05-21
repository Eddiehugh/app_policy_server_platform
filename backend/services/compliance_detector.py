from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

from services.llm_client import call_qwen_json
from services.prompt_loader import load_prompt, render_prompt
from services.text_store import build_context_snippet, load_text_from_payload


INTEGRITY_SYSTEM_PROMPT = load_prompt("compliance", "integrity_system")
READABILITY_SYSTEM_PROMPT = load_prompt("compliance", "readability_system")
AMBIGUITY_SYSTEM_PROMPT = load_prompt("compliance", "ambiguity_system")
FUZZY_WORDS = ["可能", "适当", "通常", "必要时", "视情况", "不排除", "若", "可", "等"]
INTEGRITY_RULES = [
    {"key": "保存期限", "suggest": "信息存储与保护章节", "severity": "高", "re": "保存|期限|留存|超期"},
    {"key": "第三方共享", "suggest": "共享、转让与公开披露章节", "severity": "高", "re": "第三方|共享|委托处理|接收方"},
    {"key": "用户权利", "suggest": "用户权利与行使方式章节", "severity": "中", "re": "访问|更正|删除|撤回|注销|权利"},
    {"key": "未成年人保护", "suggest": "未成年人保护章节", "severity": "中", "re": "未成年人|儿童|监护人"},
]


def _to_int(value: Any, default: int = 0) -> int:
    try:
        num = int(round(float(value)))
        return max(0, min(100, num))
    except (TypeError, ValueError):
        return default


def _normalize_integrity(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    integrity_raw = result.get("missing") or (result.get("integrity") or {}).get("missing") or []
    integrity_items: List[Dict[str, Any]] = []
    for item in integrity_raw:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", "")).strip()
        if key.lower() in {"xx", "xxx", "示例", "example"}:
            continue
        integrity_items.append({
            "key": key or "未命名要点",
            "suggest": str(item.get("suggest", "")).strip() or "相关章节",
            "severity": str(item.get("severity", "")).strip() or "中",
        })
    return integrity_items


def _normalize_readability(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    readability_raw = result.get("hard") or (result.get("readability") or {}).get("hard") or []
    hard_items: List[Dict[str, Any]] = []
    for item in readability_raw:
        if not isinstance(item, dict):
            continue
        hard_items.append({
            "path": str(item.get("path", "")).strip() or "未知位置",
            "score": _to_int(item.get("score"), 60),
            "start": max(0, int(item.get("start", 0) or 0)),
            "reason": str(item.get("reason", "")).strip() or "句式复杂",
            "suggest": str(item.get("suggest", "")).strip() or "建议拆分长句并明确主语、动作和条件",
        })
    return hard_items


def _normalize_ambiguity(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    ambiguity_raw = result.get("items") or (result.get("ambiguity") or {}).get("items") or []
    ambiguity_items: List[Dict[str, Any]] = []
    for item in ambiguity_raw:
        if not isinstance(item, dict):
            continue
        ambiguity_items.append({
            "type": str(item.get("type", "")).strip() or "模糊",
            "text": str(item.get("text", "")).strip() or "未命名表达",
            "path": str(item.get("path", "")).strip() or "未知位置",
            "start": max(0, int(item.get("start", 0) or 0)),
            "suggest": str(item.get("suggest", "")).strip() or "建议替换为可量化、可执行的明确表述",
        })
    return ambiguity_items


def _build_summary(
    missing: List[Dict[str, Any]],
    hard: List[Dict[str, Any]],
    ambiguity_items: List[Dict[str, Any]],
) -> Dict[str, int]:
    integrity_score = max(0, 100 - len(missing) * 20)
    if hard:
        readability_score = _to_int(sum(i["score"] for i in hard) / len(hard), 60)
    else:
        readability_score = 100
    ambiguity_score = max(0, 100 - len(ambiguity_items) * 2)
    return {
        "integrity": integrity_score,
        "readability": readability_score,
        "ambiguity": ambiguity_score,
    }


def _progress(
    callback: Optional[Callable[[Dict[str, Any]], None]],
    **payload: Any,
) -> None:
    if callback:
        callback(payload)


def _split_clauses(text: str) -> List[Dict[str, Any]]:
    lines = text.split("\n")
    chapter_re = r"^(第[一二三四五六七八九十百]+章|[一二三四五六七八九十]+、|Chapter\s+\d+|\d+\.)"
    clause_re = r"^((（[一二三四五六七八九十]+）)|(\d+\.\d+)|(-|\*|•)\s)"
    import re
    current = "未分章"
    clauses: List[Dict[str, Any]] = []
    offset = 0
    for line_raw in lines:
        line = line_raw.strip()
        if re.search(chapter_re, line):
            current = line
        elif re.search(clause_re, line):
            clauses.append({"path": current, "text": line, "start": offset})
        elif line and clauses:
            clauses[-1]["text"] = f'{clauses[-1]["text"]} {line}'
        offset += len(line_raw) + 1
    return clauses


def _split_policy_chunks(text: str, max_chars: int = 4500) -> List[Dict[str, Any]]:
    import re

    chapter_re = re.compile(r"^(第[一二三四五六七八九十百]+章|[一二三四五六七八九十]+、|Chapter\s+\d+|\d+\.)")
    chunks: List[Dict[str, Any]] = []
    current_label = "未分章"
    buffer: List[str] = []
    buffer_start = 0
    offset = 0

    def flush() -> None:
        nonlocal buffer, buffer_start
        chunk_text = "".join(buffer).strip()
        if chunk_text:
            chunks.append({
                "index": len(chunks) + 1,
                "label": current_label,
                "text": chunk_text,
                "start": buffer_start,
            })
        buffer = []

    for raw_line in text.splitlines(keepends=True):
        line = raw_line.strip()
        is_chapter = bool(line and chapter_re.search(line))
        if is_chapter:
            if buffer:
                flush()
            current_label = line[:80]
        if not buffer:
            buffer_start = offset
        buffer.append(raw_line)
        if sum(len(i) for i in buffer) >= max_chars:
            flush()
        offset += len(raw_line)
    flush()

    if not chunks and text.strip():
        chunks.append({"index": 1, "label": "全文", "text": text.strip(), "start": 0})
    return chunks


def _chunk_clauses(chunk: Dict[str, Any]) -> List[Dict[str, Any]]:
    clauses = _split_clauses(chunk["text"])
    if not clauses:
        clauses = [{"path": chunk["label"], "text": chunk["text"], "start": 0}]
    for clause in clauses:
        if clause.get("path") in {"未知位置", "未分章", ""}:
            clause["path"] = chunk["label"]
        clause["start"] = int(clause.get("start", 0) or 0) + int(chunk["start"])
    return clauses


def _apply_chunk_meta(items: List[Dict[str, Any]], chunk: Dict[str, Any]) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    chunk_start = int(chunk.get("start", 0) or 0)
    chunk_len = len(chunk.get("text", ""))
    for item in items:
        fixed = dict(item)
        if fixed.get("path") in {"未知位置", "未分章", "", None}:
            fixed["path"] = f'第{chunk["index"]}段 / {chunk["label"]}'
        start = int(fixed.get("start", 0) or 0)
        if start < chunk_len:
            fixed["start"] = chunk_start + start
        normalized.append(fixed)
    return normalized


def _heuristic_integrity(text: str) -> List[Dict[str, Any]]:
    import re
    missing: List[Dict[str, Any]] = []
    for rule in INTEGRITY_RULES:
        if not re.search(rule["re"], text):
            missing.append({"key": rule["key"], "suggest": rule["suggest"], "severity": rule["severity"]})
    return missing


def _heuristic_readability(clauses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    hard: List[Dict[str, Any]] = []
    for clause in clauses:
        text = clause["text"]
        sentences = [s for s in __import__("re").split(r"[。；;!?？]", text) if s]
        avg = sum(len(s) for s in sentences) / (len(sentences) or 1)
        score = max(0, int(round(100 - max(0, avg - 20))))
        if score < 60:
            hard.append({
                "path": clause["path"],
                "score": score,
                "start": clause["start"],
                "reason": "句式过长或结构复杂",
                "suggest": "建议拆分句子并明确主语、动作和条件",
            })
    return hard


def _heuristic_ambiguity(clauses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for clause in clauses:
        text = clause["text"]
        for word in FUZZY_WORDS:
            if word in text:
                items.append({
                    "type": "模糊",
                    "text": word,
                    "path": clause["path"],
                    "start": clause["start"],
                    "suggest": "建议替换为可量化、可执行的明确表述",
                })
    return items


def _detect_integrity(text: str) -> List[Dict[str, Any]]:
    snippet = build_context_snippet(text, max_chars=15000)
    try:
        integrity_user_prompt = render_prompt("compliance", "integrity_user", snippet=snippet)
        integrity_result = call_qwen_json(INTEGRITY_SYSTEM_PROMPT, integrity_user_prompt)
        missing = _normalize_integrity(integrity_result)
    except Exception:
        missing = []
    return missing or _heuristic_integrity(text)


def _detect_readability_chunk(chunk: Dict[str, Any]) -> List[Dict[str, Any]]:
    snippet = build_context_snippet(chunk["text"], max_chars=5000)
    try:
        readability_user_prompt = render_prompt("compliance", "readability_user", snippet=snippet)
        readability_result = call_qwen_json(READABILITY_SYSTEM_PROMPT, readability_user_prompt)
        hard = _normalize_readability(readability_result)
    except Exception:
        hard = []
    return _apply_chunk_meta(hard, chunk) or _heuristic_readability(_chunk_clauses(chunk))


def _detect_ambiguity_chunk(chunk: Dict[str, Any]) -> List[Dict[str, Any]]:
    snippet = build_context_snippet(chunk["text"], max_chars=5000)
    try:
        ambiguity_user_prompt = render_prompt("compliance", "ambiguity_user", snippet=snippet)
        ambiguity_result = call_qwen_json(AMBIGUITY_SYSTEM_PROMPT, ambiguity_user_prompt)
        ambiguity_items = _normalize_ambiguity(ambiguity_result)
    except Exception:
        ambiguity_items = []
    return _apply_chunk_meta(ambiguity_items, chunk) or _heuristic_ambiguity(_chunk_clauses(chunk))


def detect_compliance(payload: dict, progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None):
    text = load_text_from_payload(payload)
    if not text:
        raise RuntimeError("缺少可检测文本，请先上传文本或传入 raw_text")
    chunks = _split_policy_chunks(text)
    total_tasks = 1 + len(chunks) * 2
    completed_tasks = 0
    missing: List[Dict[str, Any]] = []
    hard: List[Dict[str, Any]] = []
    ambiguity_items: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    _progress(
        progress_callback,
        progress=3,
        stage=f"文本已拆分为 {len(chunks)} 段，正在启动 {total_tasks} 个检测子任务",
        current=0,
        total=total_tasks,
        chunks=len(chunks),
        text_length=len(text),
        issue_counts={"missing": 0, "hard": 0, "ambiguity": 0},
        errors=errors,
    )

    with ThreadPoolExecutor(max_workers=min(4, total_tasks)) as executor:
        future_map = {executor.submit(_detect_integrity, text): ("integrity", None)}
        for chunk in chunks:
            future_map[executor.submit(_detect_readability_chunk, chunk)] = ("readability", chunk)
            future_map[executor.submit(_detect_ambiguity_chunk, chunk)] = ("ambiguity", chunk)

        for future in as_completed(future_map):
            kind, chunk = future_map[future]
            failed = False
            try:
                items = future.result()
            except Exception as exc:
                failed = True
                errors.append({
                    "kind": kind,
                    "chunk": chunk.get("index") if chunk else None,
                    "message": str(exc)[:200],
                })
                if kind == "integrity":
                    items = _heuristic_integrity(text)
                elif kind == "readability":
                    items = _heuristic_readability(_chunk_clauses(chunk))
                else:
                    items = _heuristic_ambiguity(_chunk_clauses(chunk))
            completed_tasks += 1
            if kind == "integrity":
                missing = items
                stage = "完整性检测异常，已切换本地规则" if failed else "完整性检测完成"
            elif kind == "readability":
                hard.extend(items)
                stage = f'可读性检测异常：第{chunk["index"]}段，已切换本地规则' if failed else f'可读性检测完成：第{chunk["index"]}段'
            else:
                ambiguity_items.extend(items)
                stage = f'模糊性检测异常：第{chunk["index"]}段，已切换本地规则' if failed else f'模糊性检测完成：第{chunk["index"]}段'

            partial = {
                "summary": _build_summary(missing, hard, ambiguity_items),
                "integrity": {"missing": missing},
                "readability": {"hard": hard},
                "ambiguity": {"items": ambiguity_items},
                "meta": {"chunks": len(chunks), "text_length": len(text), "completed_tasks": completed_tasks, "total_tasks": total_tasks, "errors": errors},
            }
            _progress(
                progress_callback,
                progress=min(98, int(3 + completed_tasks / total_tasks * 94)),
                stage=stage,
                current=completed_tasks,
                total=total_tasks,
                chunks=len(chunks),
                text_length=len(text),
                issue_counts={"missing": len(missing), "hard": len(hard), "ambiguity": len(ambiguity_items)},
                errors=errors,
                partial_result=partial,
            )

    hard.sort(key=lambda item: int(item.get("start", 0) or 0))
    ambiguity_items.sort(key=lambda item: int(item.get("start", 0) or 0))
    return {
        "summary": _build_summary(missing, hard, ambiguity_items),
        "integrity": {"missing": missing},
        "readability": {"hard": hard},
        "ambiguity": {"items": ambiguity_items},
        "meta": {"chunks": len(chunks), "text_length": len(text), "completed_tasks": total_tasks, "total_tasks": total_tasks, "errors": errors},
    }
