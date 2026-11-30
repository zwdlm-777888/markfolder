# 马福接口速查卡（马福标准配套包·件 6）

服务地址 `http://127.0.0.1:8620`，只绑本机。全部接口 21 个。

## 权限档位图例

- **R** ＝ 只读，无凭证可调用
- **A** ＝ agent 可用（请求头带 `X-MaFu-Token: <token>`）
- **H** ＝ 仅人档（浏览器 HttpOnly cookie，agent 调用一律 403）

## 只读接口（R，无凭证可读）

| 接口 | 方法 | 作用 |
|---|---|---|
| `/api/session` | GET | 探测自身档位（human/agent/readonly）与只读态 |
| `/api/workspace` | GET | 当前工作区路径＋只读态 |
| `/api/state` | GET | 界面配置（ui） |
| `/api/usage` | GET | 磁盘占用与版本/回收站告警统计 |
| `/api/audit` | GET | 审计日志最近 200 条（无改删入口） |
| `/api/tree` | GET | 工作区目录树 JSON（**路径唯一可信来源**） |
| `/api/file?p=相对路径` | GET | 读文件文本 |
| `/api/raw?p=相对路径` | GET | 原样文件（图片等） |
| `/api/versions?p=相对路径` | GET | 某文件的版本链 |
| `/api/diff?p1=&p2=` | GET | 两版本行级对比 |
| `/api/trash` | GET | 回收站清单 |

## 写接口（需凭证）

| 接口 | 方法 | 档位 | 作用 |
|---|---|---|---|
| `/api/open` | POST `{path, readonly?}` | A/H | 打开工作区；`readonly:true` 进只读模式 |
| `/api/new` | POST `{p, content}` | A/H | 新建（v0）；**agent 只落 `01-新文件专用/`** |
| `/api/save` | POST `{p, content}` | A/H | 版本化保存→生成 `-NN` 新文件，原件不动 |
| `/api/delete` | POST `{p}` | A/H | 移入程序回收站；返回 `{ok,id,orig}` |
| `/api/state` | POST `{ui:{...}}` | A/H | 改界面配置（记审计） |
| `/api/pick_folder` | POST `{initial?}` | A/H | 弹系统文件夹选择框（人档 GUI 用） |
| `/api/browse` | POST `{path?}` | A/H | 内置文件夹浏览器（列盘符/子目录） |

## 人档专属接口（H，agent 调用 403）

| 接口 | 方法 | 作用 |
|---|---|---|
| `/api/restore` | POST `{id}` | 从回收站还原（冲突自动改名） |
| `/api/empty_trash` | POST `{}` | 清空程序回收站→送系统回收站 |
| `/api/compact` | POST `{p, keep?}` | 压缩历史：保留原件+最近 keep 版，旧版进回收站 |
| `/api/agent_info` | GET | 一键接入信息（地址＋agent token＋规程），仅人档 |

## 铁律速记

1. **保护范围＝接口覆盖范围**——不防拿到终端直接碰文件的 AI（见 README 第一屏）。
2. 无凭证/错 token 的写操作一律 403；只读接口照常可读。
3. `03-标准/` agent 只读；`01-新文件专用/` 是 agent 新建唯一落点。
4. 还原/清空/压缩人专属——回收站权限不对称是马福的命。
5. 一切写操作进审计，按档位署名。
6. 只读模式下所有写接口拦截（`open`/`browse`/`pick_folder` 除外，用于退出只读与浏览）。
