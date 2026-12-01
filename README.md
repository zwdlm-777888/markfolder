# MarkFolder（马福）

**第一个把安全管线做成本体而非外挂的本地文档工作台。**
**The first local document workstation with the safety pipeline built in, not bolted on.**

> 每次保存自动生成新文件、原件永不覆盖（全自动、零手动）＋三段式回收站（还原/清空只有人能做）。
> Every save creates a new file — the original is never overwritten (fully automatic, zero manual steps) — plus a three-stage recycle bin (only humans can restore or empty it).

**保护范围＝接口覆盖范围**：马福保证的是"通过它接口做的操作"安全——不防已经拿到终端、能直接碰文件的 AI。本地运行指数据不上传，不是安全沙箱。防 AI 误操作 ≠ 防病毒/管理员篡改/磁盘物理损坏。
**Protection scope = interface coverage**: MarkFolder secures operations made *through its interfaces*. It does not defend against an AI that already has terminal access and can touch files directly. "Local" means no uploads — it is not a security sandbox. Guarding against AI mistakes ≠ guarding against viruses, admin tampering, or disk failure.

---

## 中文

### 为什么做

AI 助手帮你改文件时，最怕两件事：原件被覆盖、删了找不回。马福把这两条做成了引擎的本体——不是靠提示词请 AI 小心，而是服务端强制：

1. **保存即版本**：改完保存，原件不动，同文件夹生成 `-01`、`-02` 递增新文件，历史全在文件夹里看得见。
2. **三段回收站**：删除进 `.trash`（可还原）→ 人点清空送系统回收站（还能捞）→ 系统回收站清空才真删。还原/清空 agent 调用一律 403。
3. **标准目录只读**：`03-标准/` 的规矩文件，AI 只能读不能写；新建只落 `01-新文件专用/`。
4. **一切可追溯**：每次写操作进审计日志，按人/agent 档位署名。
5. **零依赖、不出本机**：Python 标准库＋单文件前端，端口只绑 `127.0.0.1`。

### 快速开始

双击 `Start-MarkFolder.vbs`（静默启动、无黑窗、`--app` 极简窗口），浏览器开 `http://127.0.0.1:8620`，点右上角「📂 加载文件夹」选一个文件夹即可。拒绝任何联网与账号。
   端口冲突：若 8620 被其他程序占用，启动会失败——用
   `netstat -ano | findstr 8620` 找到占用进程结束它，或改用
   其他端口：`set MARKFOLDER_PORT=8621` 后再运行启动脚本。

### 给 AI 助手

工作区放一份 `AGENTS.md`（模板在 `standards/agent-template.md`），接口速查在 `standards/api-quickref.md`，回收站铁律在 `standards/trash-rules.md`。写接口带 `X-MaFu-Token` 请求头；GUI「🔗 接入」按钮一键复制接入信息。

### 和 Doc77 相比

| | 马福 | Doc77 |
|---|---|---|
| 审批 | 零审批，接口即管线 | 人守审批 |
| 原件 | 永不覆盖 | 可被覆盖 |
| 回收站 | 三段式，还原/清空仅人 | 单层 |

同类做到哪、马福补齐哪——不夸大，只补位。

### 不做线

全文搜索、双链、多端同步、插件、团队权限、大文件（视频/模型）、重命名接口、守护进程均不做。

### 维护承诺

最低更新频率：**每月至少一次**（问题修复或小功能），重大变更另行发版说明。 issue/反馈看到就回，修不修、怎么修由作者定——这是自用优先的小工具。

### v1.1.0 更新（2026-12-01）

- 适配更多电脑：启动器 exe 优先／系统 Python 兜底，零硬编码路径；窄屏与高 DPI 适配
- 大文件夹加载完整：节点上限 20 万/32 层，超限标 truncated 不丢夹
- 新增"清"按钮：一键清除已加载文件夹
- 全屏体验修复：对比栏全屏可拖分割、全屏不再自动跳回、对比态跨全屏保持；对比栏新增"本栏全屏/恢复"按钮
- 英文界面下鼠标提示全部转英文（40+ 条）
- 界面图标全尺寸重制，任务栏清晰显示

### 界面截图

| | |
|---|---|
| ![主界面](界面截图/01-主界面-文件夹树与阅读.png) | ![版本化保存](界面截图/02-版本化保存-版本列表.png) |
| ![版本对比](界面截图/03-版本对比-侧栏模式.png) | ![三层回收站](界面截图/05-三层回收站.png) |
| ![Agent接入](界面截图/13-Agent接入说明-空屏全段.png) | ![英文界面](界面截图/07-英文界面-EN.png) |

完整截图 13 张见 [`界面截图/`](界面截图/)。

---

## English

### Why

When an AI assistant edits your files, the two real risks are: the original gets overwritten, and deletions can't be recovered. MarkFolder makes both guarantees part of the engine itself — not a prompt asking the AI to be careful, but server-enforced:

1. **Save = version**: saving leaves the original untouched and creates `-01`, `-02`, … new files in the same folder. Full history stays visible.
2. **Three-stage bin**: delete → `.trash` (restorable) → human-only empty → OS recycle bin (still recoverable) → permanent. Restore/empty return 403 for agents.
3. **Standards are read-only**: `03-standard/` holds the rules — AI can read, not write. New files land only in `01-new-files/`.
4. **Fully auditable**: every write is logged with a human/agent role tag.
5. **Zero dependencies, no egress**: Python standard library + single-file frontend, bound to `127.0.0.1` only.

### Quick start

Double-click `Start-MarkFolder.vbs` (silent, no console, minimal `--app` window), open `http://127.0.0.1:8620`, click "📂 Load folder" and pick a folder. No network calls, no accounts.
   Port conflict: if 8620 is taken by another program, startup fails —
   find and close it via `netstat -ano | findstr 8620`, or switch ports:
   `set MARKFOLDER_PORT=8621` before running the launcher.

### For AI agents

Drop an `AGENTS.md` in the workspace (template in `standards/agent-template.md`), see `standards/api-quickref.md` for endpoints and `standards/trash-rules.md` for the recycle-bin rule. Write calls use the `X-MaFu-Token` header; the GUI "🔗 Connect" button copies a ready-to-send onboarding snippet.

### Compared with Doc77

| | MarkFolder | Doc77 |
|---|---|---|
| Approval | None — the interface is the pipeline | Human-gated |
| Originals | Never overwritten | Can be overwritten |
| Recycle bin | Three stages, restore/empty human-only | Single layer |

We fill gaps others leave — no exaggeration, just coverage.

### Out of scope

Full-text search, backlinks, multi-device sync, plugins, team permissions, large files (video/models), a rename endpoint, and a daemon are not included.

### Maintenance

Minimum update cadence: **at least once a month** (bug fixes or small features); major changes get their own release notes.

### v1.1.0 (2026-12-01)

- Broader compatibility: launcher prefers the bundled exe, falls back to system Python; no hardcoded paths; narrow-screen and high-DPI support
- Large folders load completely: 200k-node / 32-level cap with `truncated` markers instead of dropped subtrees
- New "Clear" button to unload the current folder
- Fullscreen fixes: diff pane splitter draggable in fullscreen, no more random exits, diff state survives fullscreen; new "pane fullscreen/restore" button
- All tooltips localized to English (40+ entries)
- Full-size app icon rebuilt for a crisp taskbar

---

### 支持 / Support

如果马福帮到了你，欢迎请作者喝杯咖啡 ☕
If MarkFolder helps you, feel free to buy the author a coffee ☕

<p align="center"><img src="界面截图/微信打赏码.png" alt="微信打赏 / WeChat donation QR" width="260"></p>

---

MIT License · Repository: `MarkFolder` · Python standard library + single-file frontend
