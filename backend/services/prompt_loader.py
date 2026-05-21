from functools import lru_cache
from pathlib import Path


PROMPT_ROOT = Path(__file__).resolve().parent.parent / "prompts"


@lru_cache(maxsize=64)
def load_prompt(feature: str, name: str) -> str:
    path = PROMPT_ROOT / feature / f"{name}.txt"
    if not path.exists():
        raise RuntimeError(f"Prompt 文件不存在: {path}")
    return path.read_text(encoding="utf-8").strip()


def render_prompt(feature: str, name: str, **kwargs) -> str:
    template = load_prompt(feature, name)
    return template.format(**kwargs)
