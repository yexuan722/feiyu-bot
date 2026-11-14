# -*- coding: utf-8 -*-
"""GitHub 本月 AI 热榜。

⚠️ 说清楚近似在哪：GitHub 的搜索 API **拿不到「这周新增了多少 star」**，
只有仓库的总 star。所以「本月最多 star」在这里指的是
**创建时间落在最近 N 天内、按总 star 排序**——老仓库这月涨了多少，查不到。

没配 token 的话匿名搜索限速 10 次/分钟，5 条查询够用；配了 GITHUB_TOKEN 更稳。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from .logbook import log

API = "https://api.github.com/search/repositories"
DEFAULT_QUERIES = ["ai", "llm", "agent", "mcp", "deepseek"]


def _request(url: str, timeout: float = 25) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "feiyu-bot",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _search(query: str, days: int, per_page: int = 30) -> list[dict]:
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    q = f"{query} created:>={since}"
    url = (
        f"{API}?q={urllib.parse.quote(q)}&sort=stars&order=desc"
        f"&per_page={per_page}"
    )
    data = _request(url)
    out = []
    for item in (data.get("items") or []):
        out.append(
            {
                "name": item.get("full_name") or "",
                "url": item.get("html_url") or "",
                "stars": int(item.get("stargazers_count") or 0),
                "desc": (item.get("description") or "")[:160],
                "lang": item.get("language") or "",
                "created": (item.get("created_at") or "")[:10],
                "topics": (item.get("topics") or [])[:5],
            }
        )
    return out


def fetch(cfg: dict) -> list[dict]:
    """拉一轮，去重后按 star 排序。"""
    gh = cfg.get("github", {})
    days = int(gh.get("window_days", 30))
    queries = [str(q) for q in (gh.get("queries") or DEFAULT_QUERIES)]
    top = int(gh.get("top", 10))

    merged: dict[str, dict] = {}
    for query in queries:
        try:
            rows = _search(query, days)
        except urllib.error.HTTPError as exc:
            log(f"  ! GitHub「{query}」HTTP {exc.code}")
            continue
        except (urllib.error.URLError, json.JSONDecodeError) as exc:
            log(f"  ! GitHub「{query}」失败：{exc}")
            continue
        for row in rows:
            if not row["name"]:
                continue
            current = merged.get(row["name"])
            if current is None or row["stars"] > current["stars"]:
                merged[row["name"]] = row

    ranked = sorted(merged.values(), key=lambda item: item["stars"], reverse=True)
    return ranked[:top]


def get_top(store, cfg: dict, force: bool = False) -> dict:
    """带缓存：默认 24 小时刷一次，当天内直接用库里的。"""
    gh = cfg.get("github", {})
    if not gh.get("enabled", True):
        return {"items": [], "updated": 0, "window_days": 0, "cached": True}

    refresh_hours = float(gh.get("refresh_hours", 24))
    updated = float(store.get_meta("github_at", "0") or 0)
    raw = store.get_meta("github_top", "")

    fresh_enough = updated and (time.time() - updated) < refresh_hours * 3600
    if raw and fresh_enough and not force:
        try:
            return {"items": json.loads(raw), "updated": updated,
                    "window_days": int(gh.get("window_days", 30)), "cached": True}
        except json.JSONDecodeError:
            pass

    items = fetch(cfg)
    if not items and raw:
        # 这轮没拉到（限流/断网），先用旧的顶上
        try:
            return {"items": json.loads(raw), "updated": updated,
                    "window_days": int(gh.get("window_days", 30)), "cached": True}
        except json.JSONDecodeError:
            pass
    if items:
        store.set_meta("github_top", json.dumps(items, ensure_ascii=False))
        store.set_meta("github_at", str(int(time.time())))
        updated = time.time()
        log(f"  · GitHub 热榜更新：{len(items)} 个仓库")
    return {"items": items, "updated": updated,
            "window_days": int(gh.get("window_days", 30)), "cached": False}
