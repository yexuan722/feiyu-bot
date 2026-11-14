# -*- coding: utf-8 -*-
"""每日鱼报：把昨天看了什么、回了什么，私信发到大号。

默认早上 9:05 发。走的是同一个私信接口（WBI 签名那套），
所以和大号最好保持互关，否则会被 21047 限制成「只能发 1 条」。
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

from .api import BiliClient, BiliError
from .logbook import log
from .store import Store


def _fmt_duration(seconds: int) -> str:
    seconds = int(seconds or 0)
    return f"{seconds // 60}:{seconds % 60:02d}"


def _yesterday() -> str:
    return (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


def build(store: Store, cfg: dict, day: str | None = None) -> str:
    day = day or _yesterday()
    logs = store.watch_logs(day)
    start = datetime.strptime(day, "%Y-%m-%d").timestamp()
    replies = [
        row for row in store.drafts_since(start, "watch")
        if (row.get("sent_at") or 0) < start + 86400
    ]
    spend = float(store.get_meta("spend_" + day, "0") or 0)

    lines = [f"🐟 鱼报 · {day}", ""]
    if not logs:
        lines.append("昨天一条视频都没看，本鱼在摸鱼……（｡•́︿•̀｡）")
    else:
        total_sub = sum(int(row["sub_chars"] or 0) for row in logs)
        lines.append(f"看了 {len(logs)} 条视频（字幕一共 {total_sub} 字）：")
        for index, row in enumerate(logs, 1):
            title = (row["title"] or "")[:28]
            lines.append(
                f"{index}. 《{title}》 {_fmt_duration(row['duration'])} · 回 {row['replies']} 条"
            )

    if replies:
        lines.append("")
        lines.append(f"回了 {len(replies)} 条评论：")
        for row in replies[:6]:
            quote = (row.get("trigger_text") or "").replace("\n", " ")[:18]
            body = (row.get("body") or "").replace("\n", " ")[:30]
            lines.append(f"· 「{quote}」→「{body}」")
        if len(replies) > 6:
            lines.append(f"· ……还有 {len(replies) - 6} 条")

    gh_raw = store.get_meta("github_top", "")
    if gh_raw:
        try:
            gh_items = json.loads(gh_raw)[:3]
        except json.JSONDecodeError:
            gh_items = []
        if gh_items:
            lines.append("")
            lines.append("GitHub 本月 AI 热榜（前三）：")
            for index, repo in enumerate(gh_items, 1):
                desc = (repo.get("desc") or "")[:24]
                lines.append(
                    f"{index}. {repo.get('name', '')} ★{repo.get('stars', 0)}"
                    + (f" — {desc}" if desc else "")
                )

    lines.append("")
    lines.append(f"昨天花了 {spend:.3f} 元（每日上限 {cfg.get('budget', {}).get('daily_cny', 1.0):.2f} 元）")
    lines.append("今天的推荐已经备好了，记得去看看哦 (๑•̀ㅂ•́)و✧")
    return "\n".join(lines)


def send(store: Store, client: BiliClient, cfg: dict, day: str | None = None,
         dry_run: bool = False) -> tuple[bool, str]:
    report_cfg = cfg.get("report", {})
    if not report_cfg.get("enabled", False):
        return False, "鱼报没开"
    target = str(report_cfg.get("to_uid") or "").strip()
    if not target:
        return False, "report.to_uid 没填（大号 UID）"

    text = build(store, cfg, day)
    if dry_run:
        return True, text
    try:
        client.send_dm(int(target), text)
    except BiliError as exc:
        return False, f"[{exc.code}] {exc.message}"
    store.set_meta("last_report_day", day or _yesterday())
    log(f"  · 鱼报已发到大号（{len(text)} 字）")
    return True, "已发送"


def due(store: Store, cfg: dict) -> bool:
    report_cfg = cfg.get("report", {})
    if not report_cfg.get("enabled", False):
        return False
    at = str(report_cfg.get("at") or "09:05")
    try:
        hour, minute = (int(part) for part in at.split(":", 1))
    except (ValueError, TypeError):
        hour, minute = 9, 5
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    if store.get_meta("last_report_day") in (today, _yesterday()):
        return False
    return (now.hour, now.minute) >= (hour, minute)
