# 大肥鱼小号 bot

把自己的 B站 小号接上 AI：**有人 @ 它，它就接话**；闲着的时候去首页**捞好玩的视频**，送到你手上。

跑在自己电脑上，零第三方服务，Cookie 和 Key 都只在本机。

![驾驶舱](docs/preview.png)

---

## 先说清楚：它能干到哪一步

| 想要 | 现在能做到 | 风险 |
|---|---|---|
| 评论区有人 @ 小号，AI 接话 | ✅ 拉到 @ / 回复 → 生成 → 你点一下发 | 中：自动发评论违反用户协议 |
| 自己不用盯着 | ✅ `auto_send: true` + 限速 | 高：可能被限流、评论被吞、封号 |
| 发现好玩视频 | ✅ 热门 + 推荐流 + AI 打分 | 低：只读接口 |
| 让我在 B站 里收到推荐 | ✅ 本地面板 / 小号私信（beta） | 私信有频率限制 |
| 在别人视频下 @ 你主号 | ❌ 故意不做 | 极高：属于引流，最容易被举报 |

**为什么不做「评论区 @ 你」**：B站 对 `@` 引流抓得很紧，一条被举报就可能小号连坐主号。这个功能本鱼不给你写，别骂我。

**还有两条要说死：**

1. 脚本调 B站 内部接口**违反《哔哩哔哩用户协议》**。B站 真要处理，理由充分，没得辩。
2. 评论区是 AI 生成内容，B站 对 AI 内容有标注要求。评论场景不好逐条标，所以**别让它假装真人经历**，也别拿它去带节奏、刷屏。

默认配置是**最保守**的那一档：只排队，不自动发。

---

## 三分钟跑起来（先不花钱、不登录）

```powershell
cd feiyu-bot
python feiyu_bot.py demo
```

会开一个网页 `http://127.0.0.1:8765`，里面是假数据，你能先看清界面长什么样、按钮怎么点。
`demo` 用的是 `data/demo.db`，不会污染真实队列。

看完按 `Ctrl+C` 收摊。

---

## 最快路径：接入向导

```powershell
python feiyu_bot.py setup
```

它只问两件事，填完当场验：

1. **整条 Cookie**：F12 → Network → 点任意请求 → Request Headers 里的 `Cookie:` 整行复制过来。
   向导会自己拆出 `SESSDATA / bili_jct / buvid3 / DedeUserID`，不用你一个个抄。
2. **模型**：`base_url` / `model` / `api_key`，回车跳过也行（那就只排队、不生成）。
   默认帮你填好 `https://api.deepseek.com/v1` + `deepseek-flash`，并且关掉思考模式。
   注意 **`base_url` 那一栏填的是网址，不是 key**（贴错了向导会提醒并自动挪到 key 那栏）。

不想交互，一条命令塞完也行：

```powershell
python feiyu_bot.py setup `
  --cookie "SESSDATA=xxx; bili_jct=yyy; buvid3=zzz; DedeUserID=123" `
  --model "deepseek-flash" `
  --api-key "sk-xxxx"
```

看到 `✓ 登录成功：你的昵称` + `✓ 模型通了` 就算接好了。

---

## 手动接（想自己填配置）

### 1. 建配置

```powershell
Copy-Item config.example.json config.json
```

### 2. 捞 Cookie

1. 用**小号**登录 B站 网页版（Edge / Chrome 都行，别用无痕，无痕关掉就没了）。
2. `F12` 打开开发者工具 → `Application`（应用）→ 左侧 `Cookies` → `https://www.bilibili.com`。
3. 抄这四个值到 `config.json` 的 `bili` 段：

| 字段 | 在哪 | 说明 |
|---|---|---|
| `sessdata` | Cookie 名 `SESSDATA` | 登录凭证，最敏感 |
| `bili_jct` | Cookie 名 `bili_jct` | CSRF token，发评论必须带 |
| `buvid3` | Cookie 名 `buvid3` | 设备指纹，私信要用 |
| `dedeuserid` | Cookie 名 `DedeUserID` | 小号的 UID |

4. 体检：

```powershell
python feiyu_bot.py check
```

看到 `✓ 已登录：xxx（UID ...）` 就通了。

> ⚠️ `SESSDATA` 等于账号密码。别贴群里、别截图、别传到任何在线工具。
> 丢了赶紧去 B站 网页版「退出登录」让旧凭证失效。

### Cookie 有效期 & 退出登录会影响吗

`SESSDATA` 的明文是 `随机串,过期时间戳,签名`，本鱼会解析出到期日：

```
· Cookie 到 2027-04-22 过期，还剩 179 天
```

驾驶舱右上角也会显示「剩 N 天」，少于 14 天变黄。

| 操作 | bot 还能跑吗 |
|---|---|
| 关浏览器、清缓存、换电脑 | ✅ **能**。Cookie 存在 `config.json`，是独立副本，跟浏览器无关 |
| 在 B站 点「退出登录」 | ❌ 会挂。这一步会让服务端作废这张票 |
| 改密码 / 安全中心强制下线 | ❌ 会挂 |
| 同一个号在别的浏览器再登一次 | ✅ 一般不影响（多端会话） |
| 关电脑 / 关掉那个终端窗口 | ❌ 停了。它是本地进程，不是云服务 |
| 到期（约 180 天） | ❌ 到期失效，重粘一次 |

挂了的表现：面板右上角变红「没登录」，`python feiyu_bot.py check` 报 `-101`。
恢复只要重跑 `python feiyu_bot.py setup` 再粘一次 Cookie。

### 3. 填模型（可选，不填也能跑）

任何 OpenAI 兼容接口都行，改 `config.json` 的 `llm` 段：

```json
"llm": {
  "base_url": "https://api.deepseek.com/v1",
  "api_key": "sk-...",
  "model": "deepseek-flash",
  "extra_body": { "thinking": { "type": "disabled" } }
}
```

**`model` 名字是原样传给接口的**，服务端认不认是它的事——写错了直接 400/404，不会自动纠错。不同平台命名规则不一样，别混用。

**常见便宜选项**（价格随时变，以官网为准）：

| 平台 | base_url | model | 大概价钱 |
|---|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-flash` | 输入 1～2 元/百万 token，输出 4～8 元；**夜里和周末半价** |
| DeepSeek 高端 | 同上 | `deepseek-v4-pro` | 贵 4～5 倍，写评论没必要 |
| 硅基流动 | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-7B-Instruct` 等 | 有免费模型 |
| 智谱 | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | 有免费档 |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5:7b` | 免费，费电 |

`extra_body` 是原样塞进请求体的额外参数。DeepSeek 的思考模式**默认是开的**，写 40 字评论用不着它，只会拖慢速度、多烧输出 token，所以示例里关掉了。换别的平台如果报参数错误，把这一行删掉即可。

没配模型时：@ 消息照样进队列，但正文是空的，要你自己写一句；发现视频退化成关键词匹配。

### 4. 起锅

```powershell
python feiyu_bot.py up
```

浏览器会自己打开 `http://127.0.0.1:8765`。

### 让它一直跑（不用守着终端）

`up` 是个普通进程，**关掉终端窗口它就停了**。想让它常驻：

```powershell
python feiyu_bot.py install
```

它会在当前用户的启动项里写一条（`HKCU\...\Run`，**不需要管理员**），下次登录 Windows 就用 `pythonw` 静默启动，没有黑窗口。

**注意：自启指向的是看门狗，不是 bot。** 看门狗再负责 bot：

```
Windows 登录 → pythonw feiyu_bot.py watchdog → （发现 bot 不在）→ pythonw feiyu_bot.py up
```

所以 bot 崩了、被误杀、端口没抢到，都会被看门狗拉回来。

```powershell
python feiyu_bot.py daemon      # 看门狗在不在、bot 在不在、面板通不通、日志在哪
python feiyu_bot.py pause       # 暂停：停 bot，并且让看门狗别管
python feiyu_bot.py resume      # 恢复：清标记 + 拉起 bot
python feiyu_bot.py uninstall   # 卸掉自启（正在跑的进程不会停）
```

### 看门狗

```json
"watchdog": { "interval_seconds": 180 }
```

**每 3 分钟**检查一次 `http://127.0.0.1:8765/api/health`：

| 情况 | 动作 |
|---|---|
| 接口正常，且最近 15 分钟内成功访问过 B站 | 什么都不做 |
| 接口正常，但 **15 分钟碰不到 B站** | 连续两轮（约 6 分钟）后：看门狗自己先连一次 `api.bilibili.com:443`，**自己连得上才重启 bot**，并做 15 分钟节流 |
| 接口不通、但进程在 | 记一行日志，等下一轮（不重启，免得双开抢端口） |
| 进程没了 | 拉起来，20 秒后复查一次 |
| 端口被别的程序占着 | 不动手，记日志 |
| `data/stop.flag` 存在 | 跳过（`pause` 写的） |

「15 分钟碰不到 B站」这条是补出来的：**进程活着、面板也通、但网卡死了**——`/api/health` 只看本机 HTTP，发现不了这种。

日志 `data/logs/watchdog-YYYY-MM-DD.log`。真实恢复长这样：

```
[20:41:36] 看门狗上线：每 180 秒检查一次，端口 8765
[20:44:00] bot 不在了，重新拉起
[20:44:00] 已重新拉起，等 20 秒再看
[20:44:20] 复查：正常
```

> ⚠️ 一个 Windows 上的坑：探测进程存活不能用 `os.kill(pid, 0)`。
> 在 Windows 上它等价于 `TerminateProcess`，是**去杀进程**不是探活。
> 这里用的是 `ctypes` 调 `OpenProcess` + `GetExitCodeProcess` 判断 `STILL_ACTIVE`。

需要更正式的托管（开机即启、不依赖登录）用计划任务，**要管理员**：

```powershell
python feiyu_bot.py install --task
```

**三个坑**：

1. **电脑睡眠/休眠 = 进程挂起**，醒来才会继续。要 24 小时跑，把电源选项改成「从不睡眠」（至少插电时）。
2. 后台跑没有终端输出，看日志：`data/logs/feiyu-YYYY-MM-DD.log`（每天一个文件）。
3. **从别的程序里 `Start-Process` 起的 bot，会随父程序一起被杀**（比如从 DSH 里启动，DSH 一关 bot 就没了）。要么走开机自启，要么用 `pause/resume`，要么用 WMI 创建进程。

如果不想装自启，也可以就开着终端跑 —— 只要那个窗口别关。

---

## 驾驶舱怎么用

左边 **待发队列**：

- 每张卡是「谁、说了什么、在哪个视频下、你原来那条是什么」
- 正文可以直接改（滚动到字数上限会禁用发送）
- `发送` 真发；`跳过` 进垃圾桶，不再出现
- 发失败了会掉到下面的 **发送失败** 区，红框里是 B站 的原话，点 `重试` 放回队列

右边 **本鱼捞的**：

- 默认**每周换一批**（周一 09:00，一次 12 条），按 AI 打分排序，`9 分` 以上是橙色
- 想改成每天或者每 N 分钟，见下面「多久换一批」
- 点标题直跳 B站；`没意思` 以后不再出现
- 标题下面是 **tag**：**左键点** = 以后多推这类，**右键点** = 少推这类
- 下方「口味权重」显示当前偏好，可以一键清零

底部 **运行日志**：后台每轮干了什么，出错也在里面。

### 多久换一批

```json
"discover": { "mode": "weekly", "weekly_day": 0, "weekly_at": "09:00", "daily_count": 12 }
```

| `mode` | 什么时候跑 | 相关字段 |
|---|---|---|
| `weekly`（默认） | 每周某天到点跑一次 | `weekly_day`（0=周一…6=周日）、`weekly_at` |
| `daily` | 每天到点跑一次 | `daily_at` |
| `interval` | 每 N 分钟跑一次 | `interval_minutes` |

`daily_count` 是**每次挑几条**：weekly 模式下这个数就是一周的量。

> 「看视频」还是每天 3 条，不受这里影响。一周 12 条的池子只够看 4 天，
> 剩下几天它会自己现捞 AI 候选补上（`watch._video_pool` 的兜底），不会因为没推荐就停。

### 回复位置

草稿卡上会有一行 `📍` 说明这条要发到哪：

| 提示 | 意思 |
|---|---|
| 回复到被 @ 的那条评论下 | 正常，挂在目标评论底下 |
| 在子回复里定位到具体那条 | 挂在楼中楼的具体那层 |
| 没定位到评论，发出去会变成视频下的新评论 | 危险，会变成顶层评论 |

最后那种情况**默认不让发**，会直接报错拦下来。真想把评论发在视频底下，把 `mode.allow_top_level_reply` 改成 `true`。

---

## 私信自动回复

```json
"dm": { "enabled": true, "auto_reply": false }
```

- `enabled`：扫不扫私信（扫了也只是排队，不代表会自动回）
- `auto_reply`：**私信自动回**，和评论区的 `auto_send` 分开控制

规则：

- 只看「最后一句是对方说的」会话，回完就不追
- **跳过系统消息**（互相关注提示、活动通知、自动回复），只接真人发的（`msg_source` 0/1/2/3/4/7）
- **不看 `unread_count`**。你在网页或手机上看一眼，未读数就归零了，但消息其实还没回。
  改用「会话时间游标」：`meta` 表里存每个会话上次扫到的时间戳（`dm_ts_<uid>`），时间往后走了才重新拉消息。
- 白名单/黑名单用 `allowed_uids` / `blocked_uids`

排查为什么某条私信没被回：

```powershell
python feiyu_bot.py dm --explain
```

会逐个会话打印「只有系统消息，跳过」/「最后一句是我发的，跳过」/「已经生成过草稿，跳过」。

### 接口实况（2026-10 实测）

| 动作 | 接口 | 状态 |
|---|---|---|
| 会话列表 | `session_svr/v1/session_svr/get_sessions` | ✅ 通了 |
| 消息记录 | `svr_sync/v1/svr_sync/fetch_session_msgs` | ✅ 通了 |
| 发私信 | `web_im/v1/web_im/send_msg` | ✅ 签名通过（见下） |

发私信这个接口**坑最多**：URL 上要带 wbi 签名参数 `w_sender_uid` / `w_receiver_id` / `w_dev_id` / `w_rid` / `wts`，正文里还要再带一份 `msg[...]`，**两边缺一不可**。另外 `dev_id` 就是个 UUID v4，跟 `buvid3` 没关系（之前那版猜错了，已修）。

验证方式：给「自己」发一条，接口返回 `21026 不能给自己发送消息哦~` —— 说明鉴权、签名、参数全对，只是被这一条业务规则拦下。

**发不出去的常见码**：

| code | 含义 |
|---|---|
| `21047` | 对方没关注/没回复过你，最多只能发 1 条 |
| `21020` / `21046` | 发太快了，歇一歇 |
| `25003` | 对方隐私设置不接收 |
| `-400` | 参数不对（多半是签名或 dev_id） |

---

## 只看 AI 区

推荐和看视频都只捞 **AI / 编程 / 工具**类内容。B站 **没有能直取的「人工智能」分区**
（热门里只给到 科学科普 / 数码 这种大区），所以靠三路来源 + 关键词判定：

1. **搜索**：`deepseek` / `大模型` / `AI编程` / `智能体` / `agent` / `harness` / `AI工具`，
   每个词拉 20 条，`order=totalrank`（综合排序）。
   **别用 `pubdate`**——最新发布的搜出来全是玩梗视频。
2. **科技排行榜**：`ranking/v2?rid=188`，时好时坏（风控会回 `-352`），失败就跳过。
3. **热门 + 首页推荐流**：过一遍关键词，不相关的直接丢掉。

判定在 `bbot/ai_filter.py`：中文子串匹配，英文**按词边界**匹配——不然 `ai` 会把
`chair`、`detail`、`train` 全命中。实测一轮 80 条候选能丢掉 150 多条不相关的。

```json
"ai": {
  "search_keywords": ["deepseek", "大模型", "AI编程", "智能体", "agent", "harness", "AI工具"],
  "extra_keywords": [],
  "exclude_keywords": ["抽奖", "带货", "返现", "优惠券"],
  "candidate_cap": 80
}
```

打分口径也收紧了：鬼畜、整活、带节奏、新闻复读的，**就算标题里带 AI 也只给 3 分以下**
（写在 `discover.py` 的 SYSTEM 提示里）。

## 自动看视频 + 回评论

```json
"watch": {
  "enabled": true,
  "per_day": 3,
  "max_duration_minutes": 30,
  "read_subtitle": true,
  "max_subtitle_chars": 6000,
  "comments_read": 20,
  "replies_min": 1,
  "replies_max": 3,
  "at": "14:00"
}
```

每天到点（默认 14:00）跑一轮：

1. 从「今日推荐」里挑，不够就现拉一轮 AI 候选（搜索 + 科技排行 + 热门）；跳过看过的
2. **超过 30 分钟的不看**（`max_duration_minutes`）
3. 拉字幕（`/x/player/wbi/v2` → 字幕 JSON），**超过 6000 字直接截断**
4. **判断这条值不值得推给饲养员**：把标题/简介/字幕喂给模型，问「对用 DSH、写代码、搭 agent 有没有实际用处」，
   答"有"就私信一条带链接和理由的推荐（`watch.push_useful`，同一个视频只推一次）
5. 读评论区前 20 条，过滤掉：自己的、太短/太长的、抽奖广告、敏感词、已经回过的
6. **随机挑 1～3 条**生成回复，带一个颜文字
7. 走和 @ 回复同一条链路发送（`root=parent=评论rpid`，所以是回复到那条评论下）

拿不到字幕也照跑，只是少了细节；字幕是一条视频里最贵的输入，所以必须截断。

```powershell
python feiyu_bot.py watch --dry-run   # 演练：生成但不发、不计次数、不推私信
python feiyu_bot.py watch             # 立刻真跑一轮
python feiyu_bot.py spend             # 今天花了多少 / 看了几条
```

### 钱的上限：每天 1 元

```json
"budget": { "daily_cny": 1.0, "price_in_per_m": 2.0, "price_out_per_m": 8.0 }
```

每次模型调用都会读接口返回的 `usage`，按 token 折算成钱记进当天的账；**花到上限就停手**。
面板和 `spend` 都能看到实时余额。

实测一轮 3 条视频 + 7 条回复 ≈ **0.03 元**。1 元/天上限几乎用不完，真正的约束是「每天 3 条」。

> 价格按 `deepseek-flash` 高峰价填的（输入 2 元/百万、输出 8 元/百万）。换模型记得改这两个数。

### 为什么草稿会堆在「待发队列」里

所有生成的回复**先入库**（`drafts.status = 'pending'`），再决定怎么发：

```
生成 → 入库(pending) → 自动模式？ ──是──→ 立刻发 → 成功 sent / 限速或出错 → 留在 pending
                              └─否──→ 留在 pending，等你点
```

所以待发队列里有东西，说明三件事之一：

1. **你是半自动模式** —— 本来就该你审。
2. **一轮生成的比限速允许的多** —— 一轮最多 3 条视频 × 3 条回复 = 9 条，但限速是 6 条/小时、间隔 60 秒，一轮里只有第一条能立刻发出去，其余排队。
3. **发的时候出错**（风控、找不到目标评论、敏感词），会被标成「发送失败」或留在原地。

### 排队的不丢：看门狗会补发

```json
"flush": { "enabled": true, "max_age_minutes": 120, "per_round": 3 }
```

自动模式下，每次扫完消息（每 180 秒）补发最多 3 条，仍然受 60 秒间隔和每小时/每天上限约束。
**超过 `max_age_minutes`（默认 120 分钟）的不追**——隔一天再回一条老评论很怪，留在队列里等你处理。

```powershell
python feiyu_bot.py flush --dry-run     # 看看这一轮会补发哪几条
python feiyu_bot.py flush --limit 1     # 手动补一条
python feiyu_bot.py prune --days 2      # 预览：哪些放太久了
python feiyu_bot.py prune --days 2 --yes  # 真跳过（只改状态，不删数据）
```


---

## GitHub 本月 AI 热榜

驾驶舱左栏那块，每天自动刷一次，也能手动：

```powershell
python feiyu_bot.py github --force   # 忽略缓存重拉
```

```json
"github": { "enabled": true, "window_days": 30, "top": 10, "refresh_hours": 24,
            "queries": ["ai", "llm", "agent", "mcp", "deepseek"] }
```

**口径说明（重要）**：GitHub 搜索 API **拿不到「这段时间新增了多少 star」**，只有仓库总 star。
所以这里的「本月最多 star」= **近 30 天内创建 + 按总 star 排序**。
老仓库这个月涨了多少，查不到；要真实增量得去爬 trending 页面，不稳，没做。

匿名调限速 10 次/分钟，5 条查询够用；想更稳就设环境变量 `GITHUB_TOKEN`。
拉到的结果存 `meta` 表，24 小时内不重复请求；日报里会带上前三名。

## 每日鱼报

```json
"report": { "enabled": true, "to_uid": "你大号的UID", "at": "09:05" }
```

每天早上把**昨天**的总结私信给你大号：

```
🐟 鱼报 · 2026-11-01

看了 3 条视频（字幕一共 4894 字）：
1. 《做了一个错误的决定：信了贵州辣卤不辣！》 2:38 · 回 1 条
2. 《班长的心脏有多大？卡壳处理真是这样吗？》 11:41 · 回 3 条
3. 《动物声卡驱动异常》 2:06 · 回 3 条

回了 7 条评论：
· 「这辣卤看着真不辣」→「本鱼也中招过 (｡•́︿•̀｡) 贵州辣是真的会骗人」

昨天花了 0.031 元（每日上限 1.00 元）
今天的推荐已经备好了，记得去看看哦 (๑•̀ㅂ•́)و✧
```

`to_uid` 最好填**和你互关的号**，不然会撞上 `21047`（没互关只能发 1 条）。

```powershell
python feiyu_bot.py report --dry-run              # 预览
python feiyu_bot.py report --day 2026-11-01       # 指定某天
```

---

## 两种模式

```json
"mode": { "auto_send": false }
```

| | 半自动（默认） | 全自动 |
|---|---|---|
| 触发 | @我 / 回复我 | 同左，但**不会**主动去别人评论区留言 |
| 发布 | 你点「发送」 | 生成即发 |
| 限速 | 手动点也守 6 条/小时、30 条/天 | 同左，另加 60 秒最小间隔 |
| 适合 | 想控制语气、怕号没了 | 号不重要，纯玩 |

全自动也不会给「敏感词命中」的草稿自动发（`bbot/interact.py` 里的 `RISKY_WORDS`）。

### 怎么切换

**① 面板上点**（推荐，立刻生效）：右上角那个 `半自动 ⇄` / `私信待审 ⇄` 的胶囊，点一下切，会弹确认框。

**② 命令行**（后台在跑也能立刻生效）：

```powershell
python feiyu_bot.py mode --auto        # 评论区全自动
python feiyu_bot.py mode --semi        # 退回半自动
python feiyu_bot.py mode --dm-auto     # 私信自动回
python feiyu_bot.py mode --dm-manual   # 私信退回手动审
python feiyu_bot.py mode               # 看现在是什么模式
```

**③ 改 `config.json`**：`mode.auto_send` / `dm.auto_reply`，**改完要重启进程**才生效。

> 全自动只影响「以后新收到的消息」；队列里已经躺着的草稿不会自己发出去。
> 想停手：面板点回去，或者 `mode --semi`，一秒的事。

---

## 配置项

| 键 | 默认 | 作用 |
|---|---|---|
| `mode.auto_send` | `false` | 全自动开关 |
| `mode.poll_seconds` | `180` | 多久扫一次 @ 和回复（最低 30 秒） |
| `mode.allow_top_level_reply` | `false` | 定位不到评论时，允不允许退回「发在视频下」 |
| `mode.first_run_window_minutes` | `120` | 第一次跑只处理这么久以内的 @，避免把陈年消息全回一遍 |
| `limits.max_per_hour` / `max_per_day` | 6 / 30 | 发送上限，**建议别改大** |
| `limits.min_gap_seconds` | 60 | 自动发送的最小间隔 |
| `limits.max_reply_chars` | 80 | 正文长度上限 |
| `dm.enabled` | `true` | 扫不扫私信 |
| `dm.auto_reply` | `false` | 私信自动回（独立开关） |
| `dm.poll_seconds` | `300` | 多久扫一次私信 |
| `dm.max_per_hour` / `min_gap_seconds` | 5 / 30 | 私信限速 |
| `dm.allowed_uids` / `blocked_uids` | `[]` | 私信白名单/黑名单 |
| `discover.mode` | `weekly` | `weekly` 每周一批，`daily` 每天一批，`interval` 按分钟轮询 |
| `discover.weekly_day` | `0` | 周几跑：0=周一 … 6=周日 |
| `discover.weekly_at` | `09:00` | 那天的几点跑（本地时间） |
| `discover.daily_at` | `09:00` | `daily` 模式的几点跑 |
| `discover.daily_count` | `12` | 每次固定挑几条（weekly 模式下就是这一周的量） |
| `discover.interval_minutes` | `180` | `interval` 模式的间隔 |
| `discover.min_score` | 6 | 低于这个分数不投喂 |
| `discover.block_keywords` | 广告/抽奖/… | 标题命中就跳过 |
| `discover.tag_weight_scale` | `0.5` | tag 权重换算成分数的系数 |
| `discover.tag_bonus_max` | `1.5` | 单个 tag 加分**封顶**，防止变成回音壁 |
| `discover.randomness` | `1.2` | 随机抖动 ±，保底留一点新鲜感 |
| `interests` | 见示例 | 喂给模型的口味描述，越具体越准 |
| `notify.webhook_enabled` + `webhook_url` + `webhook_type` | 关 | 推送到手机 |
| `notify.dm_enabled` + `dm_to_uid` | 关 | 小号私信**推送推荐**给你（和上面的自动回复是两码事） |
| `budget.daily_cny` | `1.0` | 每天模型花费上限（元），花完停手 |
| `budget.price_in_per_m` / `price_out_per_m` | 2 / 8 | 单价（元/百万 token），按你的模型改 |
| `watch.enabled` | `true` | 自动看视频开关 |
| `watch.per_day` | `3` | 每天最多看几条 |
| `watch.max_duration_minutes` | `30` | 超过这个时长不看 |
| `watch.max_subtitle_chars` | `6000` | 字幕截断长度，直接决定 token |
| `watch.replies_min` / `replies_max` | 1 / 3 | 每条视频随机回几条评论 |
| `watch.at` | `14:00` | 每天几点开始看 |
| `report.enabled` + `to_uid` + `at` | 开 / 空 / 09:05 | 每日鱼报私信给谁、几点发 |
| `server.port` | 8765 | 换个端口防冲突 |

环境变量也能覆盖：`FEIYU_SESSDATA` / `FEIYU_BILI_JCT` / `FEIYU_BUID3` / `FEIYU_UID` / `FEIYU_API_KEY` / `FEIYU_BASE_URL` / `FEIYU_MODEL` / `FEIYU_AUTO_SEND` / `FEIYU_PORT`。临时测试可以这样，长期还是写 `config.json`。

---

## 投喂：两种通道

### webhook（推荐）

```json
"notify": {
  "webhook_enabled": true,
  "webhook_url": "https://api.telegram.org/bot<token>",
  "webhook_type": "telegram",
  "chat_id": "你的 chat id"
}
```

`webhook_type` 支持：

| 值 | 说明 |
|---|---|
| `json_text` | 通用：POST `{"title","text","url"}`，自己接 n8n/自建服务用 |
| `telegram` | `webhook_url` 填到 `/bot<token>`，`chat_id` 填你的 |
| `bark` | `webhook_url` 填 `https://api.day.app/<你的key>` |
| `dingtalk` / `feishu` | 群机器人 webhook，发纯文本 |

### 私信推送

```json
"notify": { "dm_enabled": true, "dm_to_uid": "你主号的UID" }
```

这是「把推荐私信发给你」，和上面的「**私信自动回复**」是两码事，两个开关互不影响。
用的是同一个发私信接口，签名已经调通。注意 `21047` 规则：对方没关注你、也没回复过你之前，**只能发 1 条**——所以 `dm_to_uid` 填和你互关的号才靠谱。

---

## 常见故障

| 现象 | 原因 | 怎么办 |
|---|---|---|
| `check` 里登录失败 | SESSDATA 过期 / 复制少了尾部 `%2C` 后面的部分 | 重新登录再抄一遍 |
| 评论发了但别人看不见、只有自己能看到 | 进审核 / 被风控吞了 | 停一天别发，别连续试 |
| `[-352]` 风控校验失败 | 触发风控 | 停手，换网络环境，别硬刚 |
| `[-101]` 未登录 | Cookie 没带对 | 重抄 `SESSDATA` + `bili_jct` |
| 推荐流拉取失败 | wbi 签名或未登录 | 热门还能用，不影响主流程 |
| 模型报 401 | key 错或没额度 | 换个 key / 换模型 |
| 拉不到 @ 消息 | 字段变了 | `python feiyu_bot.py dump`，看 `debug/at.json` 里字段长什么样 |
| 回复跑到视频底下 | 目标 rpid 没取到，`parent=0` | 已修：rpid 现在从 `source_id` 取；实在没有会拦下来不让发 |
| 私信字段对不上 | 接口改版 | `python feiyu_bot.py dm-dump` 看原始返回 |
| 有些视频没有 tag | 以前推荐流的视频没解析出 `aid`，tag 接口查不了 | 已修（按 `bvid` 反查 aid）；老数据跑 `python feiyu_bot.py tags --fix` 补 |
| 日志刷 `getaddrinfo failed` / `网络不通` | 电脑睡眠醒来、WiFi 还没连上时进程就被拉起来，之后解析器一直卡在坏状态 | 已加两层自愈：单次请求重试 3 次；看门狗发现「面板正常但 15 分钟碰不到 B站」会重启进程。手动兜底 `pause` → `resume` |
| 私信扫到了却不回 | 以前拿 `unread_count` 当触发条件，你看一眼就清零 | 已修：改用会话时间游标；用 `dm --explain` 看判定 |

`dump` / `dm-dump` 是排障神器：把原始 JSON 落盘，字段改名了一眼就能看出来。

---

## 常用命令

```powershell
python feiyu_bot.py up          # 起锅（网页 + 后台）
python feiyu_bot.py install     # 装成开机自启（--task 用计划任务，要管理员）
python feiyu_bot.py watchdog    # 前台跑看门狗（--interval 秒）
python feiyu_bot.py pause       # 暂停：停 bot，看门狗也别管
python feiyu_bot.py resume      # 恢复
python feiyu_bot.py daemon      # 看看门狗/bot/面板/日志状态
python feiyu_bot.py uninstall   # 卸掉自启
python feiyu_bot.py check       # 体检
python feiyu_bot.py poll        # 手动扫 @ / 回复
python feiyu_bot.py dm          # 手动扫私信
python feiyu_bot.py watch       # 看视频 + 回评论（--dry-run 演练）
python feiyu_bot.py report      # 鱼报私信给大号（--dry-run 预览）
python feiyu_bot.py spend       # 今天花了多少 / 看了几条
python feiyu_bot.py discover    # 手动跑一轮推荐
python feiyu_bot.py list        # 看队列
python feiyu_bot.py tags        # 看口味权重（--reset 清零，--fix 补抓 tag）
python feiyu_bot.py send --id 3 # 发某条
python feiyu_bot.py dm-dump     # 导出私信原始数据
```

---

## 文件结构

```
feiyu-bot/
├── feiyu_bot.py          # 命令行入口
├── config.example.json   # 配置模板
├── run.ps1               # 双击就跑 up
├── bbot/
│   ├── api.py            # B站 接口（含发评论、私信）
│   ├── wbi.py            # WBI 签名
│   ├── interact.py       # @ 消息 → 回复（含回复位置定位）
│   ├── dm.py             # 私信自动回复
│   ├── watch.py          # 看视频 + 读评论 + 随机回复
│   ├── report.py         # 每日鱼报（私信给大号）
│   ├── discover.py       # 每日推荐、打分、tag 加权
│   ├── notify.py         # webhook / 私信
│   ├── store.py          # SQLite 队列与去重
│   ├── server.py         # 本地 HTTP 服务
│   ├── ui.html           # 驾驶舱页面
│   ├── config.py         # 配置加载
│   ├── llm.py            # 模型调用
│   ├── logbook.py        # 日志
│   └── persona.md        # 人设（改语气改这里，别动代码）
└── data/feiyu.db         # 队列、已投喂、去重记录（删了等于失忆）
```

---

## 本鱼的建议

1. **先跑一周半自动**，看看它写的回复像不像人，再考虑开全自动。
2. **别把 `max_per_hour` 调到 10 以上**。真人不会一小时回十条 @。
3. **`persona.md` 比提示词工程管用**。觉得语气飘了，改文件里的规矩，不用碰代码。
4. **准备一个备用小号**。真被封了不至于心态爆炸。
5. 这套东西的价值在「发现 + 措辞」，不在「自动发」。自动发那一步，收益很小，风险很大。
