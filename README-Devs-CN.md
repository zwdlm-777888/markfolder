# 马福 · 开发者与 Agent 集成版（中文）

给懂技术的人：接口、权限档位、AGENTS.md 怎么接、审计怎么读。五分钟读完。

## 技术底子

- 后端：Python 标准库 `ThreadingHTTPServer`，绑定 `127.0.0.1:8620`，零第三方依赖（唯一可选 `Send2Trash`，用于清空回收站送系统站）。
- 前端：单文件 `index.html`，CSS `data-theme` 切主题，状态存 `state.json`。
- 引擎：`-NN` 文件拷贝（非 Git），原件物理不可覆盖；保存走"临时文件→fsync→读回校验→原子改名"四步。
- 架构研判：维持零依赖栈，三段演进（v1.x 自家基建 → PyInstaller 分发 → 远期可选 Tauri）；不碰 Electron/FastAPI/纯浏览器。

## 启动

- `python server.py` 或双击 `Start-MarkFolder.vbs`（pythonw 静默＋`--app` 极简窗口）。
- 固定端口 8620；如需改端口，编辑 `server.py` 的 `PORT` 常量。

## 鉴权：两档 token

| 档位 | 载体 | 获取 | 权限 |
|---|---|---|---|
| 人档 human | 浏览器 HttpOnly cookie（`mf_human`） | 正常打开页面自动下发，重启轮换 | 全部接口 |
| agent 档 | 请求头 `X-MaFu-Token: <token>` | 从 `token.json` 读，由人手动发给AI 助手 | 读写；还原/清空/压缩/接入信息 403 |
| 无凭证 | — | — | 只读接口可用，写接口 403 |

**一键接入**：人档 GUI 点「🔗 接入」，复制地址＋agent token＋规程一次发给AI 助手。agent 档自己调 `/api/agent_info` 会被 403（防凭证二次分发）。

## 接口（21 个，完整表见 `standards/api-quickref.md`）

- **只读（R，无凭证）**：`session` `workspace` `state` `usage` `audit` `tree` `file` `raw` `versions` `diff` `trash`
- **写（A/H）**：`open` `new` `save` `delete` `state`(POST) `pick_folder` `browse`
- **仅人档（H）**：`restore` `empty_trash` `compact` `agent_info`

关键约定：
- `new` 的 agent 落点限 `01-新文件专用/`；`save` 基于原件生成 `-NN`，原件不动；`delete` 进 `.trash` 并返回 `{ok,id,orig}`。
- `open` 带 `readonly:true` 进只读模式，所有写接口拦截（`open`/`browse`/`pick_folder` 除外）。
- agent 对 `03-标准/` 的 new/save/delete 一律 403（标准目录铁律）。

## AGENTS.md 怎么接

1. 把 `standards/agent-template.md` 复制进工作区根目录，命名 `AGENTS.md`，填掉 `〔〕` 占位。
2. 同时给AI 助手 `standards/api-quickref.md`（接口）和 `standards/trash-rules.md`（铁律）——规矩和工具两份一起读。
3. 模板三层：**系统兜底层**（服务端保证，声明即可）／**接口纪律层**（只走接口、路径零推断、禁碰名单）／**行为规约层**（计划先行、外科手术式改动、汇报格式）。
4. 置顶句："AI 读到的这些规则，是声明不是防线。"——别把模板当安全边界，边界在服务端。

## 审计日志

- 文件：程序目录 `audit.log`（工作区外），append-only，接口层无改删入口。
- 格式：`时间\t档位(human/agent/无凭证)\t动作\t细节`，一行一操作。
- `/api/audit` 只读展示最近 200 条；`state` 配置变更也记（键值截断，防 base64 撑爆）。
- 拒绝类操作（无凭证写、只读写、回收站越权、标准目录越权、新建越界）也署名留痕。

## 安全模型与边界

- 跨站校验（Host/Origin，只认 127.0.0.1/localhost）、全局写锁（RLock）、路径沙箱（越界 403）、symlink/junction 防护、崩溃恢复读回校验。
- **保护范围＝接口覆盖范围**：不防拿到终端直接碰文件的 AI；本地运行≠安全沙箱。
- shell 绕过是最大软肋：v1.0 用 AGENTS.md 规程＋README 边界声明（A 案 lite）；看门狗/影子备份/NTFS ACL 属 v1.1。

## 状态字段（state.json → ui）

`theme` `lang` `dim` `paper` `firstRun` `versionOpen` `immersive` `compact` `texTc` `texGap` `texW` `texImg` `texCustom` `texImgMode` `texImgAng` `treeW` `verW` 等。11-30 已清 `texImgRot`（1MB 死数据）与 `versionWidth` 死键。

## 发布

仓库名 `MarkFolder`；MIT LICENSE。完整物料见 `standards/` 八件。打包（PyInstaller）与上线（GitHub，先 tag 后发）按发布流程推进。
