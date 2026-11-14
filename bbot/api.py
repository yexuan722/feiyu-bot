# -*- coding: utf-8 -*-
"""B站 网页接口客户端（零依赖，只用标准库）。

⚠️ 重要：这里调的都是 B站 App/网页 自用的内部接口，没有公开文档、随时会变，
而且用脚本调它们本身就违反《哔哩哔哩用户协议》。用之前先想清楚：这个号封了
你心疼不心疼。代码里所有写操作（发评论 / 发私信）都默认关着，由配置决定。
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import wbi

API = "https://api.bilibili.com"
VC_API = "https://api.vc.bilibili.com"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_AID_RE = re.compile(r"(?:video|av)/(\d+)")


class BiliError(RuntimeError):
    """B站 返回了非 0 的 code。"""

    def __init__(self, code: int, message: str, url: str = "", data=None):
        self.code = code
        self.message = message
        self.url = url
        self.data = data
        super().__init__(f"[{code}] {message}")

    @property
    def is_login_error(self) -> bool:
        return self.code in (-101, -400, -403, 61000)


def _as_text(value) -> str:
    """评论内容在接口里有时是字符串，有时是 {"message": "..."}，统一成文字。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("message", "content", "text", "comment"):
            if isinstance(value.get(key), str):
                return value[key]
        return json.dumps(value, ensure_ascii=False)[:500]
    if isinstance(value, list):
        return " ".join(_as_text(v) for v in value)
    return str(value)


def _first(data: dict, *names, default=None):
    """按优先级取第一个有意义的字段（0 / 空串都算没有）。"""
    if not isinstance(data, dict):
        return default
    for name in names:
        if name in data:
            value = data[name]
            if value not in (None, "", 0, "0", [], {}):
                return value
    return default


class BiliClient:
    def __init__(self, cfg: dict):
        bili = cfg.get("bili", {})
        self.cfg = cfg
        self.sessdata = (bili.get("sessdata") or "").strip()
        self.jct = (bili.get("bili_jct") or "").strip()
        self.buvid3 = (bili.get("buvid3") or "").strip()
        self.uid = str(bili.get("dedeuserid") or "").strip()
        self.ua = (bili.get("user_agent") or DEFAULT_UA).strip()
        self.timeout = float(bili.get("timeout") or 20)
        self._wbi_keys: tuple[str, str] | None = None
        self._wbi_at = 0.0
        self._me: dict | None = None
        # 最近一次成功拿到 B站 响应的时刻，用来判断「进程活着但网断了」
        self.last_ok = 0.0

    # ---------------------------------------------------------------- 底层

    def _cookie(self) -> str:
        parts = []
        if self.sessdata:
            parts.append(f"SESSDATA={self.sessdata}")
        if self.jct:
            parts.append(f"bili_jct={self.jct}")
        if self.buvid3:
            parts.append(f"buvid3={self.buvid3}")
        if self.uid:
            parts.append(f"DedeUserID={self.uid}")
        parts.append("buvid_fp=unknown")
        return "; ".join(parts)

    def _headers(self, referer: str = "https://www.bilibili.com/") -> dict:
        return {
            "User-Agent": self.ua,
            "Referer": referer,
            "Origin": "https://www.bilibili.com",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Cookie": self._cookie(),
        }

    def _wbi(self, force: bool = False) -> tuple[str, str]:
        if self._wbi_keys and not force and time.time() - self._wbi_at < 600:
            return self._wbi_keys
        data = self._request(f"{API}/x/web-interface/nav", referer="https://www.bilibili.com/")
        img = ((data or {}).get("wbi_img") or {}).get("img_url") or ""
        sub = ((data or {}).get("wbi_img") or {}).get("sub_url") or ""
        if not img or not sub:
            raise BiliError(-1, "拿不到 wbi key（nav 接口返回异常）")
        self._wbi_keys = wbi.keys_from_urls(img, sub)
        self._wbi_at = time.time()
        return self._wbi_keys

    def _request(
        self,
        url: str,
        params: dict | None = None,
        form: dict | None = None,
        use_wbi: bool = False,
        referer: str = "https://www.bilibili.com/",
        timeout: float | None = None,
    ):
        params = dict(params or {})
        if use_wbi:
            img, sub = self._wbi()
            params = wbi.sign(params, img, sub)

        # 私信发送这类接口「URL 带签名参数 + 正文带表单」，两边都要
        full = url
        if params:
            full = f"{url}?{urllib.parse.urlencode(params)}"

        if form is not None:
            body = urllib.parse.urlencode(form).encode("utf-8")
            headers = self._headers(referer)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            req = urllib.request.Request(full, data=body, headers=headers, method="POST")
        else:
            req = urllib.request.Request(full, headers=self._headers(referer), method="GET")

        # 网络类错误重试两次：机器刚从睡眠醒来、WiFi 还在连的时候，
        # 第一次 getaddrinfo 经常直接失败，但一两秒后就好了。
        raw = ""
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
                raise BiliError(exc.code, f"HTTP {exc.code} {detail}", url) from exc
            except urllib.error.URLError as exc:
                if attempt < 2:
                    time.sleep(1.0 + attempt)
                    continue
                raise BiliError(-1, f"网络不通：{exc.reason}", url) from exc
            except (TimeoutError, OSError) as exc:
                # 读超时有时不包成 URLError，直接是 socket.timeout
                if attempt < 2:
                    time.sleep(1.0 + attempt)
                    continue
                raise BiliError(-1, f"网络超时：{exc}", url) from exc

        self.last_ok = time.time()

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise BiliError(-1, f"返回不是 JSON：{raw[:200]}", url) from exc

        code = payload.get("code")
        if code != 0:
            raise BiliError(int(code or -1), str(payload.get("message") or "未知错误"), url, payload)
        return payload.get("data")

    # ---------------------------------------------------------------- 登录态

    def me(self, refresh: bool = False) -> dict:
        if self._me and not refresh:
            return self._me
        if not self.sessdata:
            self._me = {"is_login": False, "reason": "没配 SESSDATA"}
            return self._me
        try:
            data = self._request(f"{API}/x/web-interface/nav", referer="https://www.bilibili.com/")
        except BiliError as exc:
            self._me = {"is_login": False, "reason": f"{exc.code} {exc.message}"}
            return self._me
        info = {
            "is_login": bool(data.get("isLogin")),
            "mid": data.get("mid"),
            "uname": data.get("uname"),
            "level": data.get("level_info", {}).get("current_level"),
            "vip": (data.get("vipStatus") or 0) == 1,
        }
        if not info["is_login"]:
            info["reason"] = "Cookie 过期或没带对"
        elif not self.uid and info.get("mid"):
            self.uid = str(info["mid"])
        self._me = info
        return info

    # ---------------------------------------------------------------- 读：消息

    def at_me(self, offset: str = "") -> tuple[list[dict], str, bool]:
        params = {"build": "0", "mobi_app": "web", "platform": "web", "limit": "20"}
        if offset:
            params["offset"] = offset
        try:
            data = self._request(f"{API}/x/msgfeed/at", params=params)
        except BiliError as exc:
            # 有的版本给消息接口也上了 wbi 校验，补个签名再试一次
            if exc.code not in (-403, -352, 412):
                raise
            data = self._request(f"{API}/x/msgfeed/at", params=params, use_wbi=True)
        return self._parse_feed(data, "at")

    def reply_me(self, offset: str = "") -> tuple[list[dict], str, bool]:
        params = {"build": "0", "mobi_app": "web", "platform": "web", "limit": "20"}
        if offset:
            params["offset"] = offset
        try:
            data = self._request(f"{API}/x/msgfeed/reply", params=params)
        except BiliError as exc:
            if exc.code not in (-403, -352, 412):
                raise
            data = self._request(f"{API}/x/msgfeed/reply", params=params, use_wbi=True)
        return self._parse_feed(data, "reply")

    def _parse_feed(self, data: dict | None, kind: str) -> tuple[list[dict], str, bool]:
        data = data or {}
        items = data.get("items") or []
        cursor = data.get("cursor") or {}
        next_offset = str(_first(cursor, "id", "offset", default="") or "")
        is_end = bool(cursor.get("is_end"))
        return [self._normalize(node, kind) for node in items], next_offset, is_end

    @staticmethod
    def _normalize(node: dict, kind: str) -> dict:
        item = node.get("item") or {}
        user = node.get("user") or {}
        reply = node.get("reply") or {}

        text = _as_text(_first(item, "source_content", "content", "message"))
        if not text:
            text = _as_text(_first(reply, "content", "message"))
        context = _as_text(_first(item, "target_reply_content", "target_content", "origin_content"))
        uri = str(_first(item, "uri", "native_uri", default="") or "")
        native_uri = str(item.get("native_uri") or "")
        title = str(_first(item, "title", default="") or "")

        # ⚠️ 实测字段：@ 消息里 root_id / target_id 常常都是 0，
        # 真正那条评论的 rpid 在 source_id；native_uri 里还带着 comment_root_id。
        # 少认了这两个，发出去就会变成视频下的新评论（不是回复）。
        oid = _first(item, "subject_id", "oid", default=0)
        root_id = int(_first(item, "root_id", default=0) or 0)
        target_id = int(_first(item, "target_id", default=0) or 0)
        source_id = int(_first(item, "source_id", default=0) or 0)
        match = re.search(r"comment_root_id=(\d+)", native_uri)
        uri_root = int(match.group(1)) if match else 0

        parent = target_id or source_id
        root = root_id or uri_root or source_id or parent

        bvid = ""
        match = _BV_RE.search(uri)
        if match:
            bvid = match.group(1)
        aid = 0
        match = _AID_RE.search(uri)
        if match:
            aid = int(match.group(1))

        return {
            "kind": kind,
            "uid": user.get("mid") or user.get("uid") or 0,
            "nickname": user.get("nickname") or user.get("uname") or "某人",
            "text": text.strip(),
            "context": context.strip(),
            "title": title.strip(),
            "uri": uri,
            "oid": int(oid or 0),
            "root": int(root or 0),
            "rpid": int(parent or 0),
            "bvid": bvid,
            "aid": aid,
            "timestamp": int(_first(node, "timestamp", "at_time", "pub_time", default=0) or 0),
            "raw": node,
        }

    # ---------------------------------------------------------------- 读：视频

    def view(self, bvid: str = "", aid: int = 0) -> dict:
        params = {"bvid": bvid} if bvid else {"aid": aid}
        data = self._request(f"{API}/x/web-interface/view", params=params) or {}
        pages = data.get("pages") or []
        return {
            "bvid": data.get("bvid", bvid),
            "aid": data.get("aid", aid),
            "cid": int(data.get("cid") or (pages[0].get("cid") if pages else 0) or 0),
            "title": data.get("title", ""),
            "desc": (data.get("desc") or "")[:800],
            "tname": data.get("tname", ""),
            "duration": data.get("duration", 0),
            "owner": (data.get("owner") or {}).get("name", ""),
            "owner_mid": (data.get("owner") or {}).get("mid", 0),
            "view_count": (data.get("stat") or {}).get("view", 0),
            "like": (data.get("stat") or {}).get("like", 0),
            "pic": data.get("pic", ""),
            "pubdate": data.get("pubdate", 0),
            "url": f"https://www.bilibili.com/video/{data.get('bvid', bvid)}",
        }

    def archive_tags(self, bvid: str = "", aid: int = 0) -> list[str]:
        """取视频 tag。只有 bvid 也能用——先换 aid 再查。"""
        if not aid and bvid:
            try:
                aid = int(self.view(bvid=bvid).get("aid") or 0)
            except BiliError:
                return []
        if not aid:
            return []
        params = {"aid": aid}
        try:
            data = self._request(f"{API}/x/tag/archive/tags", params=params) or []
        except BiliError as exc:
            if exc.code not in (-403, -352, 412):
                raise
            data = self._request(f"{API}/x/tag/archive/tags", params=params, use_wbi=True) or []
        out = []
        for tag in data if isinstance(data, list) else []:
            name = tag.get("tag_name")
            if name:
                out.append(name)
        return out[:12]

    def tags(self, aid: int) -> list[str]:
        try:
            return self.archive_tags(aid=aid)
        except BiliError:
            return []

    def hot_replies(self, oid: int, ps: int = 6) -> list[str]:
        """热评，用来判断这个视频聊的是什么梗。失败就算了，不影响主流程。"""
        if not oid:
            return []
        try:
            data = self._request(
                f"{API}/x/v2/reply/main",
                params={"type": 1, "oid": oid, "mode": 3, "next": 0, "ps": ps},
            ) or {}
        except BiliError:
            return []
        out = []
        for reply in (data.get("replies") or []):
            message = _as_text((reply.get("content") or {}))
            if message:
                out.append(message.strip()[:120])
        return out[:ps]

    # ---------------------------------------------------------------- 读：字幕

    def subtitles(self, aid: int, cid: int) -> list[dict]:
        """拿字幕地址列表。B站 的字幕不是每条视频都有，拿不到就算了。"""
        if not (aid and cid):
            return []
        params = {"aid": aid, "cid": cid}
        data = None
        for endpoint in ("/x/player/wbi/v2", "/x/player/v2"):
            try:
                data = self._request(
                    f"{API}{endpoint}",
                    params=params,
                    use_wbi=endpoint.endswith("wbi/v2"),
                    referer=f"https://www.bilibili.com/video/av{aid}",
                )
                break
            except BiliError:
                continue
        if not data:
            return []
        out = []
        for sub in (((data.get("subtitle") or {}).get("subtitles")) or []):
            url = str(sub.get("subtitle_url") or "")
            if not url:
                continue
            if url.startswith("//"):
                url = "https:" + url
            out.append({
                "lan": sub.get("lan", ""),
                "lan_doc": sub.get("lan_doc", ""),
                "url": url,
            })
        # 中文优先
        out.sort(key=lambda item: 0 if "zh" in (item["lan"] or "") else 1)
        return out

    def subtitle_text(self, url: str, max_chars: int = 6000) -> str:
        """字幕 JSON 拉下来拼成一段纯文本，超长直接截断（省 token）。"""
        if not url:
            return ""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": self.ua,
                                                       "Referer": "https://www.bilibili.com/"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, json.JSONDecodeError, OSError):
            return ""
        body = data.get("body") if isinstance(data, dict) else None
        if not isinstance(body, list):
            return ""
        parts = []
        total = 0
        for line in body:
            text = str((line or {}).get("content") or "").strip()
            if not text:
                continue
            parts.append(text)
            total += len(text)
            if total >= max_chars:
                break
        text = "".join(parts)
        return text[:max_chars]

    # ---------------------------------------------------------------- 读：发现

    def popular(self, pn: int = 1, ps: int = 30) -> list[dict]:
        data = self._request(f"{API}/x/web-interface/popular", params={"pn": pn, "ps": ps}) or {}
        out = []
        for video in (data.get("list") or []):
            out.append(
                {
                    "bvid": video.get("bvid", ""),
                    "aid": video.get("aid", 0),
                    "title": video.get("title", ""),
                    "desc": (video.get("desc") or "")[:300],
                    "tname": video.get("tname", ""),
                    "duration": video.get("duration", 0),
                    "owner": (video.get("owner") or {}).get("name", ""),
                    "view_count": (video.get("stat") or {}).get("view", 0),
                    "pic": video.get("pic", ""),
                    "url": video.get("short_link_v2") or f"https://www.bilibili.com/video/{video.get('bvid','')}",
                    "source": "热门",
                }
            )
        return out

    def recommend(self, ps: int = 20) -> list[dict]:
        """首页推荐流，走 wbi 签名。没登录或风控会失败，调用方自行 fallback。"""
        data = self._request(
            f"{API}/x/web-interface/wbi/index/top/feed/rcmd",
            params={"ps": ps, "fresh_type": 3, "feed_version": "V8", "homepage_ver": 1, "y_num": 4},
            use_wbi=True,
            referer="https://www.bilibili.com/",
        ) or {}
        out = []
        for video in (data.get("item") or []):
            if video.get("goto") not in (None, "av"):
                continue
            raw_id = video.get("id")
            bvid = str(video.get("bvid") or "")
            # 推荐流的视频号在 id 里，不在 aid 里；老代码漏了这个，导致 aid=0 拿不到 tag
            aid = int(video.get("aid") or 0)
            if not aid and str(raw_id or "").isdigit():
                aid = int(raw_id)
            if not bvid:
                if not aid:
                    continue
                try:
                    bvid = str(self.view(aid=aid).get("bvid") or "")
                except BiliError:
                    continue
            if not bvid.startswith("BV"):
                continue
            out.append(
                {
                    "bvid": bvid,
                    "aid": aid,
                    "title": video.get("title", ""),
                    "desc": (video.get("desc") or "")[:300],
                    "tname": video.get("tname", ""),
                    "duration": video.get("duration", 0),
                    "owner": (video.get("owner") or {}).get("name", ""),
                    "view_count": (video.get("stat") or {}).get("view", 0),
                    "pic": video.get("pic", ""),
                    "url": f"https://www.bilibili.com/video/{bvid}",
                    "source": "推荐",
                }
            )
        return out

    # ---------------------------------------------------------------- 读：搜索 / 排行

    @staticmethod
    def _parse_seconds(text: str) -> int:
        """搜索接口的时长是 '12:34' 这种字符串。"""
        parts = str(text or "").split(":")
        try:
            nums = [int(p) for p in parts]
        except ValueError:
            return 0
        seconds = 0
        for num in nums:
            seconds = seconds * 60 + num
        return seconds

    def search_videos(self, keyword: str, page: int = 1, size: int = 20,
                      order: str = "pubdate") -> list[dict]:
        """按关键词搜视频。走 wbi 签名的搜索接口，需要登录态。"""
        data = self._request(
            f"{API}/x/web-interface/wbi/search/type",
            params={
                "search_type": "video",
                "keyword": keyword,
                "page": page,
                "page_size": size,
                "order": order,          # pubdate 最新 / click 最多播放 / totalrank 综合
                "duration": 0,
            },
            use_wbi=True,
            referer="https://search.bilibili.com/",
        ) or {}
        out = []
        for item in (data.get("result") or []):
            bvid = str(item.get("bvid") or "")
            if not bvid.startswith("BV"):
                continue
            title = re.sub(r"<[^>]+>", "", str(item.get("title") or ""))
            desc = re.sub(r"<[^>]+>", "", str(item.get("description") or ""))
            out.append(
                {
                    "bvid": bvid,
                    "aid": int(item.get("aid") or 0),
                    "title": title,
                    "desc": desc[:300],
                    "tname": item.get("typename") or "",
                    "duration": self._parse_seconds(item.get("duration")),
                    "owner": item.get("author") or "",
                    "view_count": int(item.get("play") or 0),
                    "pic": item.get("pic") or "",
                    "pubdate": int(item.get("pubdate") or 0),
                    "url": f"https://www.bilibili.com/video/{bvid}",
                    "source": f"搜索·{keyword}",
                }
            )
        return out

    def ranking(self, rid: int = 188) -> list[dict]:
        """分区排行榜（188 = 科技）。时好时坏，失败就当没有。"""
        data = self._request(
            f"{API}/x/web-interface/ranking/v2",
            params={"rid": rid, "type": "all"},
        ) or {}
        out = []
        for video in (data.get("list") or []):
            bvid = str(video.get("bvid") or "")
            if not bvid:
                continue
            out.append(
                {
                    "bvid": bvid,
                    "aid": int(video.get("aid") or 0),
                    "title": video.get("title", ""),
                    "desc": (video.get("desc") or "")[:300],
                    "tname": video.get("tname", ""),
                    "duration": int(video.get("duration") or 0),
                    "owner": (video.get("owner") or {}).get("name", ""),
                    "view_count": (video.get("stat") or {}).get("view", 0),
                    "pic": video.get("pic", ""),
                    "url": f"https://www.bilibili.com/video/{bvid}",
                    "source": "科技排行",
                }
            )
        return out

    # ---------------------------------------------------------------- 读：评论树

    @staticmethod
    def _parse_replies(data: dict | None) -> list[dict]:
        """把一层评论（含内联的子回复）拍平成列表。"""
        out: list[dict] = []
        for reply in ((data or {}).get("replies") or []):
            root = int(reply.get("root") or 0) or int(reply.get("rpid") or 0)
            out.append(
                {
                    "rpid": int(reply.get("rpid") or 0),
                    "root": root,
                    "parent": int(reply.get("parent") or 0) or root,
                    "uid": int((reply.get("member") or {}).get("mid") or 0),
                    "uname": (reply.get("member") or {}).get("uname") or "",
                    "message": _as_text(reply.get("content")).strip(),
                }
            )
            for child in (reply.get("replies") or []):
                out.append(
                    {
                        "rpid": int(child.get("rpid") or 0),
                        "root": int(child.get("root") or 0) or root,
                        "parent": int(child.get("parent") or 0) or root,
                        "uid": int((child.get("member") or {}).get("mid") or 0),
                        "uname": (child.get("member") or {}).get("uname") or "",
                        "message": _as_text(child.get("content")).strip(),
                    }
                )
        return out

    def reply_page(self, oid: int, pn: int = 1, ps: int = 30, sort: int = 2) -> list[dict]:
        """评论区顶层（sort: 0 时间 / 1 点赞 / 2 回复）。"""
        data = self._request(
            f"{API}/x/v2/reply",
            params={"type": 1, "oid": oid, "pn": pn, "ps": ps, "sort": sort},
        )
        return self._parse_replies(data)

    def reply_thread(self, oid: int, root: int, pn: int = 1, ps: int = 20) -> list[dict]:
        """某条顶层评论下面的子回复。"""
        data = self._request(
            f"{API}/x/v2/reply/reply",
            params={"type": 1, "oid": oid, "root": root, "pn": pn, "ps": ps},
        )
        return self._parse_replies(data)

    def find_comment(self, oid: int, uid: int, text: str,
                     max_roots: int = 40) -> dict | None:
        """在评论区里反查「谁说了这句话」，用来找回被 @ 的那条评论的 rpid。

        msgfeed 给的 id 有时拿不到，这时候只能靠内容匹配兜底。
        """
        needle = (text or "").strip()[:24]
        if not (oid and uid and needle):
            return None

        def matches(reply: dict) -> bool:
            if not reply.get("rpid"):
                return False
            if uid and reply.get("uid") != uid:
                return False
            body = (reply.get("message") or "").strip()
            return needle in body or body[:24] == needle

        # 1) 顶层评论（按时间倒序，最近的最可能）
        roots: list[dict] = []
        for page in (1, 2):
            try:
                batch = self.reply_page(oid, pn=page, ps=20, sort=0)
            except BiliError:
                break
            roots.extend(batch)
            if len(roots) >= max_roots:
                break
        for reply in roots:
            if matches(reply):
                return reply

        # 2) 顶层评论底下的子回复
        for root in roots[:12]:
            root_rpid = int(root.get("rpid") or 0)
            if not root_rpid:
                continue
            try:
                children = self.reply_thread(oid, root_rpid)
            except BiliError:
                continue
            for child in children:
                if matches(child):
                    return child
        return None

    # ---------------------------------------------------------------- 读：私信

    def dm_sessions(self) -> list[dict]:
        """私信会话列表。"""
        data = self._request(
            f"{VC_API}/session_svr/v1/session_svr/get_sessions",
            params={"session_type": 1, "group_fold": 0, "unfollow_fold": 0,
                    "sort_rule": 2, "size": 50, "build": 0, "mobi_app": "web"},
            referer="https://message.bilibili.com/",
        ) or {}
        out = []
        for session in (data.get("session_list") or []):
            out.append(
                {
                    "talker_id": int(session.get("talker_id") or 0),
                    "unread": int(session.get("unread_count") or 0),
                    # session_ts 是微秒
                    "timestamp": int((session.get("session_ts") or 0) // 1000000),
                    "last_text": _as_text(session.get("last_msg")),
                }
            )
        return [item for item in out if item["talker_id"]]

    def dm_messages(self, talker_id: int, size: int = 20) -> list[dict]:
        data = self._request(
            f"{VC_API}/svr_sync/v1/svr_sync/fetch_session_msgs",
            params={
                "talker_id": talker_id,
                "session_type": 1,
                "size": size,
                "sender_device_id": 1,
                "build": 0,
                "mobi_app": "web",
            },
            referer="https://message.bilibili.com/",
        ) or {}
        out = []
        for msg in (data.get("messages") or []):
            content = msg.get("content")
            text = ""
            if isinstance(content, str):
                try:
                    parsed = json.loads(content)
                    text = _as_text(parsed.get("content") if isinstance(parsed, dict) else parsed)
                except json.JSONDecodeError:
                    text = content[:500]
            else:
                text = _as_text(content)
            out.append(
                {
                    "key": str(msg.get("msg_key") or ""),
                    "from": int(msg.get("sender_uid") or 0),
                    "ts": int(msg.get("timestamp") or 0),
                    "type": int(msg.get("msg_type") or 1),
                    # msg_source：5/6/12/13/16/17/18 是系统推送或自动回复，不是人说的
                    "source": int(msg.get("msg_source") or 0),
                    "text": text.strip(),
                }
            )
        out.sort(key=lambda item: item["ts"])  # 接口按时间倒序，这里正过来
        return out

    # ---------------------------------------------------------------- 写

    def post_comment(self, oid: int, message: str, root: int = 0, parent: int = 0,
                     type_id: int = 1, referer: str = "https://www.bilibili.com/") -> dict:
        if not (self.jct and self.sessdata):
            raise BiliError(-101, "没配 Cookie（SESSDATA / bili_jct）")
        form = {
            "oid": oid,
            "type": type_id,
            "message": message,
            "plat": 1,
            "csrf": self.jct,
        }
        if root:
            form["root"] = root
        if parent:
            form["parent"] = parent
        try:
            data = self._request(f"{API}/x/v2/reply/add", form=form, referer=referer)
        except BiliError as exc:
            if exc.code not in (-403, -352, 412):
                raise
            # 风控接口偶尔要求签名，死马当活马医
            data = self._request(f"{API}/x/v2/reply/add", form=form, referer=referer, use_wbi=True)
        rpid = 0
        if isinstance(data, dict):
            rpid = (data.get("rpid") or (data.get("reply") or {}).get("rpid") or 0)
        return {"rpid": rpid, "raw": data}

    def delete_comment(self, oid: int, rpid: int, type_id: int = 1) -> bool:
        """发错话了能自己删——B站 有这个接口，但一样有频率限制。"""
        if not self.jct:
            raise BiliError(-101, "没配 bili_jct")
        self._request(
            f"{API}/x/v2/reply/del",
            form={"oid": oid, "type": type_id, "rpid": rpid, "csrf": self.jct},
        )
        return True

    # ---------------------------------------------------------------- 私信

    def _dev_id(self) -> str:
        """图片/私信接口要的 dev_id 就是一个 UUID v4，跟 buvid3 无关。"""
        return str(uuid.uuid4()).upper()

    def send_dm(self, receiver_uid: int | str, text: str, dev_id: str = "") -> dict:
        """发私信。

        实测要点（2026-10）：URL 上要带 wbi 签名参数 w_sender_uid / w_receiver_id /
        w_dev_id / w_rid / wts，正文里再带一份 msg[...]，两边缺一不可。
        """
        if not (self.jct and self.sessdata):
            raise BiliError(-101, "没配 Cookie")
        if not self.uid:
            raise BiliError(-101, "缺 DedeUserID，不知道发件人是谁")

        dev = dev_id or self._dev_id()
        form = {
            "msg[sender_uid]": self.uid,
            "msg[receiver_id]": str(receiver_uid),
            "msg[receiver_type]": 1,
            "msg[msg_type]": 1,
            "msg[msg_status]": 0,
            "msg[dev_id]": dev,
            "msg[timestamp]": int(time.time()),
            "msg[new_face_version]": 1,
            "msg[content]": json.dumps({"content": text}, ensure_ascii=False),
            "csrf": self.jct,
            "csrf_token": self.jct,
            "build": 0,
            "mobi_app": "web",
        }
        data = self._request(
            f"{VC_API}/web_im/v1/web_im/send_msg",
            params={
                "w_sender_uid": self.uid,
                "w_receiver_id": str(receiver_uid),
                "w_dev_id": dev,
            },
            form=form,
            use_wbi=True,
            referer="https://message.bilibili.com/",
        )
        return {"ok": True, "msg_key": (data or {}).get("msg_key"), "dev_id": dev}
