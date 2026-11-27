# -*- coding: utf-8 -*-
"""配置加载：config.json + 环境变量覆盖。

优先级：环境变量 > config.json > 内置默认值。
敏感字段（Cookie / API Key）永远只在本地，不打印、不上传。
"""

from __future__ import annotations

import copy
import json
import os
import urllib.parse
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
EXAMPLE_PATH = ROOT / "config.example.json"

DEFAULTS: dict = {
    "bili": {
        "sessdata": "",
        "bili_jct": "",
        "buvid3": "",
        "dedeuserid": "",
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "timeout": 20,
    },
    "llm": {
        "base_url": "",
        "api_key": "",
        "model": "",
        "temperature": 0.9,
        "max_tokens": 400,
        "timeout": 60,
        # 原样塞进请求体的额外参数，比如 DeepSeek 关思考模式：
        # {"thinking": {"type": "disabled"}}
        "extra_body": {},
    },
    "mode": {
        # false = 半自动：生成后进审批队列，你在驾驶舱点一下才发
        # true  = 全自动：只回「@我 / 回复我」，带限速
        "auto_send": False,
        "poll_seconds": 180,
        # 真找不到目标评论时，允不允许退化成「发在视频下」的新评论
        "allow_top_level_reply": False,
        # 首次运行只处理这么多分钟内的消息，免得一上来把历史 @ 全回一遍
        "first_run_window_minutes": 120,
    },
    "limits": {
        "max_per_hour": 6,
        "max_per_day": 30,
        "min_gap_seconds": 60,
        "max_reply_chars": 80,
    },
    "dm": {
        # 扫描私信（不代表会自动回）
        "enabled": True,
        # 私信自动回：和评论区的 auto_send 分开控制
        "auto_reply": False,
        "poll_seconds": 300,
        "max_sessions_per_round": 6,
        "max_per_hour": 5,
        "min_gap_seconds": 30,
        "max_reply_chars": 120,
        # 空 = 谁都回；填了就只在白名单里回
        "allowed_uids": [],
        "blocked_uids": [],
    },
    "discover": {
        # daily = 每天到点跑一次；weekly = 每周某天跑一次；interval = 每 interval_minutes 跑一次
        "mode": "weekly",
        "daily_at": "09:00",
        # weekly_day: 0=周一 … 6=周日
        "weekly_day": 0,
        "weekly_at": "09:00",
        # 每次挑几条（weekly 模式下就是这一周的量）
        "daily_count": 12,
        "interval_minutes": 180,
        "min_score": 6,
        "min_duration_seconds": 60,
        "max_duration_seconds": 3600,
        "block_keywords": ["广告", "抽奖", "推广", "带货", "直播回放"],
        # 口味加权：weight ∈ [-3,3] × scale，总和封顶 ±tag_bonus_max
        "tag_weight_scale": 0.5,
        "tag_bonus_max": 1.5,
        # 随机抖动 ±randomness，保证每次推荐的组合不一样
        "randomness": 1.2,
        "tag_fetch_limit": 30,
    },
    "ai": {
        # 搜索用的关键词（B站 没有能直取的「人工智能」分区，只能靠这个词表）
        "search_keywords": ["deepseek", "大模型", "AI编程", "智能体", "agent", "harness", "AI工具"],
        "search_per_day": 6,
        "search_size": 20,
        # 每个词翻几页。一周一批的话，池子要挖深一点才凑得满
        "search_pages": 2,
        # totalrank 综合 / pubdate 最新 / click 最多播放
        "search_order": "totalrank",
        "ranking_rid": 188,
        "with_popular": True,
        "candidate_cap": 150,
        # 关键词表：命中任意一个就算 AI 相关；额外关键词/屏蔽词走这两个
        "extra_keywords": [],
        "exclude_keywords": ["抽奖", "带货", "返现", "优惠券"],
    },
    "github": {
        "enabled": True,
        # 近 N 天内创建、按总 star 排序（GitHub 拿不到「本周新增 star」）
        "window_days": 30,
        "top": 10,
        "refresh_hours": 24,
        "queries": ["ai", "llm", "agent", "mcp", "deepseek"],
    },
    "interests": [
        "AI 工具",
        "大模型",
        "DeepSeek",
        "智能体 / Agent",
        "编程与开发",
        "AI 教程",
    ],
    "notify": {
        "webhook_url": "",
        # json_text / telegram / bark / 钉钉 / 飞书 都能塞
        "webhook_type": "json_text",
        "chat_id": "",
        "dm_to_uid": "",
        "dm_enabled": False,
        "webhook_enabled": False,
    },
    "server": {"host": "127.0.0.1", "port": 8765},
    "flush": {
        # 自动模式下，发不完的草稿排队，由看门狗每轮补发几条
        "enabled": True,
        "max_age_minutes": 120,
        "per_round": 3,
    },
    "budget": {
        # 每天最多花多少（元）。按接口返回的 token 用量累加，花完就停手。
        "daily_cny": 1.0,
        "price_in_per_m": 2.0,
        "price_out_per_m": 8.0,
    },
    "watch": {
        "enabled": True,
        "per_day": 3,
        "max_duration_minutes": 30,
        "read_subtitle": True,
        "max_subtitle_chars": 6000,
        "comments_read": 20,
        "replies_min": 1,
        "replies_max": 3,
        "at": "14:00",
        "skip_keywords": ["抽奖", "广告", "代练", "私信我"],
        # 看完让模型判断「对 DSH/写代码有没有用」，有用就私信给大号
        "push_useful": True,
    },
    "report": {
        "enabled": True,
        # 大号 UID：每日鱼报私信发到这里（最好和这个号互关）
        "to_uid": "",
        "at": "09:05",
    },
    "watchdog": {
        # 多久检查一次（秒）。太短白耗电，太长死了没人管。
        "interval_seconds": 180,
    },
    "persona_file": "bbot/persona.md",
}

_ENV_MAP = {
    "FEIYU_SESSDATA": ("bili", "sessdata"),
    "FEIYU_BILI_JCT": ("bili", "bili_jct"),
    "FEIYU_BUID3": ("bili", "buvid3"),
    "FEIYU_UID": ("bili", "dedeuserid"),
    "FEIYU_API_KEY": ("llm", "api_key"),
    "FEIYU_BASE_URL": ("llm", "base_url"),
    "FEIYU_MODEL": ("llm", "model"),
    "FEIYU_AUTO_SEND": ("mode", "auto_send"),
    "FEIYU_PORT": ("server", "port"),
}


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _coerce(value: str):
    low = value.strip().lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    if low.isdigit():
        return int(low)
    return value


def load_config(path: Path | str | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    target = Path(path) if path else CONFIG_PATH
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"config.json 不是合法 JSON：{exc}") from exc
        cfg = _deep_merge(cfg, raw)
    for env_key, (section, field) in _ENV_MAP.items():
        if os.environ.get(env_key):
            cfg.setdefault(section, {})[field] = _coerce(os.environ[env_key])
    return cfg


def save_config(cfg: dict, path: Path | str | None = None) -> None:
    target = Path(path) if path else CONFIG_PATH
    target.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def masked(value: str, keep: int = 4) -> str:
    """日志里只露头尾，别把 Cookie 泄到终端/截图里。"""
    value = (value or "").strip()
    if not value:
        return "(空)"
    if len(value) <= keep * 2:
        return value[:2] + "*" * max(1, len(value) - 2)
    return f"{value[:keep]}…{value[-keep:]}（{len(value)} 字符）"


def cookie_expiry(sessdata: str) -> datetime | None:
    """SESSDATA 的明文是 `随机串,过期时间戳,签名`，第二个字段就是到期时间。

    解析不出来就返回 None——B站 哪天换格式了也不至于崩。
    """
    raw = urllib.parse.unquote((sessdata or "").strip())
    parts = raw.split(",")
    if len(parts) >= 2 and parts[1].isdigit():
        try:
            return datetime.fromtimestamp(int(parts[1]))
        except (ValueError, OSError, OverflowError):
            return None
    return None


def status(cfg: dict) -> dict:
    llm = cfg.get("llm", {})
    bili = cfg.get("bili", {})
    expiry = cookie_expiry(bili.get("sessdata", ""))
    days_left = None
    expires_at = ""
    if expiry:
        expires_at = expiry.strftime("%Y-%m-%d")
        days_left = int((expiry - datetime.now()).total_seconds() // 86400)
    return {
        "cookie_ready": bool(bili.get("sessdata") and bili.get("bili_jct")),
        "cookie_hint": masked(bili.get("sessdata", "")),
        "cookie_days_left": days_left,
        "cookie_expires_at": expires_at,
        "uid": bili.get("dedeuserid") or "",
        "model_ready": bool(llm.get("base_url") and llm.get("model")),
        "model": llm.get("model") or "",
        "base_url": llm.get("base_url") or "",
        "auto_send": bool(cfg.get("mode", {}).get("auto_send")),
        "dm_enabled": bool(cfg.get("notify", {}).get("dm_enabled")),
        "webhook_enabled": bool(cfg.get("notify", {}).get("webhook_enabled")),
        "interests": cfg.get("interests", []),
    }
