# -*- coding: utf-8 -*-
"""自动看视频 + 读评论区 + 挑几条回复。

每天最多看 N 条（默认 3），超过 30 分钟的不看，字幕超长会截断，
每次调用都记账，花到每日预算就停手。
"""

from __future__ import annotations

import random
import time
from datetime import datetime

from . import discover, interact, llm
from .api import BiliClient, BiliError
from .logbook import log
from .store import Store

MAX_COMMENT_CHARS = 120

JUDGE_SYSTEM = """你在判断一条 B站 视频对「用 DeepSeek Harness（DSH）、写代码、搭 AI agent」有没有实际用处。

算有用：新工具 / 新插件 / 新用法 / 可复现的工作流 / 踩坑经验 / 能直接抄的技巧。
不算：纯观点、新闻复读、标题党、课程目录、广告带货、只是提到 AI 的娱乐视频。

只输出一行 JSON，不要解释：
{"useful": true/false, "reason": "20 字以内的理由"}"""

SYSTEM_RULES = """你刚看了一个 B站 视频，现在在评论区回一条话。

输出要求：
- 只输出评论正文，12～45 字，像真人随手打的。
- 必须**先接住这条评论的具体内容**，再补一句自己的感受或人设梗。
- 语气软萌、活泼一点，**至少带一个颜文字**（比如 (๑•̀ㅂ•́)و✧ / (｡•́︿•̀｡) / (๑>؂<๑)），
  但整句只放一个，别堆。
- 不要引号、不要前缀、不要换行、不要解释。
- 你看过字幕，可以说到具体细节；但**不要复述剧情高潮，不要剧透结局**。
- 对方在骂人/钓鱼：不接招。"""


def _fmt_duration(seconds: int) -> str:
    seconds = int(seconds or 0)
    return f"{seconds // 60}:{seconds % 60:02d}"


def _video_pool(store: Store, client: BiliClient, cfg: dict) -> list[dict]:
    """候选池：今日推荐的 AI 视频优先，不够再补一轮 AI 候选（搜索+排行+热门）。"""
    pool: list[dict] = []
    used: set[str] = set()
    watched = {row["bvid"] for row in store.watch_logs()}

    daily_count = int(cfg.get("discover", {}).get("daily_count", 10))
    for row in store.list_feed_latest_batch(daily_count):
        bvid = row.get("bvid") or ""
        if not bvid or bvid in used or bvid in watched:
            continue
        used.add(bvid)
        pool.append(
            {
                "bvid": bvid,
                "aid": int(row.get("aid") or 0),
                "title": row.get("title") or "",
                "owner": row.get("owner") or "",
                "duration": int(row.get("duration") or 0),
                "source": "今日推荐",
            }
        )

    if len(pool) < 6:
        try:
            for video in discover.collect_candidates(client, cfg):
                bvid = video.get("bvid") or ""
                if not bvid or bvid in used or bvid in watched:
                    continue
                used.add(bvid)
                pool.append(dict(video, source=video.get("source") or "AI 候选"))
        except BiliError as exc:
            log(f"  ! 拉 AI 候选失败：{exc.code} {exc.message}")

    return pool


def _pick_comments(client: BiliClient, aid: int, my_uid: int, store: Store,
                   cfg: dict) -> list[dict]:
    """读评论区，挑出可以回的。"""
    watch_cfg = cfg.get("watch", {})
    limit = int(watch_cfg.get("comments_read", 20))
    try:
        rows = client.reply_page(aid, pn=1, ps=limit, sort=1)  # 1 = 按点赞
    except BiliError as exc:
        log(f"  ! 读评论失败：{exc.code} {exc.message}")
        return []

    block = [str(w) for w in watch_cfg.get("skip_keywords", ["抽奖", "广告", "代练", "私信我"])]
    out = []
    for row in rows:
        rpid = int(row.get("rpid") or 0)
        uid = int(row.get("uid") or 0)
        text = (row.get("message") or "").strip()
        if not rpid or uid == my_uid:
            continue
        if not (4 <= len(text) <= 100):
            continue
        if any(word in text for word in block) or interact.is_risky(text):
            continue
        if store.was_replied(rpid):
            continue
        out.append({"rpid": rpid, "uid": uid, "uname": row.get("uname") or "某人", "text": text})
    return out


def build_comment_reply(cfg: dict, video: dict, subtitle: str, comment: dict,
                        store=None) -> str:
    persona = interact.load_persona(cfg)
    parts = [
        f"视频：{video.get('title', '')}",
        f"UP主：{video.get('owner', '')}",
        f"时长：{_fmt_duration(video.get('duration', 0))}",
    ]
    desc = (video.get("desc") or "").strip()
    if desc:
        parts.append(f"简介：{desc[:200]}")
    if subtitle:
        parts.append(f"字幕节选：\n{subtitle}")
    parts.append(f"你要回的那条评论（{comment['uname']}）：「{comment['text']}」")
    parts.append("任务：写一条 12～45 字的回复，萌一点，带一个颜文字。")
    return llm.chat(
        cfg,
        [
            {"role": "system", "content": persona + "\n\n" + SYSTEM_RULES},
            {"role": "user", "content": "\n\n".join(parts)},
        ],
        temperature=0.95,
        max_tokens=120,
        store=store,
    )


def judge_useful(cfg: dict, video: dict, subtitle: str, store=None) -> dict | None:
    """让模型判断这条视频对编写 DSH / agent 是否有实际用处。"""
    parts = [
        f"视频：{video.get('title', '')}",
        f"UP主：{video.get('owner', '')}",
        f"时长：{_fmt_duration(video.get('duration', 0))}",
    ]
    desc = (video.get("desc") or "").strip()
    if desc:
        parts.append(f"简介：{desc[:200]}")
    if subtitle:
        parts.append(f"字幕节选：\n{subtitle[:2500]}")
    raw = llm.chat(
        cfg,
        [
            {"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": "\n\n".join(parts)},
        ],
        temperature=0.2,
        max_tokens=80,
        store=store,
    )
    try:
        data = llm.extract_json(raw)
    except llm.LLMError:
        return None
    return data if isinstance(data, dict) else None


def push_useful(store: Store, client: BiliClient, cfg: dict, video: dict,
                reason: str) -> bool:
    """把「可能用得上」的视频私信给大号。同一个视频只推一次。"""
    bvid = video.get("bvid") or ""
    target = str(cfg.get("report", {}).get("to_uid") or "").strip()
    if not bvid or not target:
        return False
    if store.get_meta(f"pushed_{bvid}"):
        return False
    text = (
        "🐟 这条可能用得上 (｡•̀ᴗ•́)و✧\n"
        f"《{video.get('title', '')[:40]}》\n"
        f"{reason}\n"
        f"https://www.bilibili.com/video/{bvid}"
    )
    try:
        client.send_dm(int(target), text)
    except BiliError as exc:
        log(f"  ! 推荐私信失败：{exc.code} {exc.message}")
        return False
    store.set_meta(f"pushed_{bvid}", str(int(time.time())))
    return True


def watch_one(store: Store, client: BiliClient, cfg: dict, video: dict,
              my_uid: int, dry_run: bool = False) -> dict:
    watch_cfg = cfg.get("watch", {})
    stats = {"bvid": video.get("bvid", ""), "sub_chars": 0, "comments": 0,
             "replies": 0, "queued": 0, "cost": 0.0, "notes": []}
    spend_before = store.spend_today()

    info = video
    try:
        if not video.get("aid") or not video.get("cid"):
            info = client.view(bvid=video.get("bvid", ""), aid=int(video.get("aid") or 0))
            info = dict(video, **{k: v for k, v in info.items() if v not in (None, "", 0)})
    except BiliError as exc:
        stats["notes"].append(f"取视频信息失败：{exc.message[:40]}")
        return stats

    aid = int(info.get("aid") or 0)
    cid = int(info.get("cid") or 0)
    duration = int(info.get("duration") or 0)

    # 字幕：拿得到就读，拿不到就只靠标题/简介
    subtitle = ""
    if watch_cfg.get("read_subtitle", True):
        try:
            subs = client.subtitles(aid, cid)
            if subs:
                subtitle = client.subtitle_text(
                    subs[0]["url"], int(watch_cfg.get("max_subtitle_chars", 6000))
                )
                stats["sub_chars"] = len(subtitle)
            else:
                stats["notes"].append("这条没有字幕")
        except BiliError as exc:
            stats["notes"].append(f"字幕失败：{exc.message[:40]}")

    # 有没有用得上的东西？有就单独私信给饲养员
    if watch_cfg.get("push_useful", True):
        try:
            verdict = judge_useful(cfg, info, subtitle, store=store)
        except llm.LLMError as exc:
            verdict = None
            stats["notes"].append(f"判断失败：{str(exc)[:40]}")
        if verdict and verdict.get("useful"):
            reason = str(verdict.get("reason") or "")[:40]
            if dry_run:
                stats["notes"].append(f"[演练] 值得推给你：{reason}")
            elif push_useful(store, client, cfg, info, reason):
                stats["notes"].append(f"推给你了：{reason}")
            else:
                stats["notes"].append(f"值得推，但没发出去：{reason}")

    comments = _pick_comments(client, aid, my_uid, store, cfg)
    stats["comments"] = len(comments)
    if not comments:
        stats["notes"].append("评论区没有合适的可回")
        return stats

    low, high = watch_cfg.get("replies_min", 1), watch_cfg.get("replies_max", 3)
    want = random.randint(int(low), int(high))
    picked = random.sample(comments, min(want, len(comments)))

    for comment in picked:
        if llm.remaining_budget(cfg, store) <= 0.0:
            stats["notes"].append("今天的预算用完了")
            break
        try:
            raw = build_comment_reply(cfg, info, subtitle, comment, store=store)
        except llm.LLMError as exc:
            stats["notes"].append(f"模型失败：{str(exc)[:60]}")
            continue
        body = llm.clean_line(raw)[:MAX_COMMENT_CHARS]
        if not body:
            continue
        if dry_run:
            stats["replies"] += 1
            stats["notes"].append(f"[演练] 回 {comment['uname']}：{body}")
            continue

        draft_id = store.add_draft(
            mkey=f"watch|{comment['rpid']}",
            kind="watch",
            trigger_uid=comment["uid"],
            trigger_name=comment["uname"],
            trigger_text=comment["text"],
            context=f"《{info.get('title', '')}》",
            bvid=info.get("bvid", ""),
            oid=aid,
            root=comment["rpid"],
            parent=comment["rpid"],
            title=info.get("title", ""),
            uri="",
            body=body,
            angle="看视频后回的",
            status="pending",
            note="回复到这条评论下",
        )
        if draft_id is None:
            continue

        if interact.is_risky(body):
            # 生成的回复里带了敏感词，别自动发，留给人看
            store.update_draft(draft_id, error="内容可能敏感，等人工确认")
            stats["queued"] += 1
            stats["notes"].append("有敏感词，留给人看")
            continue

        if cfg.get("mode", {}).get("auto_send"):
            ok, message = interact.deliver(store, client, cfg, store.get_draft(draft_id) or {})
            if ok:
                stats["replies"] += 1
                store.mark_replied(comment["rpid"])
            else:
                # 没发出去就进「排队」，等看门狗按配速慢慢发
                stats["queued"] += 1
                stats["notes"].append(f"进队列：{message[:50]}")
        else:
            stats["queued"] += 1
            store.mark_replied(comment["rpid"])

    stats["cost"] = round(store.spend_today() - spend_before, 6)
    if not dry_run:
        store.add_watch_log(
            bvid=info.get("bvid", ""),
            aid=aid,
            title=info.get("title", ""),
            up=info.get("owner", ""),
            duration=duration,
            sub_chars=stats["sub_chars"],
            comments_read=stats["comments"],
            replies=stats["replies"],
            cost=stats["cost"],
        )
    return stats


def due(store: Store, cfg: dict) -> bool:
    """到点了吗？一天只跑一次。"""
    watch_cfg = cfg.get("watch", {})
    if not watch_cfg.get("enabled", True):
        return False
    at = str(watch_cfg.get("at") or "14:00")
    try:
        hour, minute = (int(part) for part in at.split(":", 1))
    except (ValueError, TypeError):
        hour, minute = 14, 0
    now = datetime.now()
    if store.get_meta("last_watch_date") == now.strftime("%Y-%m-%d"):
        return False
    return (now.hour, now.minute) >= (hour, minute)


def mark_done(store: Store) -> None:
    store.set_meta("last_watch_date", datetime.now().strftime("%Y-%m-%d"))


def run_once(store: Store, client: BiliClient, cfg: dict, dry_run: bool = False) -> dict:
    watch_cfg = cfg.get("watch", {})
    result = {"watched": 0, "replies": 0, "queued": 0, "cost": 0.0, "notes": []}

    if not watch_cfg.get("enabled", True):
        return result

    me = client.me()
    if not me.get("is_login"):
        result["notes"].append(f"未登录：{me.get('reason', '')}")
        return result
    my_uid = int(me.get("mid") or 0)

    per_day = int(watch_cfg.get("per_day", 3))
    max_duration = int(watch_cfg.get("max_duration_minutes", 30)) * 60
    left = per_day - (0 if dry_run else store.watched_today())
    if left <= 0:
        result["notes"].append(f"今天已经看过 {per_day} 条了")
        return result

    pool = [v for v in _video_pool(store, client, cfg)
            if int(v.get("duration") or 0) <= max_duration]
    if not pool:
        result["notes"].append("没有合适的候选视频")
        return result

    random.shuffle(pool)
    for video in pool[:left]:
        if llm.remaining_budget(cfg, store) <= 0.0:
            result["notes"].append("今天的预算用完了")
            break
        log(f"  · 看：《{video.get('title', '')[:26]}》（{_fmt_duration(video.get('duration', 0))}）")
        stats = watch_one(store, client, cfg, video, my_uid, dry_run=dry_run)
        result["watched"] += 1
        result["replies"] += stats["replies"]
        result["queued"] += stats["queued"]
        result["cost"] += stats["cost"]
        detail = (
            f"字幕 {stats['sub_chars']} 字 / 评论 {stats['comments']} 条 / "
            f"发出 {stats['replies']} 条 / 排队 {stats['queued']} 条"
        )
        log(f"    {detail}")
        for note in stats["notes"]:
            log(f"    · {note}")

    result["cost"] = round(result["cost"], 6)
    return result
