# -*- coding: utf-8 -*-
"""MarkFolder（马福）——本地文档项目台后端 v1.1.0
浏览目录树 → 读 md → 编辑生成版本新文件 → 程序回收站 → 系统回收站
纯本地服务，文件不出本机。

v1.0 地基硬化（保持原有 9 接口不变，只增不减）：
- 本地跨站校验（Host / Origin）
- 审计日志（写程序目录、append-only、接口层无改删入口）
- 全局写锁（串行化写操作）
- 新建文件接口（v0 起点，重名自动加 -01）
- 版本链 / 版本 diff 接口
- UI 状态持久化（theme/lang/paper 等，走 state.json）
- token 轻鉴权（11-30 补）：人档 cookie / agent 档 header；无 token 只读；
  还原/清空仅人档。GUI 打开页面时服务端下发 HttpOnly cookie，天然带人档凭证。
- 只读模式（11-30 补）：/api/open 可带 readonly:true，写接口全部拦截。
- 自动退出（11-30 补）：前端心跳停止 75 秒后服务自动退出；人档可点「退出」按钮立即退出。
  避免关掉浏览器窗口后旧进程残留占 8620 端口，导致下次启动仍是旧版本。
"""
import difflib
import json
import os
import queue
import re
import secrets
import shutil
import threading
import time
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

try:
    from send2trash import send2trash
    HAS_S2T = True
except ImportError:
    HAS_S2T = False

# ---- exe 单文件版路径基准（PyInstaller）：数据随 exe 走，资源在解包目录 ----
import sys as _sys
if getattr(_sys, "frozen", False):
    HERE = os.path.dirname(os.path.abspath(_sys.executable))     # state/audit/token 落 exe 旁
    RES = getattr(_sys, "_MEIPASS", HERE)                        # index.html 内嵌资源目录
    if _sys.stdout is None: _sys.stdout = open(os.devnull, "w")  # --noconsole 下 print 防崩
    if _sys.stderr is None: _sys.stderr = open(os.devnull, "w")
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    RES = HERE
PORT = int(os.environ.get("MARKFOLDER_PORT", "8620"))            # 测试/多开可用环境变量换端口
STATE_FILE = os.path.join(HERE, "state.json")
AUDIT_FILE = os.path.join(HERE, "audit.log")   # 程序目录（工作区外）
TOKEN_FILE = os.path.join(HERE, "token.json")  # agent 档 token（东哥手发，持久化）
TRASH_NAME = ".trash"
NEW_DIR = "01-新文件专用"                        # AI 新建落点（定稿）
STD_DIR = "03-标准"                             # 规矩目录：人可改、agent 只读（标准目录铁律）
WRITE_LOCK = threading.RLock()                  # 全局写锁（可重入：save_state 内嵌在写接口里）
_LAST_BEAT = time.time()                        # 最近一次前端心跳（无人则自动退出，防旧进程占端口）
BEAT_TIMEOUT = 75                               # 心跳超时秒数（前端每 20s 一跳，留 3 跳余量）
# 磁盘告警阈值（v1.0 人工按钮配套；自动分层压缩进 roadmap）
WARN_VERSION_COUNT = 200                        # 版本文件数超过此值提示
WARN_VERSION_BYTES = 200 * 1024 * 1024          # 版本占用超过 200MB 提示
WARN_TRASH_BYTES = 100 * 1024 * 1024            # 回收站占用超过 100MB 提示

# ---- token 轻鉴权 ----
# 人档 token：每次启动轮换，只通过 HttpOnly cookie 下发给浏览器 GUI，不落盘。
# agent 档 token：持久化在 token.json，由东哥手发给AI 助手，AI 助手走 X-MaFu-Token header。
# 权限：无/错 token = 只读；两档均可读写；restore / empty_trash 仅人档。
HUMAN_TOKEN = secrets.token_hex(24)
AGENT_TOKEN = ""
COOKIE_NAME = "mf_human"


def load_agent_token():
    """读取/生成 agent 档 token（持久化，供东哥手发）。"""
    global AGENT_TOKEN
    try:
        if os.path.exists(TOKEN_FILE):
            data = json.load(open(TOKEN_FILE, "r", encoding="utf-8"))
            AGENT_TOKEN = data.get("agent_token", "")
    except Exception:
        pass
    if not AGENT_TOKEN:
        AGENT_TOKEN = secrets.token_hex(24)
        try:
            json.dump({"agent_token": AGENT_TOKEN,
                       "note": "马福 agent 档 token——由东哥手发给AI 助手；请求头 X-MaFu-Token 带上。勿外传。"},
                      open(TOKEN_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        except Exception:
            pass

# 打包/展示时剔除的垃圾
JUNK_DIRS = {"__pycache__", ".git", ".trash", "node_modules", ".vscode",
             "$RECYCLE.BIN", "System Volume Information", ".idea"}
JUNK_FILE_PAT = re.compile(r"(\.bak$|\.tmp$|^_part_|^_seg_|^_probe|^state\.json$|^~\$)")

STATE = {"workspace": None, "ui": {}}
# 11-30 口径收敛：dim 72→28（对齐前端 DIM=28 默认，全新启动不再偏浓）；
# 删 versionWidth 死键（前端读的是 verW/treeW，此键从未被读，11-30 前为遗留）。
UI_DEFAULTS = {"theme": "titanium", "lang": "zh", "dim": 28, "paper": "", "firstRun": True,
               "versionOpen": False, "immersive": False}


def load_state():
    global STATE
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                STATE = json.load(f)
        except Exception:
            STATE = {"workspace": None, "ui": {}}
    ui = STATE.setdefault("ui", {})
    STATE.setdefault("readonly", False)   # 只读模式：/api/open readonly:true 置位
    for k, v in UI_DEFAULTS.items():
        ui.setdefault(k, v)


def save_state():
    with WRITE_LOCK:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(STATE, f, ensure_ascii=False, indent=2)


def workspace():
    ws = STATE.get("workspace")
    if not ws or not os.path.isdir(ws):
        return None
    return ws


def audit(action, who="人", detail=""):
    """append-only 审计：谁 / 何时 / 动作 / 细节。接口层不提供改删入口。"""
    try:
        line = "%s\t%s\t%s\t%s\n" % (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), who, action, detail)
        with open(AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass  # 审计失败不影响主流程


def safe_path(rel):
    """把相对路径解析成工作区内的绝对路径，越界一律拒绝。
    追加防护：显式拒绝符号链接 / junction（含路径中有链接节点）。"""
    ws = workspace()
    if not ws:
        raise PermissionError("未打开工作区")
    root = os.path.realpath(ws)
    p = os.path.realpath(os.path.join(root, rel))
    if p != root and not p.startswith(root + os.sep):
        raise PermissionError("路径越界")
    # 逐段检查链接节点
    cur = root
    for seg in os.path.relpath(p, root).split(os.sep):
        if seg in (".", ""):
            continue
        cur = os.path.join(cur, seg)
        if os.path.islink(cur) or (hasattr(os.path, "isjunction") and os.path.isjunction(cur)):
            raise PermissionError("拒绝符号链接 / junction 路径")
    return p


def rel_of(abs_path):
    ws = os.path.realpath(workspace())
    return os.path.relpath(abs_path, ws).replace("\\", "/")


def is_std_path(rel):
    """判断相对路径是否落在标准目录（03-标准/）内。
    走 safe_path 做规范化和越界/链接防护，避免 ../ 绕过。rel 为空返回 False。"""
    if not rel:
        return False
    try:
        p = safe_path(rel)
    except PermissionError:
        return False
    r = rel_of(p).replace("\\", "/")
    return r == STD_DIR or r.startswith(STD_DIR + "/")


def is_new_dir(rel):
    """判断相对路径是否落在 AI 新建专用目录（01-新文件专用/）内。走 safe_path 规范化防绕过。"""
    if not rel:
        return False
    try:
        p = safe_path(rel)
    except PermissionError:
        return False
    r = rel_of(p).replace("\\", "/")
    return r == NEW_DIR or r.startswith(NEW_DIR + "/")


def build_tree(root, max_depth=32, max_nodes=200000):
    """递归目录树，滤垃圾。返回 {"name","path","type","children"} 节点。

    D2 修复（11-30 东哥"有些文件夹加载不完整"）：
    旧版 max_depth=8/max_nodes=6000，超限即 `return None` 把整个目录连同其子树丢掉，
    前端表现为文件夹凭空消失/加载不全。现在：
      1) 上限大幅提高（32 层 / 20 万节点），覆盖真实项目；
      2) 真超限时不再丢整夹——保留目录节点并标 truncated=true，前端提示"内容过多"，
         文件夹本身仍可见，不再"不完整"。
    """
    counter = {"n": 0}

    def scan(d, depth):
        node = {"name": os.path.basename(d) or d, "path": rel_of(d),
                "type": "dir", "children": []}
        counter["n"] += 1
        if depth > max_depth or counter["n"] > max_nodes:
            node["truncated"] = True
            return node
        try:
            entries = sorted(os.scandir(d), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return node
        for e in entries:
            if counter["n"] > max_nodes:
                node["truncated"] = True
                break
            name = e.name
            if e.is_dir(follow_symlinks=False):
                if name in JUNK_DIRS or name.startswith("."):
                    continue
                node["children"].append(scan(e.path, depth + 1))
            else:
                if JUNK_FILE_PAT.search(name) or name.startswith("."):
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                counter["n"] += 1
                node["children"].append({
                    "name": name, "path": rel_of(e.path), "type": "file",
                    "size": st.st_size, "mtime": int(st.st_mtime)})
        return node

    return scan(root, 0)


def versioned_name(dir_path, filename):
    """《方案.md》→《方案-01.md》；已有 -01 则顺延 -02。"""
    stem, ext = os.path.splitext(filename)
    m = re.match(r"^(.*)-(\d+)$", stem)
    if m:
        stem = m.group(1)
    max_n = 0
    pat = re.compile(r"^" + re.escape(stem) + r"-(\d+)" + re.escape(ext) + r"$")
    for e in os.scandir(dir_path):
        mm = pat.match(e.name)
        if mm:
            max_n = max(max_n, int(mm.group(1)))
    return "%s-%02d%s" % (stem, max_n + 1, ext)


def version_chain(path):
    """返回某文件的版本链（同目录同 stem 的 -NN 系列 + 原件）。"""
    d = os.path.dirname(path)
    name = os.path.basename(path)
    stem, ext = os.path.splitext(name)
    m = re.match(r"^(.*)-\d+$", stem)
    base = m.group(1) if m else stem
    pat = re.compile(r"^" + re.escape(base) + r"(-\d+)?" + re.escape(ext) + r"$")

    def ver_key(fn):
        s, _ = os.path.splitext(fn)
        mm = re.match(r"^" + re.escape(base) + r"-(\d+)$", s)
        return 0 if fn == base + ext else (int(mm.group(1)) if mm else 0)

    items = []
    for e in os.scandir(d):
        if pat.match(e.name):
            st = e.stat()
            items.append({"name": e.name, "path": rel_of(e.path), "size": st.st_size,
                          "mtime": int(st.st_mtime), "v": ver_key(e.name)})
    items.sort(key=lambda x: x["v"])
    return {"base": base, "ext": ext, "versions": items}


def compact_versions(path, keep):
    """人工压缩历史（人专属）：保留原件 + 最近 keep 个版本，更早的中间版本移进回收站（可还原）。
    原件（v=0）永不进回收站；keep 至少 1。返回被压缩的绝对路径列表。
    注意：调用方须持 WRITE_LOCK，且已确认调用者是人档。"""
    chain = version_chain(path)
    items = chain["versions"]
    # 原件 v=0 必留；其余按 v 排序取最近 keep 个保留
    originals = [x for x in items if x["v"] == 0]
    numbered = [x for x in items if x["v"] > 0]
    keep = max(1, int(keep))
    keep_set = {x["path"] for x in numbered[-keep:]}
    doomed = [x for x in numbered if x["path"] not in keep_set]
    trash_dir = os.path.join(workspace(), TRASH_NAME)
    os.makedirs(trash_dir, exist_ok=True)
    meta = trash_meta()
    moved = []
    for it in doomed:
        src = os.path.join(workspace(), it["path"].replace("/", os.sep))
        if not os.path.isfile(src):
            continue
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + os.path.basename(src)
        dest = os.path.join(trash_dir, stamp)
        shutil.move(src, dest)
        meta["items"].append({"id": stamp, "name": os.path.basename(src),
                              "orig": it["path"], "time": int(time.time()),
                              "is_dir": False, "via": "压缩历史"})
        moved.append(it["path"])
    if moved:
        write_trash_meta(meta)
    return moved


def workspace_usage():
    """统计工作区占用，供磁盘告警。只读，不写任何文件。"""
    ws = workspace()
    if not ws:
        return None
    root = os.path.realpath(ws)
    total = ver_count = ver_bytes = trash_bytes = 0
    for dirpath, dirnames, filenames in os.walk(root):
        # 不跟随符号链接/junction，避免绕出工作区
        dirnames[:] = [d for d in dirnames if d not in JUNK_DIRS and not os.path.islink(os.path.join(dirpath, d))]
        in_trash = os.path.realpath(dirpath).startswith(os.path.realpath(os.path.join(root, TRASH_NAME)) + os.sep)
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                continue
            total += sz
            if in_trash:
                trash_bytes += sz
            elif re.match(r"^.*-\d+$", os.path.splitext(fn)[0]):
                ver_count += 1
                ver_bytes += sz
    warn = []
    if ver_count > WARN_VERSION_COUNT:
        warn.append("版本文件 %d 个（阈值 %d），建议用「压缩历史」清理旧版本" % (ver_count, WARN_VERSION_COUNT))
    if ver_bytes > WARN_VERSION_BYTES:
        warn.append("版本占用 %.0f MB（阈值 200MB）" % (ver_bytes / 1024 / 1024))
    if trash_bytes > WARN_TRASH_BYTES:
        warn.append("回收站占用 %.0f MB（阈值 100MB），可清空" % (trash_bytes / 1024 / 1024))
    return {"total": total, "versionCount": ver_count, "versionBytes": ver_bytes,
            "trashBytes": trash_bytes, "warn": warn}


def read_text(path):
    """先 utf-8，失败退 gbk，再失败退 latin-1 兜底。"""
    raw = open(path, "rb").read()
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _local_only(self):
        """本地跨站校验：Host 必须是 127.0.0.1/localhost；Origin 若存在必须同源。"""
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if host not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        if origin:
            o = origin.lower().rstrip("/")
            if not (o.startswith("http://127.0.0.1") or o.startswith("http://localhost")):
                return False
        return True

    def _role(self):
        """判定调用者档位：human（浏览器 cookie）/ agent（header token）/ None（无凭证=只读）。
        agent 档 token 与浏览器 cookie 都通过才认人档；header 优先给 agent。"""
        tok = (self.headers.get("X-MaFu-Token") or "").strip()
        if tok and secrets.compare_digest(tok, AGENT_TOKEN):
            return "agent"
        raw = self.headers.get("Cookie") or ""
        try:
            c = SimpleCookie()
            c.load(raw)
            if COOKIE_NAME in c and secrets.compare_digest(c[COOKIE_NAME].value, HUMAN_TOKEN):
                return "human"
        except Exception:
            pass
        return None

    def _deny_readonly(self):
        """只读模式下拒绝写操作。"""
        return bool(STATE.get("readonly"))

    def _send(self, code, data, ctype="application/json; charset=utf-8"):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8") if not isinstance(data, bytes) else data
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        if n:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        return {}

    def do_GET(self):
        if not self._local_only():
            return self._send(403, {"error": "拒绝跨站访问"})
        u = urlparse(self.path)
        route = unquote(u.path)
        try:
            if route == "/api/beat":
                # 前端心跳：证明还有窗口开着。只读无害，任意档位都能报。
                global _LAST_BEAT
                _LAST_BEAT = time.time()
                return self._send(200, {"ok": True})
            if route in ("/", "/index.html"):
                return self._serve_page(os.path.join(RES, "index.html"))
            if route == "/favicon.ico":
                # 12-01 东哥：--app 窗口的任务栏/左上角图标取页面 favicon——
                # 不下发的话 Chrome 显示默认地球标。文件内嵌进 exe（datas）。
                try:
                    ico = open(os.path.join(RES, "favicon.ico"), "rb").read()
                    return self._send(200, ico, "image/x-icon")
                except OSError:
                    return self._send(404, {"error": "no favicon"})
            if route == "/api/session":
                # 前端探测档位与只读态（只读接口，无凭证也能问）
                return self._send(200, {"role": self._role() or "readonly",
                                        "readonly": bool(STATE.get("readonly"))})
            if route == "/api/agent_info":
                # 一键接入：只认人档 cookie，返回地址+agent token+接入规程。
                # agent 档不许调——防止AI 助手拿到整包后二次分发凭证。
                if self._role() != "human":
                    return self._send(403, {"error": "仅人档可获取接入信息"})
                endpoint = "http://127.0.0.1:%d" % PORT
                text = (
                    "MarkFolder（马福）接入信息\n"
                    "地址: %s\n"
                    "凭证: 请求头 X-MaFu-Token: %s\n"
                    "规程:\n"
                    "1. 只读接口（tree/file/versions/diff/trash/audit）可直接读；\n"
                    "2. 写接口（new/save/delete）带上述请求头即可；\n"
                    "3. agent 档新建只落 01-新文件专用/（唯一落点），落到别处一律 403；\n"
                    "4. 还原 restore / 清空 empty_trash / 压缩 history 是人档专属，agent 档调用一律 403；\n"
                    "5. 03-标准/ 为规矩目录，agent 档只读——new/save/delete 落到该目录一律 403；\n"
                    "6. 所有写操作进审计日志，按档位署名；\n"
                    "7. 文件不出本机，端口只绑 127.0.0.1。\n"
                ) % (endpoint, AGENT_TOKEN)
                return self._send(200, {"text": text, "endpoint": endpoint, "token": AGENT_TOKEN})
            if route == "/api/front":
                # 打开内置弹窗时前端调用：把整个程序窗口拉到前台。
                # 只读无害操作（只改窗口 Z 序，不碰文件），本地校验已在入口做。
                ok, why = bring_window_to_front()
                return self._send(200, {"ok": ok, "detail": why})
            if route == "/api/workspace":
                return self._send(200, {"workspace": STATE.get("workspace"),
                                        "readonly": bool(STATE.get("readonly"))})
            if route == "/api/usage":
                # 磁盘占用与告警（只读接口，无凭证也能问）
                return self._send(200, workspace_usage() or {"warn": []})
            if route == "/api/state":
                return self._send(200, {"ui": STATE.get("ui", {})})
            if route == "/api/audit":
                # 只读展示最近 200 条（人档 GUI 用，无改删入口）
                lines = []
                if os.path.exists(AUDIT_FILE):
                    with open(AUDIT_FILE, "r", encoding="utf-8") as f:
                        lines = f.readlines()[-200:]
                return self._send(200, {"lines": [l.rstrip("\n") for l in lines]})
            if route == "/api/tree":
                ws = workspace()
                if not ws:
                    return self._send(200, {"tree": None})
                return self._send(200, {"tree": build_tree(ws)})
            if route == "/api/file":
                p = safe_path(parse_qs(u.query).get("p", [""])[0])
                if not os.path.isfile(p):
                    return self._send(404, {"error": "文件不存在"})
                st = os.stat(p)
                return self._send(200, {"name": os.path.basename(p), "path": rel_of(p),
                                        "content": read_text(p), "size": st.st_size,
                                        "mtime": int(st.st_mtime)})
            if route == "/api/versions":
                p = safe_path(parse_qs(u.query).get("p", [""])[0])
                if not os.path.isfile(p):
                    return self._send(404, {"error": "文件不存在"})
                return self._send(200, version_chain(p))
            if route == "/api/diff":
                q = parse_qs(u.query)
                p1 = safe_path(q.get("p1", [""])[0])
                p2 = safe_path(q.get("p2", [""])[0])
                a = read_text(p1).splitlines()
                b = read_text(p2).splitlines()
                sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
                rows = []
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag == "equal":
                        for k in range(i2 - i1):
                            rows.append([" ", a[i1 + k], a[i1 + k]])
                    elif tag == "replace":
                        for k in range(max(i2 - i1, j2 - j1)):
                            x = a[i1 + k] if i1 + k < i2 else ""
                            y = b[j1 + k] if j1 + k < j2 else ""
                            rows.append(["~", x, y])
                    elif tag == "delete":
                        for k in range(i1, i2):
                            rows.append(["-", a[k], ""])
                    elif tag == "insert":
                        for k in range(j1, j2):
                            rows.append(["+", "", b[k]])
                return self._send(200, {"rows": rows})
            if route == "/api/raw":
                p = safe_path(parse_qs(u.query).get("p", [""])[0])
                if not os.path.isfile(p):
                    return self._send(404, {"error": "not found"})
                ext = os.path.splitext(p)[1].lower()
                ct = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                      ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
                      ".ico": "image/x-icon", ".pdf": "application/pdf"}.get(ext, "application/octet-stream")
                return self._serve_file(p, ct)
            if route == "/api/trash":
                return self._send(200, {"items": trash_list()})
            return self._send(404, {"error": "未知接口"})
        except PermissionError as e:
            return self._send(403, {"error": str(e)})
        except Exception as e:
            return self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    def do_POST(self):
        if not self._local_only():
            return self._send(403, {"error": "拒绝跨站访问"})
        u = urlparse(self.path)
        route = unquote(u.path)
        try:
            # ---- token 闸门：写接口必须带有效凭证 ----
            role = self._role()
            if role is None:
                audit("拒绝无凭证写", who="无凭证", detail=route)
                return self._send(403, {"error": "只读状态：写操作需有效凭证（浏览器请正常打开页面，AI 助手请在请求头带 X-MaFu-Token）"})
            if self._deny_readonly() and route not in ("/api/pick_folder", "/api/browse", "/api/open", "/api/exit"):
                audit("拒绝只读模式写", who=role, detail=route)
                return self._send(403, {"error": "工作区处于只读模式，写操作已被拒绝"})
            if route in ("/api/restore", "/api/empty_trash") and role != "human":
                audit("拒绝 agent 档回收站管理", who=role, detail=route)
                return self._send(403, {"error": "还原/清空回收站仅人档可用（回收站铁律）"})
            if route == "/api/compact" and role != "human":
                audit("拒绝 agent 档压缩历史", who=role, detail=route)
                return self._send(403, {"error": "压缩历史仅人档可用（v1.0 人工按钮，人专属）"})
            if route == "/api/exit":
                # 退出整个程序：人档专属（agent 档不能关掉人的工作台）。
                # 只读模式下也允许——退出不是写文件操作。
                if role != "human":
                    audit("拒绝 agent 档退出程序", who=role, detail=route)
                    return self._send(403, {"error": "退出程序仅人档可用"})
                audit("退出程序", who=role, detail="人档主动关闭马福")
                self._send(200, {"ok": True})
                threading.Thread(target=_delayed_exit, daemon=True, name="exit").start()
                return
            body = self._body()
            # ---- 标准目录铁律：agent 档对 03-标准/ 只读，禁止 new/save/delete ----
            if role == "agent" and route in ("/api/new", "/api/save", "/api/delete"):
                if is_std_path(body.get("p", "")):
                    audit("拒绝 agent 档写标准目录", who=role, detail=route + " " + body.get("p", ""))
                    return self._send(403, {"error": "03-标准 为规矩目录，agent 档只读（标准目录铁律）"})
            # ---- 新建落点铁律：agent 档新建只落 01-新文件专用/ ----
            if role == "agent" and route == "/api/new":
                if not is_new_dir(body.get("p", "")):
                    audit("拒绝 agent 档新建越界落点", who=role, detail=body.get("p", ""))
                    return self._send(403, {"error": "agent 档新建只落 %s/（唯一落点）；人档在 GUI 不受此限" % NEW_DIR})
            if route == "/api/pick_folder":
                # 弹系统原生文件夹选择框（阅见同款 tkinter 机制）。阻塞此 HTTP 线程直到选完/取消。
                initial = body.get("initial", "")
                p = pick_folder_win(initial)
                return self._send(200, {"path": p})
            if route == "/api/browse":
                # 内置文件夹浏览器：path 为空列盘符，否则列该目录下的子文件夹。
                # 纯本地文件枚举，不弹系统窗口 → pythonw 后台进程也能稳定工作。
                req = (body.get("path") or "").strip()
                items = []
                cur = ""
                if not req:
                    # 列盘符
                    drives = []
                    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                        d = letter + ":\\"
                        if os.path.exists(d):
                            drives.append({"name": d, "path": d, "is_dir": True})
                    items = drives
                    cur = ""
                else:
                    p = os.path.abspath(req)
                    if not os.path.isdir(p):
                        return self._send(400, {"error": "目录不存在"})
                    cur = p.replace("\\", "/")
                    try:
                        for e in os.scandir(p):
                            if e.name.startswith(".") or e.name in JUNK_DIRS:
                                continue
                            if e.is_dir(follow_symlinks=False):
                                items.append({"name": e.name,
                                              "path": e.path.replace("\\", "/"),
                                              "is_dir": True})
                        items.sort(key=lambda x: x["name"].lower())
                    except PermissionError:
                        pass
                return self._send(200, {"cur": cur, "items": items})
            if route == "/api/open":
                path = os.path.realpath(body.get("path", ""))
                if not os.path.isdir(path):
                    return self._send(400, {"error": "目录不存在"})
                ro = bool(body.get("readonly", False))
                with WRITE_LOCK:
                    STATE["workspace"] = path
                    STATE["readonly"] = ro
                    save_state()
                audit("打开工作区", who=role, detail=path + ((" [只读]" if ro else " [可写]")))
                return self._send(200, {"workspace": path, "readonly": ro})
            if route == "/api/state":
                patch = body.get("ui", {})
                with WRITE_LOCK:
                    STATE.setdefault("ui", {}).update(patch)
                    save_state()
                # 一切写操作可追溯：界面配置变更也记审计（值截断，避免 base64 死数据撑爆日志）
                detail = ", ".join("%s=%s" % (k, str(v)[:40]) for k, v in patch.items())
                audit("修改界面配置", who=role, detail=detail[:500])
                return self._send(200, {"ui": STATE["ui"]})
            if route == "/api/new":
                """新建文件：v0 起点（原名直落），重名自动 -01 递增，不静默覆盖。
                崩溃恢复四步（11-30 补齐，对齐 save）：临时文件 → fsync → 读回校验 → 原子改名。"""
                rel_p = body.get("p", "")
                content = body.get("content", "")
                d = os.path.dirname(safe_path(rel_p)) if rel_p else workspace()
                name = os.path.basename(rel_p) or "新建文件.md"
                if not os.path.exists(os.path.join(d, name)):
                    final = name
                else:
                    final = versioned_name(d, name)
                dest = os.path.join(d, final)
                os.makedirs(d, exist_ok=True)
                tmp = os.path.join(d, "_part_" + final)
                with WRITE_LOCK:
                    try:
                        with open(tmp, "w", encoding="utf-8", newline="") as f:
                            f.write(content)
                            f.flush()
                            os.fsync(f.fileno())
                        # 读回校验：写对了才算数
                        with open(tmp, "r", encoding="utf-8", newline="") as f:
                            check = f.read()
                        if check != content:
                            raise IOError("写回校验不一致")
                        os.replace(tmp, dest)   # 原子落位，半截文件不会出现在目标名
                    except Exception:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                        raise
                audit("新建", who=role, detail=rel_of(dest))
                return self._send(200, {"created": rel_of(dest), "v": 0})
            if route == "/api/save":
                """版本化保存：不改原件，同文件夹生成 -NN 新文件。
                崩溃恢复：临时文件 → fsync → 读回校验 → 原子改名 → 审计。校验不过原件不动。"""
                p = safe_path(body.get("p", ""))
                if not os.path.isfile(p):
                    return self._send(400, {"error": "原件不存在，只能基于已有文件生成新版本"})
                d = os.path.dirname(p)
                with WRITE_LOCK:
                    new_name = versioned_name(d, os.path.basename(p))
                    new_path = os.path.join(d, new_name)
                    content = body.get("content", "")
                    enc = "utf-8"
                    try:
                        open(p, "rb").read().decode("utf-8")
                    except UnicodeDecodeError:
                        enc = "gbk"
                    tmp = os.path.join(d, "_part_" + new_name)
                    try:
                        with open(tmp, "w", encoding=enc, newline="") as f:
                            f.write(content)
                            f.flush()
                            os.fsync(f.fileno())
                        # 读回校验：写对了才算数（总管的执行纪律）
                        with open(tmp, "r", encoding=enc, newline="") as f:
                            check = f.read()
                        if check != content:
                            raise IOError("写回校验不一致")
                        os.replace(tmp, new_path)
                    except Exception:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                        raise
                    audit("版本化保存", who=role, detail="%s → %s" % (rel_of(p), rel_of(new_path)))
                return self._send(200, {"saved": rel_of(new_path)})
            if route == "/api/delete":
                """删除 → 程序回收站（可还原）。D3：文件与整个文件夹都支持。"""
                p = safe_path(body.get("p", ""))
                if os.path.realpath(p) == os.path.realpath(workspace()):
                    return self._send(400, {"error": "不能删除工作区根目录"})
                if not os.path.exists(p):
                    return self._send(404, {"error": "目标不存在"})
                # 不能把回收站自己删进回收站
                if os.path.realpath(p) == os.path.realpath(os.path.join(workspace(), TRASH_NAME)):
                    return self._send(400, {"error": "不能删除回收站目录"})
                was_dir = os.path.isdir(p)  # 必须在 move 之前判定，否则永远为 False
                with WRITE_LOCK:
                    trash_dir = os.path.join(workspace(), TRASH_NAME)
                    os.makedirs(trash_dir, exist_ok=True)
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_") + os.path.basename(p)
                    dest = os.path.join(trash_dir, stamp)
                    shutil.move(p, dest)
                    meta = trash_meta()
                    meta["items"].append({"id": stamp, "name": os.path.basename(p),
                                          "orig": rel_of(p), "time": int(time.time()),
                                          "is_dir": was_dir})
                    write_trash_meta(meta)
                    audit("删除进回收站" + ("（整个文件夹）" if was_dir else ""), who=role, detail=rel_of(p))
                return self._send(200, {"ok": True, "id": stamp, "orig": rel_of(p), "is_dir": was_dir})
            if route == "/api/compact":
                """人工压缩历史（人专属）：原件+最近 keep 版保留，更早版本移进回收站（可还原）。"""
                p = safe_path(body.get("p", ""))
                if not os.path.isfile(p):
                    return self._send(400, {"error": "文件不存在"})
                keep = body.get("keep", 10)
                try:
                    keep = int(keep)
                except (TypeError, ValueError):
                    return self._send(400, {"error": "keep 必须是整数"})
                with WRITE_LOCK:
                    moved = compact_versions(p, keep)
                    if moved:
                        audit("压缩历史", who=role, detail="%s → %d 个旧版本进回收站(保留最近%d)" % (rel_of(p), len(moved), keep))
                return self._send(200, {"compacted": len(moved), "moved": moved})
            if route == "/api/restore":
                """还原仅人档 GUI 可用（接口无 token 鉴权，靠 GUI 不外露给 agent）。"""
                meta = trash_meta()
                item = next((i for i in meta["items"] if i["id"] == body.get("id")), None)
                if not item:
                    return self._send(404, {"error": "回收站里没有这一条"})
                with WRITE_LOCK:
                    src = os.path.join(workspace(), TRASH_NAME, item["id"])
                    dest = os.path.join(workspace(), item["orig"].replace("/", os.sep))
                    if os.path.exists(dest):
                        root, ext = os.path.splitext(dest)
                        dest = "%s(还原冲突-%s)%s" % (root, datetime.now().strftime("%H%M%S"), ext)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    shutil.move(src, dest)
                    meta["items"] = [i for i in meta["items"] if i["id"] != item["id"]]
                    write_trash_meta(meta)
                    audit("还原", who=role, detail=rel_of(dest))
                return self._send(200, {"restored": rel_of(dest)})
            if route == "/api/empty_trash":
                """清空程序回收站 → 送系统回收站（send2trash），最后一道兜底。"""
                if not HAS_S2T:
                    return self._send(500, {"error": "缺少 send2trash 组件（pip install Send2Trash）"})
                with WRITE_LOCK:
                    trash_dir = os.path.join(workspace(), TRASH_NAME)
                    n = 0
                    if os.path.isdir(trash_dir):
                        for e in os.scandir(trash_dir):
                            if e.name == "meta.json":
                                continue
                            send2trash(e.path)
                            n += 1
                    write_trash_meta({"items": []})
                    audit("清空回收站", who=role, detail="%d 项 → 系统回收站" % n)
                return self._send(200, {"cleared": n})
            return self._send(404, {"error": "未知接口"})
        except PermissionError as e:
            return self._send(403, {"error": str(e)})
        except Exception as e:
            return self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    def _serve_page(self, path):
        """下发 GUI 页面 + 人档 HttpOnly cookie（浏览器自动带回，GUI 即人档）。"""
        try:
            data = open(path, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Set-Cookie", "%s=%s; Path=/; HttpOnly; SameSite=Strict" % (COOKIE_NAME, HUMAN_TOKEN))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            self._send(404, {"error": "文件不存在"})

    def _serve_file(self, path, ctype):
        try:
            data = open(path, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            self._send(404, {"error": "文件不存在"})


def trash_meta():
    if not workspace():
        return {"items": []}
    f = os.path.join(workspace(), TRASH_NAME, "meta.json")
    if os.path.exists(f):
        try:
            return json.load(open(f, "r", encoding="utf-8"))
        except Exception:
            pass
    return {"items": []}


def write_trash_meta(meta):
    f = os.path.join(workspace(), TRASH_NAME, "meta.json")
    os.makedirs(os.path.dirname(f), exist_ok=True)
    json.dump(meta, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def trash_list():
    if not workspace():
        return []
    items = trash_meta()["items"]
    trash_dir = os.path.join(workspace(), TRASH_NAME)
    out = []
    for i in items:
        p = os.path.join(trash_dir, i["id"])
        if os.path.exists(p):
            it = dict(i)
            it["is_dir"] = os.path.isdir(p)
            out.append(it)
    return out


# ---- 系统原生"选择文件夹"对话框：借用阅见 v5.3 的成熟机制 ----
# tkinter 非线程安全：常驻一个专用线程 + 队列串行弹窗，一次只弹一个。
# 辅助线程盯住本进程弹出的标准对话框(#32770)，反复置顶抢焦点，解决后台进程弹窗被遮挡。
def bring_window_to_front():
    """把马福的 Chrome --app 窗口拉到 Windows 前台，返回 (是否成功, 说明)。

    网页内 <dialog>.showModal() 只能在本窗口内置顶，管不了整个程序窗口被别的
    程序盖住。Windows 前台锁定：后台进程直接 SetForegroundWindow 会被拒（返回0）。
    实测可靠手法：AttachThreadInput 附到当前前台线程后再 SetForegroundWindow；
    模拟 ALT 键作为兜底。零依赖 ctypes，找不到窗口就安全返回。
    """
    if os.name != "nt":
        return False, "非 Windows"
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        HWnd = wintypes.HWND
        CB = ctypes.WINFUNCTYPE(wintypes.BOOL, HWnd, wintypes.LPARAM)
        u32.EnumWindows.argtypes = [CB, wintypes.LPARAM]
        u32.EnumWindows.restype = wintypes.BOOL
        u32.GetWindowTextW.argtypes = [HWnd, wintypes.LPWSTR, ctypes.c_int]
        u32.GetWindowThreadProcessId.argtypes = [HWnd, ctypes.POINTER(wintypes.DWORD)]
        u32.IsWindowVisible.argtypes = [HWnd]
        u32.IsWindowVisible.restype = wintypes.BOOL
        u32.BringWindowToTop.argtypes = [HWnd]
        u32.SetForegroundWindow.argtypes = [HWnd]
        u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]
        k32.GetCurrentThreadId.restype = wintypes.DWORD
        found = []

        def _cb(h, _):
            if u32.IsWindowVisible(h):
                buf = ctypes.create_unicode_buffer(256)
                u32.GetWindowTextW(h, buf, 255)
                # 标题去「马福」后是 "MarkFolder"，旧窗口仍是 "MarkFolder · 马福"，两者都认
                if buf.value == "MarkFolder" or buf.value.startswith("MarkFolder "):
                    found.append(h)
                    return False
            return True

        u32.EnumWindows(CB(_cb), 0)
        if not found:
            return False, "未找到马福窗口"
        hwnd = found[0]
        fg = u32.GetForegroundWindow()
        if fg == hwnd:
            return True, "已在前台"
        ctid = k32.GetCurrentThreadId()
        if fg:
            ftid = u32.GetWindowThreadProcessId(fg, None)
            if ftid and ftid != ctid:
                u32.AttachThreadInput(ctid, ftid, True)
                try:
                    u32.BringWindowToTop(hwnd)
                    if u32.SetForegroundWindow(hwnd):
                        return True, "AttachThreadInput 置前成功"
                finally:
                    u32.AttachThreadInput(ctid, ftid, False)
        # 兜底：模拟一次 ALT 按下/释放，解除前台锁定
        u32.keybd_event(0x12, 0, 0, 0)
        u32.keybd_event(0x12, 0, 2, 0)
        if u32.SetForegroundWindow(hwnd):
            return True, "ALT 兜底置前成功"
        return False, "置前失败（前台锁定）"
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)


_PICK_Q = queue.Queue()
_PICK_THREAD_READY = threading.Event()


def _force_dialog_front(stop_evt, timeout=180):
    """辅助线程：本进程的系统对话框一冒头就钉到最前台。零依赖 ctypes。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcessId.argtypes = []
        kernel32.GetCurrentProcessId.restype = wintypes.DWORD
        pid = kernel32.GetCurrentProcessId()

        HWnd = wintypes.HWND
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HWnd, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [HWnd, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [HWnd]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetClassNameW.argtypes = [HWnd, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.ShowWindow.argtypes = [HWnd, ctypes.c_int]
        user32.SetWindowPos.argtypes = [HWnd, HWnd, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        user32.BringWindowToTop.argtypes = [HWnd]
        user32.SetForegroundWindow.argtypes = [HWnd]

        HWND_TOPMOST = -1
        SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW = 0x0002, 0x0001, 0x0040
        found = []

        def _enum_cb(hwnd, _):
            wpid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, buf, 256)
                if buf.value == "#32770":        # 标准对话框类＝系统选文件夹窗
                    found.append(hwnd)
                    return False
            return True

        deadline = time.time() + timeout
        while not stop_evt.is_set() and time.time() < deadline:
            del found[:]
            try:
                user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
            except Exception:
                pass
            for hwnd in found:
                try:
                    user32.ShowWindow(hwnd, 9)   # SW_RESTORE
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                        SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
                    user32.BringWindowToTop(hwnd)
                    user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            stop_evt.wait(0.15)
    except Exception:
        pass


def _pick_dialog_worker():
    """常驻线程：收到请求就在本线程弹 tkinter 系统对话框（阅见同款）。"""
    import tkinter as tk
    from tkinter import filedialog
    while True:
        req = _PICK_Q.get()
        initial = req.get("initial", "")
        result_q = req["result_q"]
        chosen = ""
        root = None
        stop_evt = None
        try:
            root = tk.Tk()
            root.geometry("1x1+9999+9999")
            root.withdraw()
            root.update_idletasks()
            stop_evt = threading.Event()
            threading.Thread(target=_force_dialog_front, args=(stop_evt,), daemon=True).start()
            opts = {"title": "选择工作文件夹（马福）"}
            if initial and os.path.isdir(initial):
                opts["initialdir"] = initial
            chosen = filedialog.askdirectory(**opts) or ""
            if chosen:
                chosen = os.path.abspath(chosen)
        except Exception as e:
            audit("选择文件夹出错", detail="%s: %s" % (type(e).__name__, e))
            chosen = ""
        finally:
            if stop_evt is not None:
                stop_evt.set()
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass
            try:
                result_q.put_nowait(chosen)
            except Exception:
                pass


def pick_folder_win(initial=""):
    """供 HTTP handler 调用：弹系统原生文件夹对话框，返回路径；取消/失败返回 ''。"""
    result_q = queue.Queue(maxsize=1)
    if not _PICK_THREAD_READY.is_set():
        threading.Thread(target=_pick_dialog_worker, daemon=True, name="folder-picker").start()
        _PICK_THREAD_READY.set()
    audit("选择文件夹", detail="请求弹出，initial=%s" % (initial or "(无)"))
    _PICK_Q.put({"initial": initial, "result_q": result_q})
    try:
        path = result_q.get(timeout=180) or ""
        audit("选择文件夹", detail="结果=%s" % (path or "(取消)"))
        return path or None
    except queue.Empty:
        audit("选择文件夹", detail="超时未选择")
        return None


def _rgb(hexstr):
    """#RRGGBB → Windows COLORREF(0x00BBGGRR)"""
    h = hexstr.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


# 主题 → 标题栏颜色（与该主题顶栏 --top 同色）+ 深浅模式
# 浅色主题 #f2f2f7 等 → 白底深字；深色主题 #0d0f11 等 → 黑底浅字
CAPTION_THEME = {
    "titanium":    ("#0d0f11", 1),
    "yunbai":      ("#f2f2f7", 0),
    "qingjian":    ("#cfe6d0", 0),
    "obsidian":    ("#08090d", 1),
    "matte-dark":  ("#16181b", 1),
    "matte-light": ("#d7d9db", 0),
    "rose-dark":   ("#191315", 1),
    "champagne":   ("#171410", 1),
    "carbon":      ("#0b0c0d", 1),
    "bluedsteel":  ("#0d1218", 1),
    "yaohei":      ("#000000", 1),
    "mahuang":     ("#f5e6c8", 0),
    "yedeng":      ("#1f1d17", 1),
    "dousha":      ("#f3d9d8", 0),
}


def caption_guard():
    """标题栏随主题变色守护线程（ Windows 10/11 有效）。

    Chrome/Edge --app 窗口用的是系统标题栏，DWM 可染色；若浏览器改用自绘栏，
    染色失败会被静默吞掉，不影响主服务。主题一变，下一轮立即重染。
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        EnumWindows = u32.EnumWindows
        EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
        GetWindowTextW = u32.GetWindowTextW
        GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        IsWindowVisible = u32.IsWindowVisible
        IsWindowVisible.argtypes = [wintypes.HWND]
        DwmSetWindowAttribute = dwm.DwmSetWindowAttribute
        DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        DwmSetWindowAttribute.restype = ctypes.c_long
    except Exception:
        return  # 系统接口不可用 → 静默降级

    last = {"theme": None, "color": None, "dark": None}

    def find_windows():
        found = []
        CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _):
            if not IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            GetWindowTextW(hwnd, buf, 256)
            title = buf.value
            if "MarkFolder" in title or "马福" in title:
                found.append(hwnd)
            return True

        try:
            EnumWindows(CB(cb), 0)
        except Exception:
            pass
        return found

    while True:
        try:
            theme = (STATE.get("ui") or {}).get("theme", "titanium")
            top, dark = CAPTION_THEME.get(theme, CAPTION_THEME["titanium"])
            color = _rgb(top)
            # 主题或配色变了才重染，省得每轮折腾系统
            if (theme, color, dark) != (last["theme"], last["color"], last["dark"]):
                for hwnd in find_windows():
                    try:
                        dv = ctypes.c_int(dark)
                        cv = ctypes.c_int(color)
                        DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dv), 4)   # 深浅模式
                        DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cv), 4)   # 标题栏底色
                    except Exception:
                        pass  # 浏览器自绘栏 / 老系统 → 静默降级
                last.update(theme=theme, color=color, dark=dark)
        except Exception:
            pass
        time.sleep(0.8)


def _delayed_exit(reason="exit"):
    """先让 HTTP 响应发完再硬退出：PyInstaller 父子进程一起收，端口立刻释放。"""
    time.sleep(0.8)
    try:
        print("MarkFolder: 退出（%s）" % reason)
    except Exception:
        pass
    os._exit(0)


def idle_watchdog():
    """没人开着窗口就自动退出，杜绝旧进程残留占端口。
    前端每 20s 一跳；超时 75s = 容忍 3 跳丢失（含后台标签页节流）。"""
    while True:
        time.sleep(5)
        if time.time() - _LAST_BEAT > BEAT_TIMEOUT:
            _delayed_exit("心跳超时")


def open_app_window():
    """等服务就绪后自动弹 Chrome --app 极简窗口（exe 双击版；抄自 Start-MarkFolder.vbs）"""
    import urllib.request, subprocess, webbrowser
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/" % PORT, timeout=0.8); break
        except Exception:
            time.sleep(0.2)
    for exe in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(exe):
            # 12-01 东哥：Chrome 按 URL 缓存 favicon，换图标后任务栏不变——
            # 带版本参数让 Chrome 当新 URL 记，图标随版本刷新。
            subprocess.Popen([exe, "--app=http://127.0.0.1:%d/?v=1.1.0-ico9" % PORT, "--window-size=1440,900"])
            return
    webbrowser.open("http://127.0.0.1:%d/" % PORT)


def main():
    load_state()
    load_agent_token()
    t = threading.Thread(target=caption_guard, daemon=True, name="caption-guard")
    t.start()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        # 端口被占：先确认占用的是不是 MarkFolder 自己（别的软件占了 8620 不能误判）
        import urllib.request
        try:
            body = urllib.request.urlopen("http://127.0.0.1:%d/" % PORT, timeout=2).read().decode("utf-8", "ignore")
        except Exception:
            body = ""
        if "mf-version:1.1.0-exit" in body:
            open_app_window()          # 是本版本自己在跑：只补开窗口
        elif "MarkFolder" in body:
            # 旧版本残留占着端口：不能再"补开窗口"骗过去，否则用户看到的还是旧界面
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None,
                "检测到旧版 MarkFolder 仍在后台运行，占着端口 %d。\n\n"
                "请打开旧版窗口点右上角「退出」，或在任务管理器结束所有 MarkFolder.exe，\n"
                "然后重新双击新版 exe。" % PORT,
                "MarkFolder", 0x10)
        else:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None,
                "MarkFolder 启动失败：端口 %d 已被其他程序占用。\n\n"
                "解决办法：退出占用该端口的程序后重试，或联系开发者换端口。" % PORT,
                "MarkFolder", 0x10)
        return
    srv.daemon_threads = True
    print("MarkFolder（马福）已启动: http://127.0.0.1:%d" % PORT)
    print("只读模式:", "开" if STATE.get("readonly") else "关")
    print("agent 档 token（供东哥手发AI 助手，见 token.json）已就绪")
    if STATE.get("workspace"):
        print("当前工作区:", STATE["workspace"])
    threading.Thread(target=open_app_window, daemon=True, name="auto-open").start()
    threading.Thread(target=idle_watchdog, daemon=True, name="idle-watchdog").start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
