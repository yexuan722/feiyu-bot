# -*- coding: utf-8 -*-
"""判断一条 B站 视频是不是「AI 相关」。

B站 没有能直取的「人工智能」分区，热门里只给到 科学科普 / 数码 / 社科 这种大区，
所以只能靠关键词。中文关键词直接子串匹配；英文关键词按词边界匹配——
不然 `ai` 会把 `chair`、`detail`、`train` 全命中。
"""

from __future__ import annotations

import re

# 命中任意一个就算 AI 相关
DEFAULT_KEYWORDS = [
    # 模型 / 厂商
    "deepseek", "chatgpt", "gpt", "claude", "gemini", "qwen", "通义", "kimi", "豆包",
    "文心", "智谱", "glm", "ollama", "llama", "mistral", "sora", "midjourney",
    "stable diffusion", "comfyui", "diffusion", "ai", "aigc", "人工智能",
    # 工程 / 形态
    "大模型", "大语言模型", "llm", "agent", "智能体", "mcp", "harness", "dsh",
    "skill", "skills", "插件", "prompt", "提示词", "rag", "微调", "fine-tune",
    "embedding", "token", "上下文", "推理模型", "cursor", "copilot", "codex",
    "claude code", "vibe coding", "ai编程", "ai 编程", "本地部署", "模型部署",
    "自动化", "工作流", "多模态", "语音识别", "文生图", "文生视频",
]

# 标题里带这些的直接排除（广告 / 抽奖 / 带货）
DEFAULT_BLOCK = ["抽奖", "广告", "带货", "推广", "返现", "优惠券"]

_ASCII_TOKEN = re.compile(r"^[a-z0-9][a-z0-9 .+\-_/]*$")


def _has_ascii(text: str, keyword: str) -> bool:
    # 词边界：前后不能是字母或数字
    pattern = r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])"
    return re.search(pattern, text) is not None


def hit(text: str, keyword: str) -> bool:
    text = (text or "").lower()
    keyword = (keyword or "").lower().strip()
    if not text or not keyword:
        return False
    if _ASCII_TOKEN.match(keyword) and keyword.isascii():
        return _has_ascii(text, keyword)
    return keyword in text


def keywords(cfg: dict | None) -> list[str]:
    ai_cfg = (cfg or {}).get("ai", {})
    extra = [str(item) for item in ai_cfg.get("extra_keywords", []) if str(item).strip()]
    block = {str(item).lower() for item in ai_cfg.get("exclude_keywords", []) if str(item).strip()}
    base = ai_cfg.get("keywords")
    pool = [str(item) for item in base] if isinstance(base, list) and base else DEFAULT_KEYWORDS
    out = []
    for word in [*pool, *extra]:
        if word.strip() and word.lower() not in block:
            out.append(word)
    return out


def _text_of(video: dict) -> str:
    parts = [
        video.get("title") or "",
        video.get("desc") or video.get("description") or "",
        video.get("tname") or "",
        " ".join(str(tag) for tag in (video.get("tags") or [])),
    ]
    return " ".join(parts)


def matched(video: dict, cfg: dict | None = None) -> list[str]:
    """返回命中的关键词列表（空列表 = 不相关）。"""
    text = _text_of(video)
    return [word for word in keywords(cfg) if hit(text, word)]


def is_ai(video: dict, cfg: dict | None = None) -> bool:
    block = (cfg or {}).get("ai", {}).get("exclude_keywords") or DEFAULT_BLOCK
    title = (video.get("title") or "").lower()
    if any(str(word).lower() in title for word in block if str(word).strip()):
        return False
    return bool(matched(video, cfg))
