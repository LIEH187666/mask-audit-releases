# -*- coding: utf-8 -*-
"""遮掩检查本地网页 UI 服务（P1）。
只监听 127.0.0.1，不上传数据。
"""
import os, sys, json, time, uuid, shutil, zipfile, threading, subprocess, traceback, re
import base64, html, hashlib
import urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

APP_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(APP_DIR, "ui")
VERSION = "0.1.3"


def lp(path):
    """Windows 长路径兼容：超过 240 字符时加 \\\\?\\ 前缀。"""
    if os.name != "nt":
        return path
    try:
        p = os.path.abspath(path)
    except Exception:
        return path
    if p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\" + p if len(p) >= 240 else p


def _short_root():
    """工作目录放到本机短路径，避免工具解压目录太深导致 Windows 260 字符限制。"""
    root = os.environ.get("MASK_AUDIT_WORK")
    if not root:
        base = (os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP")
                or os.path.expanduser("~"))
        root = os.path.join(base, "MaskAudit")
    return os.path.abspath(root)


WORK_ROOT = _short_root()
DATA_DIR = os.path.join(WORK_ROOT, "data")
UPLOAD_DIR = os.path.join(WORK_ROOT, "uploads")
REPORT_DIR = os.path.join(WORK_ROOT, "reports")
# 兼容旧版本：历史报告原先保存在 app\reports，这里一并列出
LEGACY_REPORT_DIR = os.path.join(APP_DIR, "reports")
REPORT_DIRS = [REPORT_DIR, LEGACY_REPORT_DIR]
RULES = os.path.join(APP_DIR, "rules.json")
PACK_DIR = os.path.join(APP_DIR, "pack")
def _pick_dir(candidates, marker):
    candidates = [c for c in candidates if c]
    for c in candidates:
        if os.path.exists(os.path.join(c, marker)):
            return os.path.abspath(c)
    return os.path.abspath(candidates[0])

# 兼容便携包（脚本与 server.py 同目录）与自定义脚本目录
SCRIPTS = _pick_dir([
    os.environ.get("MASK_AUDIT_SCRIPTS") or "",
    os.path.join(APP_DIR, "scripts"),
    APP_DIR,
], "run_check.py")
LIBS = _pick_dir([
    os.environ.get("MASK_AUDIT_LIBS") or "",
    os.path.join(APP_DIR, "pylibs"),
    os.path.join(APP_DIR, "..", "pylibs"),
    os.path.join(APP_DIR, "..", "..", "pylibs"),
], "fitz")
ACCEPT = os.path.join(DATA_DIR, "accepted.json")
sys.path.insert(0, LIBS)  # 供 7z 解压等使用本地依赖

try:
    for d in (DATA_DIR, UPLOAD_DIR, REPORT_DIR):
        os.makedirs(lp(d), exist_ok=True)
except OSError as e:
    print("无法创建数据目录：", e)
    print("请把工具解压到可写目录（例如桌面或一个简短的英文目录），"
          "不要放在 Program Files，也不要在压缩包预览里直接运行。")
    sys.exit(3)

LOCK = threading.Lock()
JOB = {"id": None, "status": "idle", "progress": 0, "log": [], "errors": [],
       "report_dir": "", "result": None, "started_at": None, "started_ts": 0, "mode": ""}
PROC = {"p": None}

def load_json(p, default):
    try:
        with open(lp(p), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(p, obj):
    with open(lp(p), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _sw_on(rules, key, default=True):
    """读取 rules.switches 里的开关；兼容布尔值与“开/关”文本。"""
    v = (rules.get("switches") or {}).get(key, default)
    if isinstance(v, bool):
        return v
    return str(v) in ("开", "是", "true", "True")

def log(line):
    with LOCK:
        JOB["log"].append(line.rstrip())
        if len(JOB["log"]) > 2000:
            JOB["log"] = JOB["log"][-2000:]


# ---------------------------------------------------------------------------
# 可选 AI 插件：网页端下载、断点续传、SHA256 校验、解压、安装与启停
# ---------------------------------------------------------------------------

def _default_main_dir():
    """便携包结构为 <主目录>/app/server.py；也允许用 MASK_AUDIT_MAIN 覆盖。"""
    parent = os.path.dirname(APP_DIR)
    if os.path.basename(APP_DIR).lower() == "app" or \
            os.path.exists(os.path.join(parent, "runtime", "python.exe")):
        return parent
    return APP_DIR


AI_MAIN = os.path.abspath(os.environ.get("MASK_AUDIT_MAIN") or _default_main_dir())
AI_DIR = os.path.join(AI_MAIN, "ai")
AI_CACHE_DIR = os.path.join(WORK_ROOT, "ai_plugin")
AI_PACKAGE = os.path.join(AI_CACHE_DIR, "MaskAudit-AI.zip")
AI_PART = AI_PACKAGE + ".part"
AI_EXTRACT = os.path.join(AI_CACHE_DIR, "extract")
AI_MANIFEST = os.path.join(AI_DIR, "plugin.json")
AI_DEFAULT = {
    "version": "0.1.3",
    "size": 1110947634,
    "sha256": "6078d6b054d3b9b007d312d9bff4d5884e3cb8d23bc76c84a8f8ed04b47a4b5f",
    "retries": 4,
    "sources": [
        "https://github.com/LIEH187666/mask-audit-releases/releases/download/v0.1.3/MaskAudit-AI.zip",
        "https://ghfast.top/https://github.com/LIEH187666/mask-audit-releases/releases/download/v0.1.3/MaskAudit-AI.zip",
    ],
}
AI_LOCK = threading.RLock()
AI_THREAD = {"t": None}
AI_RATE = {"ts": 0.0, "bytes": 0, "speed": 0.0}
AI_RUN_CACHE = {"ts": 0.0, "running": False}
try:
    _ai_part_start = os.path.getsize(lp(AI_PART)) if os.path.exists(lp(AI_PART)) else 0
except Exception:
    _ai_part_start = 0
AI_INSTALL = {
    "phase": "idle", "running": False, "progress": 0,
    "downloaded": _ai_part_start, "total": AI_DEFAULT["size"],
    "speed": 0.0, "eta": 0, "source": "", "error": "", "message": "",
    "cancel": False, "updated": 0.0,
}


class AIDownloadError(Exception):
    pass


class AIChecksumError(Exception):
    pass


class AICancelled(Exception):
    pass


def _fmt_size(n):
    try:
        n = float(n or 0)
    except Exception:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%.1f %s" % (n, unit)) if unit != "B" else ("%d B" % n)
        n /= 1024.0
    return "%.1f GB" % n


def ai_config():
    """读取插件包配置：rules.json 的 ai_plugin 段，环境变量优先（便于镜像/测试）。"""
    cfg = dict(AI_DEFAULT)
    try:
        raw = load_json(RULES, {}).get("ai_plugin") or {}
        if isinstance(raw, dict):
            for k in ("version", "sha256"):
                if raw.get(k):
                    cfg[k] = str(raw[k])
            if raw.get("size"):
                cfg["size"] = int(raw["size"])
            if raw.get("retries"):
                cfg["retries"] = int(raw["retries"])
            if isinstance(raw.get("sources"), list) and raw["sources"]:
                cfg["sources"] = [str(x) for x in raw["sources"] if str(x).strip()]
    except Exception:
        pass
    env_sources = os.environ.get("MASK_AUDIT_AI_SOURCES")
    if env_sources:
        cfg["sources"] = [x.strip() for x in env_sources.split(";") if x.strip()]
    env_sha = os.environ.get("MASK_AUDIT_AI_SHA256")
    if env_sha:
        cfg["sha256"] = env_sha.strip()
    env_size = os.environ.get("MASK_AUDIT_AI_SIZE")
    if env_size:
        try:
            cfg["size"] = int(env_size)
        except Exception:
            pass
    env_ver = os.environ.get("MASK_AUDIT_AI_VERSION")
    if env_ver:
        cfg["version"] = env_ver.strip()
    env_retries = os.environ.get("MASK_AUDIT_AI_RETRIES")
    if env_retries:
        try:
            cfg["retries"] = max(1, int(env_retries))
        except Exception:
            pass
    return cfg


def _ai_set(**kw):
    with AI_LOCK:
        AI_INSTALL.update(kw)
        AI_INSTALL["updated"] = time.time()


def _ai_get():
    with AI_LOCK:
        return dict(AI_INSTALL)


def _ai_rate(done, total):
    now = time.time()
    with AI_LOCK:
        last_t, last_b = AI_RATE["ts"], AI_RATE["bytes"]
        if not last_t:
            AI_RATE["ts"], AI_RATE["bytes"] = now, done
        elif now - last_t >= 0.7:
            inst = (done - last_b) / max(0.001, now - last_t)
            AI_RATE["speed"] = inst if AI_RATE["speed"] <= 0 else AI_RATE["speed"] * 0.7 + inst * 0.3
            AI_RATE["ts"], AI_RATE["bytes"] = now, done
        speed = max(0.0, AI_RATE["speed"])
    eta = int((total - done) / speed) if speed > 1 and total > done else 0
    return speed, eta


def ai_installed():
    try:
        models = os.path.join(AI_DIR, "models")
        if not os.path.exists(os.path.join(AI_DIR, "shim", "ollama_shim.py")):
            return False
        if not os.path.isdir(lp(models)):
            return False
        return any(str(n).lower().endswith(".gguf") for n in os.listdir(lp(models)))
    except Exception:
        return False


def _probe_ai(force=False):
    now = time.time()
    with AI_LOCK:
        if not force and now - AI_RUN_CACHE["ts"] < 5:
            return AI_RUN_CACHE["running"]
    ok = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:11499/api/tags", timeout=1.2) as r:
            ok = getattr(r, "status", 200) == 200
    except Exception:
        ok = False
    with AI_LOCK:
        AI_RUN_CACHE["ts"], AI_RUN_CACHE["running"] = time.time(), ok
    return ok


def ai_status():
    cfg = ai_config()
    installed = ai_installed()
    manifest = load_json(AI_MANIFEST, {}) if installed else {}
    model, model_size = "", 0
    try:
        models = os.path.join(AI_DIR, "models")
        if os.path.isdir(lp(models)):
            for n in sorted(os.listdir(lp(models))):
                if n.lower().endswith(".gguf"):
                    model = n
                    model_size = os.path.getsize(lp(os.path.join(models, n)))
                    break
    except Exception:
        pass
    part = 0
    try:
        if os.path.exists(lp(AI_PART)):
            part = os.path.getsize(lp(AI_PART))
    except Exception:
        part = 0
    st = _ai_get()
    if not installed and part and st.get("phase") in ("idle", "error", "cancelled"):
        st["downloaded"] = part
        st["message"] = st.get("message") or ("检测到未完成的下载（%s），可继续。" % _fmt_size(part))
    return {
        "installed": installed,
        "running": _probe_ai() if installed else False,
        "version": str(manifest.get("version") or (cfg["version"] if installed else "")),
        "expected_version": str(cfg["version"]),
        "installed_at": manifest.get("installed_at", ""),
        "model": model,
        "model_size": model_size,
        "main_dir": AI_MAIN,
        "plugin_dir": AI_DIR,
        "package_size": int(cfg.get("size") or 0),
        "part_bytes": part,
        "sources": list(cfg.get("sources") or []),
        "sha256": cfg.get("sha256", ""),
        "runtime_ready": os.path.exists(os.path.join(AI_MAIN, "runtime", "python.exe")),
        "state": st,
    }


def _sha256_file(path):
    h = hashlib.sha256()
    with open(lp(path), "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _ai_http_open(src, pos=0):
    headers = {
        "User-Agent": "MaskAudit/" + VERSION,
        "Accept": "application/octet-stream",
        "Accept-Encoding": "identity",
    }
    if pos:
        headers["Range"] = "bytes=%d-" % pos
    return urllib.request.urlopen(urllib.request.Request(src, headers=headers), timeout=60)


def _download_from(src, total):
    """从单个源下载；已存在的 .part 用 Range 续传。"""
    pos = os.path.getsize(lp(AI_PART)) if os.path.exists(lp(AI_PART)) else 0
    if total and pos > total:
        try:
            os.remove(lp(AI_PART))
        except Exception:
            pass
        pos = 0
    if total and pos == total:
        _ai_set(phase="verifying", progress=88, downloaded=pos, total=total,
                message="检测到已完整的安装包，开始校验…")
        return
    r = _ai_http_open(src, pos)
    done = pos
    try:
        if pos and getattr(r, "status", 200) != 206:
            # 源不支持 Range：从头开始，避免把完整文件重复追加
            r.close()
            pos = 0
            done = 0
            r = _ai_http_open(src, 0)
        if not total:
            try:
                total = pos + int(r.headers.get("Content-Length") or 0)
            except Exception:
                total = 0
        with open(lp(AI_PART), "ab" if pos else "wb") as f:
            while True:
                if AI_INSTALL.get("cancel"):
                    raise AICancelled()
                chunk = r.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                speed, eta = _ai_rate(done, total)
                pct = min(85, int(done * 85 / total)) if total else 0
                _ai_set(phase="downloading", progress=pct, downloaded=done, total=total,
                        speed=speed, eta=eta, source=src,
                        message="正在下载 %s / %s" % (_fmt_size(done), _fmt_size(total)))
    finally:
        try:
            r.close()
        except Exception:
            pass
    if total and done != total:
        raise AIDownloadError("下载未完成（%s / %s）" % (_fmt_size(done), _fmt_size(total)))


def _download_ai_package(cfg, force=False):
    os.makedirs(lp(AI_CACHE_DIR), exist_ok=True)
    if force:
        for p in (AI_PART, AI_PACKAGE):
            try:
                os.remove(lp(p))
            except Exception:
                pass
    total = int(cfg.get("size") or 0)
    expect = str(cfg.get("sha256") or "").lower()
    sources = list(cfg.get("sources") or [])
    retries = max(1, int(cfg.get("retries") or 4))
    last = ""
    checksum_failed = False
    for attempt in range(retries):
        for src in sources:
            if AI_INSTALL.get("cancel"):
                raise AICancelled()
            try:
                _ai_set(phase="downloading", progress=0, error="", source=src,
                        total=total, message="正在连接下载源…")
                _download_from(src, total)
                _ai_set(phase="verifying", progress=88, message="正在校验安装包（SHA256）…")
                actual = _sha256_file(AI_PART)
                if expect and actual.lower() != expect:
                    try:
                        os.remove(lp(AI_PART))
                    except Exception:
                        pass
                    checksum_failed = True
                    last = "安装包 SHA256 不一致（实际 %s…）" % actual[:12]
                    _ai_set(error=last, message="校验未通过，正在尝试其它下载源…")
                    continue
                os.replace(lp(AI_PART), lp(AI_PACKAGE))
                _ai_set(phase="verifying", progress=90, downloaded=total, total=total, error="")
                return src
            except AICancelled:
                raise
            except AIChecksumError:
                raise
            except Exception as e:
                host = re.sub(r"^https?://([^/]+).*$", r"\1", src) or "下载源"
                last = "%s：%s" % (host, str(e)[:200])
                _ai_set(phase="downloading", error="",
                        message="下载中断，正在重试…（%s）" % str(e)[:100])
                time.sleep(min(6, 2 + attempt * 2))
        if AI_INSTALL.get("cancel"):
            raise AICancelled()
    if checksum_failed:
        raise AIChecksumError(last or "安装包校验失败")
    raise AIDownloadError(last or "下载失败")


def _extract_ai(zip_path):
    if os.path.isdir(lp(AI_EXTRACT)):
        shutil.rmtree(lp(AI_EXTRACT), ignore_errors=True)
    os.makedirs(lp(AI_EXTRACT), exist_ok=True)
    root = os.path.abspath(AI_EXTRACT)
    with zipfile.ZipFile(lp(zip_path)) as z:
        infos = [i for i in z.infolist()
                 if i.filename and not i.filename.replace("\\", "/").endswith("/")]
        total = sum(max(0, i.file_size) for i in infos) or 1
        done = 0
        for info in infos:
            name = info.filename.replace("\\", "/")
            parts = [x for x in name.split("/") if x not in ("", ".", "..")]
            if not parts:
                continue
            target = os.path.abspath(os.path.join(AI_EXTRACT, *parts))
            if not (target == root or target.startswith(root + os.sep)):
                continue
            os.makedirs(lp(os.path.dirname(target)), exist_ok=True)
            with z.open(info) as src, open(lp(target), "wb") as out:
                while True:
                    b = src.read(4 * 1024 * 1024)
                    if not b:
                        break
                    out.write(b)
                    done += len(b)
                    pct = 90 + int(done * 5 / total)
                    _ai_set(phase="extracting", progress=min(95, pct),
                            message="正在解压 %s / %s" % (_fmt_size(done), _fmt_size(total)))
    return AI_EXTRACT


def _find_ai_root(base):
    for dp, dn, fn in os.walk(lp(base)):
        if "ai" in dn and "setup" in dn:
            return dp
    if os.path.isdir(lp(os.path.join(base, "ai"))):
        return base
    raise RuntimeError("安装包结构不完整：未找到 ai 与 setup 目录")


def _copy_tree(src, dst):
    src_abs = os.path.abspath(src)
    dst_abs = os.path.abspath(dst)
    for dp, dn, fn in os.walk(lp(src_abs)):
        rel = os.path.relpath(dp, lp(src_abs))
        target = dst_abs if rel == "." else os.path.join(dst_abs, rel)
        os.makedirs(lp(target), exist_ok=True)
        for name in fn:
            shutil.copy2(lp(os.path.join(dp, name)), lp(os.path.join(target, name)))


def _plain_path(path):
    return path[4:] if str(path).startswith("\\\\?\\") else path


def _run_ps(script, main, timeout=300):
    cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
           "-File", _plain_path(script), "-Main", _plain_path(main)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    if p.returncode != 0:
        detail = ((p.stdout or "") + (p.stderr or "")).strip()
        raise RuntimeError("安装脚本退出码 %d：%s" % (p.returncode, detail[-400:]))
    return (p.stdout or "").strip()


def _ai_start(timeout=180):
    if _probe_ai(force=True):
        return True
    py = os.path.join(AI_MAIN, "runtime", "python.exe")
    shim = os.path.join(AI_DIR, "shim", "ollama_shim.py")
    if not os.path.exists(lp(py)):
        raise RuntimeError("未找到 runtime\\python.exe，无法启动本地模型")
    if not os.path.exists(lp(shim)):
        raise RuntimeError("未找到 ai\\shim\\ollama_shim.py，请重新安装插件")
    run_dir = os.path.join(AI_DIR, "run")
    os.makedirs(lp(run_dir), exist_ok=True)
    logf = open(lp(os.path.join(run_dir, "start-web.log")), "ab")
    try:
        proc = subprocess.Popen([py, shim], cwd=AI_DIR, stdin=subprocess.DEVNULL,
                                stdout=logf, stderr=subprocess.STDOUT,
                                creationflags=0x08000000 if os.name == "nt" else 0)
    finally:
        logf.close()
    start = time.time()
    while time.time() - start < timeout:
        if _probe_ai(force=True):
            return True
        if proc.poll() is not None:
            break
        time.sleep(1)
    return False


def _ai_stop():
    script = os.path.join(AI_DIR, "setup", "stop_ai.ps1")
    if os.path.exists(lp(script)):
        _run_ps(script, AI_MAIN, timeout=90)
    with AI_LOCK:
        AI_RUN_CACHE["ts"], AI_RUN_CACHE["running"] = 0.0, False
    return True


def _ai_uninstall():
    script = os.path.join(AI_DIR, "setup", "uninstall_ai.ps1")
    if os.path.exists(lp(script)):
        _run_ps(script, AI_MAIN, timeout=180)
    else:
        shutil.rmtree(lp(AI_DIR), ignore_errors=True)
        try:
            os.remove(lp(os.path.join(AI_MAIN, "启动（AI增强）.cmd")))
        except Exception:
            pass
    shutil.rmtree(lp(AI_CACHE_DIR), ignore_errors=True)
    with AI_LOCK:
        AI_RUN_CACHE["ts"], AI_RUN_CACHE["running"] = 0.0, False
        AI_RATE["ts"], AI_RATE["bytes"], AI_RATE["speed"] = 0.0, 0, 0.0
        AI_INSTALL.update({"phase": "idle", "running": False, "progress": 0,
                           "downloaded": 0, "speed": 0.0, "eta": 0, "source": "",
                           "error": "", "message": "AI 插件已卸载，基础规则检查不受影响。",
                           "cancel": False, "updated": time.time()})
    return True


def _ai_install_worker(force):
    try:
        cfg = ai_config()
        _ai_set(running=True, phase="preparing", progress=0, error="", cancel=False,
                total=int(cfg.get("size") or 0), speed=0.0, eta=0,
                message="正在检查运行环境…")
        if not os.path.exists(lp(os.path.join(AI_MAIN, "runtime", "python.exe"))):
            raise RuntimeError("未找到 runtime\\python.exe，请在完整便携包中运行本工具")
        need = int(cfg.get("size") or 0) * 2 + 256 * 1024 * 1024
        try:
            free_cache = shutil.disk_usage(lp(AI_CACHE_DIR if os.path.isdir(lp(AI_CACHE_DIR)) else WORK_ROOT)).free
            free_main = shutil.disk_usage(lp(AI_MAIN)).free
            if min(free_cache, free_main) < need:
                raise RuntimeError("磁盘空间不足：安装与解压至少需要 %s 可用空间" % _fmt_size(need))
        except RuntimeError:
            raise
        except Exception:
            pass
        if ai_installed():
            _ai_set(phase="preparing", message="正在停止已运行的 AI 组件…")
            try:
                _ai_stop()
            except Exception:
                pass
        src = _download_ai_package(cfg, force=force)
        _ai_set(phase="extracting", progress=90, message="正在解压插件包…")
        base = _extract_ai(AI_PACKAGE)
        root = _find_ai_root(base)
        _ai_set(phase="installing", progress=96, message="正在复制插件文件…")
        if os.path.isdir(lp(AI_DIR)):
            shutil.rmtree(lp(AI_DIR), ignore_errors=True)
        _copy_tree(os.path.join(root, "ai"), AI_DIR)
        _ai_set(phase="installing", progress=98, message="正在启用本地模型配置…")
        _run_ps(os.path.join(root, "setup", "install_ai.ps1"), AI_MAIN)
        save_json(AI_MANIFEST, {
            "version": str(cfg.get("version") or ""),
            "source": src,
            "sha256": str(cfg.get("sha256") or ""),
            "package_size": int(cfg.get("size") or 0),
            "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        # 安装完成后删除安装包与解压目录，释放约 2 GB 空间
        for p in (AI_PACKAGE, AI_PART):
            try:
                os.remove(lp(p))
            except Exception:
                pass
        shutil.rmtree(lp(AI_EXTRACT), ignore_errors=True)
        _ai_set(phase="starting", progress=99,
                message="正在加载本地模型（首次约 10–40 秒）…")
        if _ai_start():
            _ai_set(phase="done", progress=100, running=False, error="",
                    message="AI 插件已安装并启动，可在检查中参与申报书表头判断。")
        else:
            _ai_set(phase="warning", progress=100, running=False, error="",
                    message="插件已安装，但模型未能启动。可点击“启动”重试，或查看 ai\\run\\ai.log。")
    except AICancelled:
        _ai_set(phase="cancelled", running=False, progress=0,
                message="下载已取消，已保留未完成部分，可稍后继续。")
    except AIChecksumError as e:
        _ai_set(phase="checksum_error", running=False, error=str(e),
                message="安装包校验失败，请点击“重新下载”。")
    except Exception as e:
        _ai_set(phase="error", running=False, error=str(e),
                message="安装未完成：%s" % str(e)[:300])
    finally:
        with AI_LOCK:
            AI_INSTALL["running"] = False


def ai_install_async(force=False):
    with AI_LOCK:
        t = AI_THREAD.get("t")
        if t and t.is_alive():
            return False
        AI_INSTALL["cancel"] = False
        t = threading.Thread(target=_ai_install_worker, args=(force,), daemon=True)
        AI_THREAD["t"] = t
        t.start()
    return True


def safe_upload_name(name):
    """微信文件名可能很长；截短并保留“申报书/调研报告”等关键词，避免临时路径超限。"""
    name = os.path.basename(name or "upload.bin")
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "upload.bin"
    stem, ext = os.path.splitext(name)
    ext = ext[:10]
    if len(name) <= 90:
        return name
    key = ""
    for w in ("申报书", "调研报告", "商业计划书", "佐证", "附加材料", "PPT", "ppt"):
        if w in stem:
            key = w + "_"
            break
    short = (key + stem[:50] + "_" + stem[-20:])[:85]
    return short + ext


def is_tool_package(archive):
    """判断压缩包是否是检查工具自己的安装包（拖错包时给出明确提示）。"""
    try:
        has_py = has_check = False
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                n = n.replace("\\", "/")
                if n.endswith("runtime/python.exe"):
                    has_py = True
                elif n.endswith("app/run_check.py"):
                    has_check = True
                if has_py and has_check:
                    return True
        return False
    except Exception:
        return False


def safe_extract(archive, dest, depth=0):
    """解压 zip / 7z；rar 依赖系统 tar。递归处理嵌套压缩包，限制层数避免异常文件。"""
    low = archive.lower()
    if low.endswith(".zip"):
        if depth == 0 and is_tool_package(archive):
            raise RuntimeError("这是检查工具自己的安装包，不是申报资料。请改拖学院资料压缩包；"
                               "如果要运行工具，请解压后双击“启动界面.cmd”。")
        root = os.path.abspath(dest)
        # 不用 z.extract：它遇到 Windows 长路径会报“找不到文件或路径过长”
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if not name or name.endswith("/"):
                    continue
                target = os.path.abspath(os.path.join(dest, name))
                if not (target == root or target.startswith(root + os.sep)):
                    continue
                os.makedirs(lp(os.path.dirname(target)), exist_ok=True)
                with z.open(info) as src, open(lp(target), "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
    elif low.endswith(".7z"):
        import pathlib
        import py7zr
        import py7zr.py7zr as p7

        def _safe_output(fname, base):
            rel = re.sub(r"^[A-Za-z]:[\\/]+", "", str(fname)).lstrip("\\/")
            parts = [x for x in re.split(r"[\\/]", rel) if x not in ("", ".", "..")]
            return pathlib.Path(base or ".").joinpath(*parts)

        # 部分压缩包记录了绝对路径，py7zr 默认会拒绝；这里统一改写为目标目录下的相对路径
        p7.get_sanitized_output_path = _safe_output
        with py7zr.SevenZipFile(archive, mode="r") as z:
            z.extractall(path=dest)
    elif low.endswith(".rar"):
        r = subprocess.run(["tar", "-xf", archive, "-C", dest],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode != 0:
            raise RuntimeError("RAR 解压失败：" + (r.stderr or "").strip()[:120])
    else:
        raise RuntimeError("不支持的压缩格式：" + os.path.basename(archive))
    if depth >= 2:
        return
    for dp, dn, fn in os.walk(dest):
        for f in fn:
            if f.lower().endswith((".zip", ".7z", ".rar")):
                inner = os.path.join(dp, f)
                sub = os.path.splitext(inner)[0] + "_解压"
                os.makedirs(sub, exist_ok=True)
                try:
                    safe_extract(inner, sub, depth + 1)
                except Exception as e:
                    log(f"嵌套压缩包跳过：{f}（{e}）")

def report_overview(report_dir, meta):
    """报告概况：建议修改 / 建议复核 / 未检查。老报告首次读取时计算并回写。"""
    ov = meta.get("概况")
    if isinstance(ov, dict) and ov:
        return meta
    src = os.path.join(report_dir, "明细_核验.json")
    if not os.path.exists(lp(src)):
        src = os.path.join(report_dir, "明细.json")
    if not os.path.exists(lp(src)):
        return meta
    try:
        with open(lp(src), encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return meta
    hi = mid = bad = 0
    ai = 0
    mid_cats = {"二级学院名称", "职称（待复核）", "疑似未模糊人脸", "文档元数据"}
    for r in data:
        if (r.get("declaration") or {}).get("by") == "llm" or \
                any(h.get("by") == "llm" for h in r.get("hits", [])):
            ai += 1
        if r.get("error"):
            bad += 1
            continue
        if r.get("scope") == "非遮掩版":
            continue
        if (r.get("declaration") or {}).get("verdict") == "不通过":
            hi += 1
            continue
        def ok_hit(h):
            if h.get("cat") in ("指导老师标识", "职称（待复核）"):
                return bool(h.get("verified_expose"))
            return True
        levels = {h.get("level") for h in r.get("hits", [])
                  if h.get("level") in ("高", "中") and ok_hit(h)}
        cats = {h.get("cat") for h in r.get("hits", []) if ok_hit(h)}
        if "高" in levels or (cats & {"校名全称", "学校前名/简称", "校名简称", "DOI",
                                      "指导老师标识", "教师名单命中"}):
            hi += 1
        elif "中" in levels or (cats & mid_cats) or r.get("face_hits"):
            mid += 1
    meta["概况"] = {"建议修改": hi, "建议复核": mid, "未检查": bad, "AI判定": ai}
    try:
        save_json(os.path.join(report_dir, "任务信息.json"), meta)
    except Exception:
        pass
    return meta


def list_reports():
    items = []
    seen = set()
    for root in REPORT_DIRS:
        if not os.path.isdir(lp(root)):
            continue
        try:
            names = sorted(os.listdir(lp(root)), reverse=True)
        except Exception:
            continue
        for name in names:
            p = os.path.join(root, name)
            if name in seen or not os.path.isdir(lp(p)):
                continue
            seen.add(name)
            meta = load_json(os.path.join(p, "任务信息.json"), {})
            meta = report_overview(p, meta)
            items.append({
                "id": name, "path": p,
                "mtime": time.strftime("%Y-%m-%d %H:%M",
                                       time.localtime(os.path.getmtime(lp(p)))),
                "mode": meta.get("方式", ""), "source": meta.get("来源", ""),
                "files": meta.get("文件数", 0),
                "overview": meta.get("概况") or {},
                "has_note": bool(read_report_note(p).strip()),
            })
    items.sort(key=lambda x: x["id"], reverse=True)
    return items


def report_note_path(report_dir):
    return os.path.join(report_dir, "批注.txt")


def read_report_note(report_dir):
    try:
        with open(lp(report_note_path(report_dir)), encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def save_report_note(report_dir, note):
    with open(lp(report_note_path(report_dir)), "w", encoding="utf-8") as f:
        f.write(note or "")


def review_file(report_dir):
    return os.path.join(report_dir, "人工复核.json")


def read_reviews(report_dir):
    data = load_json(review_file(report_dir), {})
    return data if isinstance(data, dict) else {}


def save_review(report_dir, file_key, status, note, seq=0):
    """按文件保存人工复核状态与备注；status=False 时取消复核。"""
    data = read_reviews(report_dir)
    if status:
        data[file_key] = {"status": "已复核", "note": note or "", "seq": seq,
                          "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    else:
        data.pop(file_key, None)
    save_json(review_file(report_dir), data)
    return data


def sync_review_excel(report_dir, seq, status, note):
    """把人工复核写回报告的 Excel（人工复核 / 复核批注两列）；返回提示文字。"""
    try:
        from openpyxl import load_workbook
        from openpyxl.styles import Font, PatternFill
        xs = [n for n in os.listdir(lp(report_dir))
              if n.lower().endswith(".xlsx") and not n.startswith("~$")]
        if not xs or seq <= 0:
            return ""
        xlsx = os.path.join(report_dir, xs[0])
        wb = load_workbook(lp(xlsx))
        ws = wb["文件明细"] if "文件明细" in wb.sheetnames else wb.active
        header = [c.value for c in ws[1]]

        def ensure(name):
            if name in header:
                return header.index(name) + 1
            ws.cell(row=1, column=len(header) + 1, value=name).font = Font(bold=True)
            header.append(name)
            return len(header)

        c_rev = ensure("人工复核")
        c_note = ensure("复核批注")
        row = seq + 1
        if row > ws.max_row:
            return ""
        if "序号" in header:
            v = ws.cell(row=row, column=header.index("序号") + 1).value
            try:
                if v is not None and int(v) != int(seq):
                    return "Excel 序号与结果不一致，未同步"
            except Exception:
                pass
        ws.cell(row=row, column=c_rev, value="人工已复核" if status else "")
        ws.cell(row=row, column=c_note, value=(note or "") if status else "")
        if status:
            ws.cell(row=row, column=c_rev).fill = PatternFill("solid", fgColor="C6EFCE")
        wb.save(lp(xlsx))
        return ""
    except PermissionError:
        return "Excel 正被占用，复核结果已保存；关闭 Excel 后再点一次可同步"
    except Exception as e:
        return "Excel 同步失败：" + str(e)[:80]


def valid_report_path(path):
    """报告路径必须位于新旧任意一个 reports 目录下。"""
    p = os.path.abspath(path or "")
    for root in REPORT_DIRS:
        r = os.path.abspath(root)
        if p.startswith(r + os.sep) and os.path.isdir(lp(p)):
            return p
    return ""


def delete_report_dir(path):
    """只允许删除 reports 目录下的任务报告，避免误删程序文件。"""
    p = os.path.abspath(path or "")
    allowed = False
    for root in REPORT_DIRS:
        r = os.path.abspath(root)
        if p.startswith(r + os.sep) and os.path.isdir(lp(p)):
            allowed = True
            break
    if not allowed:
        return False
    shutil.rmtree(lp(p), ignore_errors=True)
    with LOCK:
        if os.path.abspath(JOB.get("report_dir") or "") == p:
            JOB["report_dir"] = ""
            JOB["result"] = None
    return True


PACK_SWITCHES = {
    "文本敏感词": "text", "DOI": "doi", "申报书表头": "declaration", "职称词": "titles",
    "人脸": "faces", "元数据": "metadata_check", "扫描件OCR": "scan_ocr",
    "上一轮复核": "prior_ocr",
}
PACK_TERM_KEYS = {
    "校名全称": "school_full", "学校前名": "school_former", "校名简称": "school_abbr",
    "学院名称": "college_terms", "自定义": "extra_terms",
}


def apply_pack(pack):
    """校验并应用由遮掩指南整理出的规则包，导入前自动备份原规则。"""
    if not isinstance(pack, dict):
        raise ValueError("规则包必须是 JSON 对象")
    terms = pack.get("敏感词") or {}
    if not isinstance(terms, dict):
        raise ValueError("“敏感词”必须是对象")
    regex = pack.get("自定义正则") or []
    if not isinstance(regex, list):
        raise ValueError("“自定义正则”必须是数组")
    clean = []
    for i, item in enumerate(regex, 1):
        if not isinstance(item, dict):
            raise ValueError(f"第 {i} 条自定义正则格式不正确")
        name = str(item.get("名称") or f"自定义规则{i}").strip()
        expr = str(item.get("表达式") or "").strip()
        if not expr:
            raise ValueError(f"第 {i} 条自定义正则缺少“表达式”")
        try:
            re.compile(expr)
        except re.error as e:
            raise ValueError(f"第 {i} 条自定义正则无法解析：{e}")
        clean.append({"名称": name, "表达式": expr})
    levels = pack.get("判定") or {}
    if not isinstance(levels, dict):
        raise ValueError("“判定”必须是对象")
    for k, v in levels.items():
        if str(v) not in ("高", "中"):
            raise ValueError(f"判定“{k}”的等级只能是“高”或“中”")
    must = pack.get("必遮") or []
    keep = pack.get("可保留") or []
    rules = load_json(RULES, {})
    try:
        shutil.copy2(RULES, RULES + ".backup.json")
    except Exception:
        pass
    for src, dst in PACK_TERM_KEYS.items():
        vals = terms.get(src) or []
        clean_vals = [str(x).strip() for x in vals if str(x).strip()]
        # 规则包没给出词表时保留现有配置，避免误清空
        if clean_vals:
            rules[dst] = clean_vals
    if clean:
        rules["custom_regex"] = clean
    levels_old = rules.get("levels") or {}
    levels_old.update({str(k): str(v) for k, v in levels.items()})
    rules["levels"] = levels_old
    checks = rules.setdefault("checks", {})
    switches = pack.get("开关") or {}
    for name, dst in PACK_SWITCHES.items():
        if name in switches:
            checks[dst] = bool(switches[name])
    if any(x in ("指导教师职称", "职称") for x in keep):
        checks["titles"] = False
    if any(x in ("指导教师职称", "职称") for x in must):
        checks["titles"] = True
    if "人脸" in must:
        checks["faces"] = True
    if "文档元数据" in must:
        checks["metadata_check"] = True
    rules["pack_meta"] = {
        "名称": str(pack.get("名称") or "未命名规则包"),
        "版本": str(pack.get("规则包版本") or ""),
        "适用年份": str(pack.get("适用年份") or ""),
        "来源文件": str(pack.get("来源文件") or ""),
        "必遮": must, "可保留": keep,
        "导入时间": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    save_json(RULES, rules)
    try:
        os.makedirs(PACK_DIR, exist_ok=True)
        save_json(os.path.join(PACK_DIR, "最近导入.json"), pack)
    except Exception:
        pass
    return rules


def extract_document_text(path):
    """读取指南文本：PDF / DOCX / TXT / MD。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import fitz
        doc = fitz.open(path)
        try:
            return "\n".join((doc[i].get_text("text") or "") for i in range(len(doc)))
        finally:
            doc.close()
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        xml = xml.replace("</w:p>", "\n")
        return re.sub(r"<[^>]+>", "", xml)
    if ext in (".txt", ".md"):
        raw = open(path, "rb").read()
        for enc in ("utf-8", "gbk"):
            try:
                return raw.decode(enc)
            except Exception:
                continue
        return raw.decode("utf-8", "ignore")
    raise ValueError("指南仅支持 PDF、DOCX、TXT、MD 格式")


def llm_guide_pack(guide_text):
    """调用本地模型把指南整理为规则包。"""
    rules = load_json(RULES, {})
    llm = rules.get("llm", {})
    model = llm.get("model") or "qwen3.5-9b:q6"
    base = (llm.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
    prompt_path = os.path.join(PACK_DIR, "提示句.txt")
    prompt = open(prompt_path, encoding="utf-8").read()
    prompt = prompt.replace("（把指南内容粘贴到这里）", guide_text[:20000])
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "think": False, "stream": False,
        "options": {"temperature": 0.1, "num_predict": 2500},
    }).encode("utf-8")
    req = urllib.request.Request(base + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        out = json.loads(r.read().decode("utf-8"))
    content = (out.get("message", {}) or {}).get("content", "") or ""
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)
    m = re.search(r"\{[\s\S]*\}", content)
    if not m:
        raise ValueError("本地模型没有返回 JSON，请确认模型可用后重试")
    return json.loads(m.group(0))


def severity(counts):
    if counts.get("校名") or counts.get("DOI") or counts.get("指导老师"):
        return "高"
    if counts.get("学院") or counts.get("职称") or counts.get("人脸") or counts.get("元数据"):
        return "中"
    return "未发现"

def parse_results(report_dir, base="", mode=""):
    p = os.path.join(report_dir, "明细_核验.json")
    if not os.path.exists(lp(p)):
        p = os.path.join(report_dir, "明细.json")
    if not os.path.exists(lp(p)):
        return {"files": [], "summary": {}}
    with open(lp(p), encoding="utf-8") as f:
        data = json.load(f)
    reviews = read_reviews(report_dir)
    files = []
    summary = {"校名": 0, "学院": 0, "DOI": 0, "指导老师": 0, "职称": 0, "人脸": 0, "元数据": 0,
               "人名": 0,
               "申报书通过": 0, "申报书不通过": 0, "申报书待人工": 0,
               "参考件文件": 0, "参考件命中": 0,
               "ai_files": 0, "ai_decl": 0, "ai_hits": 0, "ocr_hits": 0, "已复核": 0}
    for idx, r in enumerate(data, 1):
        counts = {"校名": 0, "学院": 0, "DOI": 0, "指导老师": 0, "职称": 0, "人脸": 0, "元数据": 0}
        pages = {}
        for h in r.get("hits", []):
            cat = h.get("cat", "")
            if cat in ("校名全称", "学校前名/简称", "校名简称"):
                counts["校名"] += 1; pages.setdefault("校名", set()).add(h.get("page"))
            elif cat == "二级学院名称":
                counts["学院"] += 1; pages.setdefault("学院", set()).add(h.get("page"))
            elif cat == "DOI":
                counts["DOI"] += 1; pages.setdefault("DOI", set()).add(h.get("page"))
            elif cat == "教师名单命中" or (cat == "指导老师标识" and h.get("verified_expose")):
                counts["指导老师"] += 1; pages.setdefault("指导老师", set()).add(h.get("page"))
            elif cat == "职称（待复核）" and h.get("verified_expose"):
                counts["职称"] += 1; pages.setdefault("职称", set()).add(h.get("page"))
            elif cat == "疑似未模糊人脸":
                counts["人脸"] += 1; pages.setdefault("人脸", set()).add(h.get("page"))
            elif cat == "文档元数据":
                counts["元数据"] += 1
            elif cat:
                counts[cat] = counts.get(cat, 0) + 1
                if isinstance(h.get("page"), int) and h["page"] > 0:
                    pages.setdefault(cat, set()).add(h["page"])
        d = r.get("declaration")
        is_decl = r.get("kind") == "申报书"
        verdict = (d or {}).get("verdict", "") if is_decl else ""
        decl_by = (d or {}).get("by", "") if is_decl else ""
        detail = (d or {}).get("detail", "") or r.get("note", "")
        ai_hits = sum(1 for h in r.get("hits", []) if h.get("by") == "llm")
        ocr_hits = sum(1 for h in r.get("hits", []) if h.get("by") == "ocr")
        ai_used = decl_by == "llm" or ai_hits > 0
        if ai_used:
            summary["ai_files"] += 1
        if decl_by == "llm":
            summary["ai_decl"] += 1
        summary["ai_hits"] += ai_hits
        summary["ocr_hits"] += ocr_hits
        if is_decl and not d:
            detail = detail or "未执行申报书表头检查（可在规则页开启）"
        elif is_decl and verdict == "待人工" and not detail:
            detail = "表头未能可靠识别，请人工核对申报者与负责人"
        # 明确标注为非遮掩版的副本属于参考件，不计入待提交件的风险统计
        is_ref = r.get("scope") == "非遮掩版"
        if is_ref:
            summary["参考件文件"] += 1
            summary["参考件命中"] += len(r.get("hits", []))
        else:
            if verdict == "通过": summary["申报书通过"] += 1
            elif verdict == "不通过": summary["申报书不通过"] += 1
            elif verdict: summary["申报书待人工"] += 1
            for k in ("校名", "学院", "DOI", "指导老师", "职称", "人脸", "元数据"):
                summary[k] += counts[k]
            summary["人名"] += (counts.get("疑似人名", 0) + counts.get("项目内人名", 0)
                                + counts.get("指导老师姓名", 0))
        pages_map = {}
        for k, v in pages.items():
            nums = sorted(x for x in v if isinstance(x, int) and x > 0)
            if nums:
                pages_map[k] = nums
        err = r.get("error") or ""
        rev = reviews.get(r.get("file", "")) or {}
        if rev.get("status"):
            summary["已复核"] += 1
        abs_file = ""
        if base:
            cand = os.path.join(base, r.get("file", ""))
            try:
                if os.path.exists(lp(cand)):
                    abs_file = cand
            except Exception:
                pass
        hit_levels = {h.get("level") for h in r.get("hits", [])
                      if h.get("level") in ("高", "中")
                      and (h.get("cat") not in ("指导老师标识", "职称（待复核）")
                           or h.get("verified_expose"))}
        if err:
            sev = "未检查"
        elif is_ref:
            sev = "参考件"
        elif verdict:
            sev = verdict
        elif "高" in hit_levels:
            sev = "高"
        elif "中" in hit_levels:
            sev = "中"
        else:
            sev = severity(counts)
        files.append({
            "seq": idx,
            "file": r.get("file", ""), "abs": abs_file, "project": r.get("project", ""),
            "kind": r.get("kind", ""), "pages": r.get("pages", 0),
            "scope": r.get("scope", ""), "counts": counts, "verdict": verdict,
            "decl_by": decl_by,
            "ai_hits": ai_hits, "ocr_hits": ocr_hits, "ai_used": ai_used,
            "detail": detail,
            "reviewed": bool(rev.get("status")),
            "review_note": rev.get("note", ""),
            "review_time": rev.get("time", ""),
            "error": err, "note": r.get("note", ""),
            "severity": sev,
            "pages_map": pages_map,
            "hits": [{"page": h.get("page"), "cat": h.get("cat"), "term": h.get("term"),
                      "snip": (h.get("snip") or "")[:160], "level": h.get("level", ""),
                      "by": h.get("by", ""),
                      "verified": h.get("verified_expose"),
                      "teacher_hint": h.get("is_teacher_hint")}
                     for h in (r.get("hits") or [])][:300],
        })
    return {"files": files, "summary": summary}

def friendly_error(e):
    """把常见技术异常翻译成使用者能看懂的说明。原始堆栈仍保留在日志里。"""
    text = " ".join(JOB.get("log", [])[-200:]) + " " + f"{type(e).__name__}: {e}"
    low = text.lower()
    if "permissionerror" in low or "permission denied" in low:
        return "文件被其他程序占用或没有写入权限（常见于 Excel/PDF 阅读器正打开报告文件）。请关闭该文件后重新检查。"
    if "password" in low or "encrypted" in low or "加密" in text:
        return "有 PDF 设置了打开密码或加密，无法读取内容。请提供未加密的版本。"
    if "winerror 3" in low or "filenotfound" in low or "no such file" in low:
        return "找不到文件或路径过长。请确认资料没有被移动，或把文件夹整体放到较短的路径（如较短的本地目录）后重试。"
    if "工具自己的安装包" in text:
        return "这是检查工具自己的安装包，不是申报资料。请改拖学院资料压缩包；要运行工具请解压后双击“启动界面.cmd”。"
    if "can't read onnx" in low or "无法读取 onnx" in low:
        return "人脸模型文件无法读取，通常是路径含中文或模型不完整。人脸检测已跳过，其它检查不受影响。"
    if "memoryerror" in low or "内存不足" in text:
        return "可用内存不足，检查被中断。请关闭其他程序后重试，或把资料分成几批检查；低配电脑会自动改为单进程。"
    if "no space" in low or "空间不足" in text:
        return "磁盘空间不足，无法生成报告。请清理磁盘后重试。"
    if "7z" in text and ("bad" in low or "corrupt" in low or "unexpected" in low):
        return "7Z 压缩包损坏或格式异常，请重新压缩后再试。"
    if "rar" in low and ("解压失败" in text or "not found" in low or "cannot" in low):
        return "RAR 解压失败。RAR 需要系统解压组件支持，建议改用 ZIP 或 7Z 格式。"
    if "不能对 null" in low or "winerror 2" in low:
        return "缺少解压组件或系统命令不可用，请改用 ZIP 格式压缩后重试。"
    if "connection" in low and ("11434" in text or "ollama" in low):
        return "本地模型服务（Ollama）没有响应，申报书表头将改用规则判断。可稍后在规则页检查模型地址，或关闭该功能。"
    return f"检查中断：{str(e)[:200]}"


def run_scripts(base, mode, job_dir, out_dir):
    env = os.environ.copy()
    env["MASK_AUDIT_ROOT"] = base
    env["MASK_AUDIT_CONFIG"] = RULES
    env["MASK_AUDIT_LIBS"] = LIBS
    env["MASK_AUDIT_OUT"] = out_dir
    env["MASK_AUDIT_CACHE"] = os.path.join(DATA_DIR, "cache")
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    scripts = ["run_check.py", "verify_college.py"]
    rules = load_json(RULES, {})
    try:
        workers = int(rules.get("workers") or 0)
        if workers > 0:
            env["MASK_AUDIT_WORKERS"] = str(workers)
    except Exception:
        pass
    if rules.get("checks", {}).get("prior_ocr", True):
        if any(f.endswith((".docx", ".doc")) and "遮掩问题" in f for f in os.listdir(lp(base))):
            scripts.append("prior_college.py")
    scripts.append("generate_report_college.py")
    total = len(scripts)
    for i, s in enumerate(scripts, 1):
        script = os.path.join(SCRIPTS, s)
        log(f">>> {s}")
        proc = subprocess.Popen([sys.executable, script, base], env=env, cwd=SCRIPTS,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        with LOCK:
            PROC["p"] = proc
        for line in proc.stdout:
            if proc.poll() is not None and line is None:
                break
            log(line)
            m = re.search(r"\[(\d+)/(\d+)\]", line)
            if m:
                cur = int(m.group(1)); alln = max(1, int(m.group(2)))
                with LOCK:
                    JOB["progress"] = int(((i - 1) + cur / alln) / total * 90)
            s = line.strip()
            if (s and not s.startswith(("Traceback", 'File "'))
                    and "Error:" not in s and "error:" not in s
                    and re.search(r"失败|错误|警告|提示|不可用|跳过|加密|占用", s)):
                with LOCK:
                    JOB["errors"].append(s[:300])
        code = proc.wait()
        with LOCK:
            PROC["p"] = None
        if code != 0:
            raise RuntimeError(f"{s} 退出码 {code}")
        with LOCK:
            JOB["progress"] = int(i / total * 90)

def job_thread(mode, source, job_dir, jid):
    try:
        src_name = re.sub(r"^[0-9a-f]{32}_", "", os.path.basename(source))
        try:
            free = shutil.disk_usage(job_dir).free
            if free < 800 * 1024 * 1024:
                raise RuntimeError("磁盘空间不足：解压和报告至少需要 800 MB 可用空间，"
                                   "请清理磁盘后重试。")
        except RuntimeError:
            raise
        except Exception:
            pass
        if mode == "zip":
            tag = re.sub(r'[\\/:*?"<>|]', "_", os.path.splitext(src_name)[0])[:40] or "压缩包"
            extract = os.path.join(job_dir, tag)
            os.makedirs(extract, exist_ok=True)
            log("解压压缩包...")
            safe_extract(source, extract)
            base = extract
        elif mode == "file":
            base = os.path.join(job_dir, "单文件检查")
            os.makedirs(base, exist_ok=True)
            shutil.copy2(source, os.path.join(base, "【遮掩版】" + src_name))
        else:
            base = source
        with LOCK:
            JOB["status"] = "running"
        out_dir = os.path.join(job_dir, "_report")
        os.makedirs(out_dir, exist_ok=True)
        run_scripts(base, mode, job_dir, out_dir)
        report_dst = os.path.join(REPORT_DIR, jid)
        if os.path.isdir(out_dir):
            if os.path.isdir(report_dst):
                shutil.rmtree(report_dst, ignore_errors=True)
            shutil.copytree(out_dir, report_dst)
        if mode == "folder":
            result_base = base
        else:
            # 压缩包/单文件的临时目录稍后会删除；把“有问题的原文件”留一份到报告里，
            # 这样历史报告也能点页码定位、打开原文件。
            result_base = os.path.join(report_dst, "原文件")
            probe = parse_results(report_dst, base)
            for f in probe.get("files", []):
                need = (f.get("hits") or f.get("error")
                        or f.get("verdict") in ("不通过", "待人工"))
                src_abs = f.get("abs")
                if not need or not src_abs or not os.path.exists(lp(src_abs)):
                    continue
                dst = os.path.join(result_base, f.get("file", ""))
                try:
                    os.makedirs(lp(os.path.dirname(dst)), exist_ok=True)
                    shutil.copy2(lp(src_abs), lp(dst))
                except Exception:
                    pass
        result = parse_results(report_dst, result_base, mode)
        files = result.get("files", [])
        if mode == "file" and not files:
            raise RuntimeError("这个文件没有进入检查范围：可能文件名含“项目全称/【……】”等占位标记，"
                               "或属于不支持的格式。请改名后重试。")
        overview = {
            "建议修改": sum(1 for f in files if f.get("severity") == "高"),
            "建议复核": sum(1 for f in files if f.get("severity") == "中"),
            "未检查": sum(1 for f in files if f.get("error")),
            "AI判定": int((result.get("summary") or {}).get("ai_files") or 0),
            "已复核": int((result.get("summary") or {}).get("已复核") or 0),
        }
        save_json(os.path.join(report_dst, "任务信息.json"), {
            "任务编号": jid, "版本": VERSION, "方式": mode, "来源": source,
            "资料路径": result_base,
            "开始时间": JOB.get("started_at") if JOB.get("id") == jid else "",
            "文件数": len(files),
            "概况": overview,
        })
        with LOCK:
            if JOB.get("id") == jid:
                JOB["result"] = result
                JOB["report_dir"] = report_dst
                JOB["progress"] = 100
                JOB["status"] = "done"
        shutil.rmtree(job_dir, ignore_errors=True)
        if mode != "folder" and os.path.abspath(source).startswith(os.path.abspath(UPLOAD_DIR)):
            try:
                os.remove(source)
            except Exception:
                pass
    except Exception as e:
        if JOB.get("id") == jid and JOB.get("status") == "cancelled":
            log("检查已取消")
            with LOCK:
                JOB["status"] = "cancelled"
                JOB["errors"] = ["检查已取消"]
            shutil.rmtree(job_dir, ignore_errors=True)
            return
        msg = friendly_error(e)
        log("错误：" + msg)
        log(traceback.format_exc()[-1200:])
        with LOCK:
            if JOB.get("id") == jid:
                JOB["status"] = "error"
                JOB["errors"] = [msg] + [x for x in JOB["errors"] if x != msg][:15]
                tail = [x for x in JOB["log"][-40:]
                        if re.search(r"(Error|Exception|Traceback|失败|错误)", x)
                        and not x.strip().startswith(("Traceback", 'File "'))]
                if tail:
                    JOB["errors"].append("技术细节：" + tail[-1].strip()[:220])
        shutil.rmtree(job_dir, ignore_errors=True)
        if mode != "folder" and os.path.abspath(source).startswith(os.path.abspath(UPLOAD_DIR)):
            try:
                os.remove(source)
            except Exception:
                pass

def kill_tree(proc):
    """结束检查进程及其子进程；并行检查会派生子进程，必须按进程树结束。"""
    if not proc:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=0x08000000)
            return
    except Exception:
        pass
    try:
        proc.terminate()
    except Exception:
        pass


def open_in_explorer(path):
    """在资源管理器中打开文件所在目录；失败时返回 False，由界面提示。"""
    if not path or not os.path.exists(lp(path)):
        return False
    target = path if os.path.isdir(path) else os.path.dirname(path)
    try:
        os.startfile(target)
        return True
    except Exception:
        try:
            subprocess.Popen(["explorer", target])
            return True
        except Exception:
            return False


def short_temp_copy(path):
    """把长路径文件复制到短临时路径，供预览/打开使用（定期清理一天前的副本）。"""
    ext = os.path.splitext(path)[1].lower()
    d = os.path.join(DATA_DIR, "open_tmp")
    os.makedirs(d, exist_ok=True)
    try:
        now = time.time()
        for n in os.listdir(d):
            p = os.path.join(d, n)
            if now - os.path.getmtime(p) > 86400:
                os.remove(p)
    except Exception:
        pass
    dst = os.path.join(d, uuid.uuid4().hex + ext)
    shutil.copy2(lp(path), lp(dst))
    return dst


def _launch(path):
    """用默认程序打开；长路径先复制到短路径，ShellExecute 再兜底。"""
    target = os.path.abspath(path)
    if len(target) >= 240:
        try:
            target = short_temp_copy(target)
        except Exception:
            pass
    try:
        os.startfile(target)
        return True
    except Exception:
        pass
    try:
        if os.name == "nt":
            import ctypes
            r = ctypes.windll.shell32.ShellExecuteW(None, "open", target, None, None, 1)
            return int(r) > 32
    except Exception:
        pass
    return False


def open_file_at(path, page=0):
    """用本机默认程序打开原文件；PDF 指定页码时交给浏览器内置阅读器定位。"""
    if not path or not os.path.exists(lp(path)):
        return False
    suffix = os.path.splitext(path)[1].lower()
    target = os.path.abspath(path)
    if len(target) >= 240:
        try:
            target = short_temp_copy(target)
        except Exception:
            target = os.path.abspath(path)
    try:
        if suffix == ".pdf" and page and int(page) > 0:
            import webbrowser
            from urllib.parse import quote
            url = "file:///" + quote(target.replace("\\", "/"))
            if webbrowser.open(url + f"#page={int(page)}"):
                return True
        os.startfile(target)
        return True
    except Exception:
        return _launch(path)


def open_with_dialog(path):
    """弹出 Windows“打开方式”选择框，让使用者自行选择 WPS / Word / 浏览器等。"""
    if not path or not os.path.exists(lp(path)):
        return False
    target = os.path.abspath(path)
    if len(target) >= 240:
        try:
            target = short_temp_copy(target)
        except Exception:
            pass
    try:
        if os.name == "nt":
            import ctypes
            r = ctypes.windll.shell32.ShellExecuteW(None, "openas", target, None, None, 1)
            if int(r) > 32:
                return True
    except Exception:
        pass
    try:
        subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", target])
        return True
    except Exception:
        return False


def _office_text(path, ext, page):
    """取 Office 指定页/幻灯片/工作表的纯文本。"""
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        return html.unescape(re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n")))
    if ext == ".pptx":
        with zipfile.ZipFile(path) as z:
            name = f"ppt/slides/slide{page}.xml"
            if name not in z.namelist():
                return ""
            xml = z.read(name).decode("utf-8", "ignore")
        return html.unescape(re.sub(r"<[^>]+>", "", xml.replace("</a:p>", "\n")))
    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            if page < 1 or page > len(wb.worksheets):
                return ""
            ws = wb.worksheets[page - 1]
            lines = []
            for row in ws.iter_rows(values_only=True):
                vals = [str(c) for c in row if c is not None and str(c).strip()]
                if vals:
                    lines.append("\t".join(vals))
            return "\n".join(lines)
        finally:
            wb.close()
    return ""


def _text_window(text, terms, width=700):
    """截取命中词附近的文字，避免整份文档塞进页面。"""
    if not text:
        return ""
    low = text.lower()
    pos = -1
    for t in terms or []:
        t = str(t or "")
        if not t:
            continue
        p = low.find(t.lower())
        if p >= 0:
            pos = p
            break
    if pos < 0:
        return text[:1600]
    a, b = max(0, pos - width), min(len(text), pos + width)
    return ("…" if a > 0 else "") + text[a:b] + ("…" if b < len(text) else "")


def preview_file(path, page=1, terms=None):
    """定位预览：PDF 渲染指定页并标出命中位置；Office 返回命中附近的文字。

    报告里的原文件路径可能很长（中文项目名层层嵌套），Windows 下直接打开会失败，
    这里统一先检查长路径，必要时复制到短临时路径再预览。
    """
    if not path:
        return {"ok": False, "error": "原文件不存在，无法预览。"}
    if not os.path.exists(lp(path)):
        return {"ok": False,
                "error": f"原文件不存在或已被移动。旧版本报告可能没有保留原文件，请用 V{VERSION} 重新检查后再定位。"}
    ext = os.path.splitext(path)[1].lower()
    try:
        page = max(1, int(page or 1))
    except Exception:
        page = 1
    terms = [str(t) for t in (terms or []) if str(t).strip()][:20]
    tmp = ""

    def short_copy():
        nonlocal tmp
        tmpdir = os.path.join(DATA_DIR, "preview_tmp")
        os.makedirs(tmpdir, exist_ok=True)
        tmp = os.path.join(tmpdir, uuid.uuid4().hex + ext)
        shutil.copy2(lp(path), lp(tmp))
        return tmp

    try:
        src = path
        if len(os.path.abspath(path)) >= 240:
            src = short_copy()
        if ext == ".pdf":
            import fitz
            try:
                doc = fitz.open(src)
            except Exception:
                if tmp:
                    raise
                doc = fitz.open(short_copy())
            try:
                total = len(doc)
                if page > total:
                    page = total
                pg = doc[page - 1]
                for t in terms:
                    try:
                        for rect in pg.search_for(t)[:40]:
                            pg.draw_rect(rect, color=(1, 0.78, 0.2), width=1.2,
                                         fill=(1, 1, 0.2), fill_opacity=0.28, overlay=True)
                    except Exception:
                        pass
                pix = pg.get_pixmap(dpi=115)
                img = "data:image/png;base64," + base64.b64encode(
                    pix.tobytes("png")).decode("ascii")
                text = pg.get_text("text")
            finally:
                doc.close()
            note = "" if text.strip() else "该页没有文本层，可能是扫描件，无法标出命中位置。"
            return {"ok": True, "kind": "pdf", "image": img, "text": text[:6000],
                    "page": page, "pages": total, "note": note}
        if ext not in (".docx", ".pptx", ".xlsx"):
            return {"ok": False, "error": "该格式暂不支持预览，请打开原文件"}
        text = _office_text(src, ext, page)
        if not text.strip():
            return {"ok": True, "kind": "text", "text": "", "page": page,
                    "note": "没有读取到文字（可能为纯图片），请直接打开原文件查看。"}
        kind_name = {".docx": "文档", ".pptx": "幻灯片", ".xlsx": "工作表"}.get(ext, "文件")
        return {"ok": True, "kind": "text", "text": _text_window(text, terms), "page": page,
                "note": f"仅显示{kind_name}中命中位置附近的文字，完整内容请打开原文件。"}
    except Exception as e:
        return {"ok": False, "error": f"预览失败：{str(e)[:120]}。可直接点“打开原文件”查看。"}
    finally:
        if tmp:
            try:
                os.remove(lp(tmp))
            except Exception:
                pass


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj=None, ctype="application/json"):
        data = b"" if obj is None else (obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("application/json", "text/")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            p = os.path.join(UI_DIR, "index.html")
            with open(lp(p), "rb") as f:
                self._send(200, f.read(), "text/html")
            return
        if u.path == "/api/state":
            # 报告目录被删除（网页删除或用户手动清理）后，同步清掉界面上的旧结果
            with LOCK:
                rd = JOB.get("report_dir") or ""
                if rd and not os.path.isdir(rd):
                    JOB["report_dir"] = ""
                    JOB["result"] = None
            self._send(200, {"job": JOB, "accepted": os.path.exists(ACCEPT),
                             "version": VERSION,
                             "rules": load_json(RULES, {}),
                             "ai": ai_status(),
                             "reports": list_reports()})
            return
        if u.path == "/api/ai/status":
            self._send(200, ai_status())
            return
        if u.path == "/api/note":
            p = parse_qs(u.query).get("path", [""])[0]
            rp = valid_report_path(p)
            if not rp:
                self._send(404, {"error": "报告不存在或已被删除"}); return
            self._send(200, {"path": rp, "note": read_report_note(rp)})
            return
        if u.path in ("/pack/template", "/pack/prompt", "/pack/switches"):
            fname = {"/pack/template": "规则包模板.json", "/pack/prompt": "提示句.txt"}.get(
                u.path, "switches.json")
            p = os.path.join(PACK_DIR if u.path != "/pack/switches" else APP_DIR, fname)
            if not os.path.exists(lp(p)):
                self._send(404, {"error": "文件缺失"}); return
            ctype = "application/json" if fname.endswith(".json") else "text/plain"
            with open(lp(p), "rb") as f:
                self._send(200, f.read(), ctype)
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0))
        try:
            if u.path == "/api/upload":
                name = parse_qs(u.query).get("name", ["upload.bin"])[0]
                name = safe_upload_name(name)
                path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}_{name}")
                remaining = n
                with open(path, "wb") as f:
                    while remaining > 0:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                self._send(200, {"path": path, "name": name})
                return
            body = self.rfile.read(n) if n else b""
            if u.path == "/api/ai/install":
                d = {}
                if body:
                    try:
                        d = json.loads(body.decode("utf-8"))
                    except Exception:
                        d = {}
                if not ai_status().get("runtime_ready"):
                    self._send(400, {"error": "未找到 runtime\\python.exe，请在完整便携包中运行本工具"})
                    return
                if not ai_install_async(bool(d.get("force"))):
                    self._send(409, {"error": "AI 插件正在安装，请等待当前任务完成"})
                    return
                self._send(200, {"ok": True})
                return
            if u.path == "/api/ai/cancel":
                with AI_LOCK:
                    AI_INSTALL["cancel"] = True
                self._send(200, {"ok": True})
                return
            if u.path == "/api/ai/start":
                if not ai_installed():
                    self._send(400, {"error": "AI 插件尚未安装"})
                    return
                try:
                    ok = _ai_start(timeout=180)
                except Exception as e:
                    self._send(500, {"error": str(e)})
                    return
                self._send(200, {"ok": ok, "running": _probe_ai(force=True),
                                 "error": "" if ok else "模型未在 180 秒内就绪，请查看 ai\\run\\ai.log"})
                return
            if u.path == "/api/ai/stop":
                if not ai_installed():
                    self._send(400, {"error": "AI 插件尚未安装"})
                    return
                try:
                    _ai_stop()
                except Exception as e:
                    self._send(500, {"error": str(e)})
                    return
                self._send(200, {"ok": True})
                return
            if u.path == "/api/ai/uninstall":
                try:
                    _ai_uninstall()
                except Exception as e:
                    self._send(500, {"error": str(e)})
                    return
                self._send(200, {"ok": True})
                return
            if u.path == "/api/accept":
                save_json(ACCEPT, {"accepted": True, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
                self._send(200, {"ok": True}); return
            if u.path == "/api/rules":
                save_json(RULES, json.loads(body.decode("utf-8")))
                self._send(200, {"ok": True}); return
            if u.path == "/api/pack":
                try:
                    rules = apply_pack(json.loads(body.decode("utf-8")))
                except ValueError as e:
                    self._send(400, {"error": str(e)}); return
                self._send(200, {"ok": True, "pack_meta": rules.get("pack_meta", {})}); return
            if u.path == "/api/pack/llm":
                d = json.loads(body.decode("utf-8"))
                src = d.get("path", "")
                if not src or not os.path.exists(src):
                    self._send(400, {"error": "指南文件不存在"}); return
                try:
                    rules_now = load_json(RULES, {})
                    if not _sw_on(rules_now, "ai.enable", True) or \
                            not _sw_on(rules_now, "ai.pack", True):
                        raise ValueError("“AI 增强 - 规则包生成”开关已关闭，"
                                         "请先到规则配置里打开该开关。")
                    if rules_now.get("llm", {}).get("enabled") is not True:
                        raise ValueError("本地模型默认关闭。如需使用，请在规则配置里勾选"
                                         "“启用本地语义模型”，并确认 Ollama 已启动。")
                    text = extract_document_text(src)
                    if len(text.strip()) < 50:
                        raise ValueError("指南没有可用文字，可能是扫描件，请提供文本版或先做 OCR")
                    pack = llm_guide_pack(text)
                    rules = apply_pack(pack)
                    self._send(200, {"ok": True, "pack_meta": rules.get("pack_meta", {})})
                except urllib.error.URLError:
                    self._send(400, {"error": "本地模型没有响应，请确认 Ollama 已启动并加载模型"})
                except json.JSONDecodeError:
                    self._send(400, {"error": "本地模型输出不是合法 JSON，请重试或改用提示句方式"})
                except ValueError as e:
                    self._send(400, {"error": str(e)})
                finally:
                    if os.path.abspath(src).startswith(os.path.abspath(UPLOAD_DIR)):
                        try:
                            os.remove(src)
                        except Exception:
                            pass
                return
            if u.path == "/api/run":
                d = json.loads(body.decode("utf-8"))
                mode = d.get("mode"); source = d.get("path", "")
                if not source or (mode != "folder" and not os.path.exists(lp(source))):
                    self._send(400, {"error": "路径无效"}); return
                if mode == "folder" and not os.path.isdir(lp(source)):
                    self._send(400, {"error": "文件夹不存在，请检查路径后重试"}); return
                if mode == "file" and os.path.splitext(source)[1].lower() not in (".pdf", ".docx", ".pptx", ".xlsx"):
                    self._send(400, {"error": "单个文件仅支持 PDF、Word、PowerPoint、Excel（2007 及以上格式）"}); return
                if mode == "zip" and os.path.splitext(source)[1].lower() not in (".zip", ".7z", ".rar"):
                    self._send(400, {"error": "压缩包仅支持 ZIP、7Z、RAR"}); return
                if mode == "zip" and not os.path.exists(lp(source)):
                    self._send(400, {"error": "压缩包不存在，请重新拖入"}); return
                jid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
                job_dir = os.path.join(DATA_DIR, "jobs", jid)
                with LOCK:
                    if JOB.get("status") in ("starting", "running"):
                        busy = True
                    else:
                        busy = False
                        JOB.update({"id": jid, "status": "starting", "progress": 0, "log": [],
                                    "errors": [], "result": None, "report_dir": "",
                                    "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                    "started_ts": time.time(), "mode": mode})
                if busy:
                    self._send(409, {"error": "已有检查在进行中，请等待完成或先点击“取消检查”后再试"})
                    return
                os.makedirs(job_dir, exist_ok=True)
                threading.Thread(target=job_thread, args=(mode, source, job_dir, jid),
                                 daemon=True).start()
                self._send(200, {"ok": True, "id": jid}); return
            if u.path == "/api/cancel":
                with LOCK:
                    JOB["status"] = "cancelled"
                    p = PROC.get("p")
                if p:
                    kill_tree(p)
                self._send(200, {"ok": True}); return
            if u.path == "/api/report":
                d = json.loads(body.decode("utf-8"))
                rp = valid_report_path(d.get("path", ""))
                if not rp:
                    self._send(404, {"error": "报告不存在或已被删除"}); return
                meta = load_json(os.path.join(rp, "任务信息.json"), {})
                base = meta.get("资料路径") or ""
                if not base and meta.get("方式") == "folder":
                    src = meta.get("来源") or ""
                    if os.path.isdir(lp(src)):
                        base = src
                self._send(200, {
                    "id": os.path.basename(rp), "path": rp,
                    "result": parse_results(rp, base, meta.get("方式", "")),
                    "meta": meta,
                    "note": read_report_note(rp),
                })
                return
            if u.path == "/api/note":
                d = json.loads(body.decode("utf-8"))
                rp = valid_report_path(d.get("path", ""))
                if not rp:
                    self._send(404, {"error": "报告不存在或已被删除"}); return
                save_report_note(rp, str(d.get("note") or "")[:20000])
                self._send(200, {"ok": True, "time": time.strftime("%H:%M:%S")}); return
            if u.path == "/api/review":
                d = json.loads(body.decode("utf-8"))
                rp = valid_report_path(d.get("path", ""))
                if not rp:
                    self._send(404, {"error": "报告不存在或已被删除"}); return
                key = str(d.get("file") or "")
                if not key:
                    self._send(400, {"error": "缺少文件标识"}); return
                status = bool(d.get("status"))
                note = str(d.get("note") or "")[:500]
                try:
                    seq = int(d.get("seq") or 0)
                except Exception:
                    seq = 0
                save_review(rp, key, status, note, seq)
                with LOCK:
                    rd = os.path.abspath(JOB.get("report_dir") or "")
                    if rd and rd == os.path.abspath(rp):
                        for f in ((JOB.get("result") or {}).get("files") or []):
                            if f.get("file") == key:
                                f["reviewed"] = status
                                f["review_note"] = note if status else ""
                warn = sync_review_excel(rp, seq, status, note)
                self._send(200, {"ok": True, "excel": warn}); return
            if u.path == "/api/open-report":
                d = json.loads(body.decode("utf-8"))
                p = d.get("path", "")
                self._send(200, {"ok": open_in_explorer(p)}); return
            if u.path == "/api/delete-report":
                d = json.loads(body.decode("utf-8"))
                ok = delete_report_dir(d.get("path", ""))
                self._send(200 if ok else 400, {"ok": ok, "error": "" if ok else "报告不存在或不在报告目录内"})
                return
            if u.path == "/api/delete-reports":
                d = json.loads(body.decode("utf-8"))
                removed = sum(1 for p in (d.get("paths") or []) if delete_report_dir(p))
                self._send(200, {"ok": True, "removed": removed})
                return
            if u.path == "/api/open-file":
                d = json.loads(body.decode("utf-8"))
                ok = open_file_at(d.get("path", ""), d.get("page") or 0)
                self._send(200 if ok else 400,
                           {"ok": ok, "error": "" if ok else "文件不存在或无法打开"})
                return
            if u.path == "/api/preview":
                d = json.loads(body.decode("utf-8"))
                self._send(200, preview_file(d.get("path", ""), d.get("page") or 1,
                                             d.get("terms") or []))
                return
            if u.path == "/api/open-with":
                d = json.loads(body.decode("utf-8"))
                ok = open_with_dialog(d.get("path", ""))
                self._send(200 if ok else 400,
                           {"ok": ok, "error": "" if ok else "文件不存在或无法打开"})
                return
            if u.path == "/api/open-folder":
                d = json.loads(body.decode("utf-8"))
                ok = open_in_explorer(d.get("path", ""))
                self._send(200 if ok else 400, {"ok": ok, "error": "" if ok else "文件或目录不存在，可能已被移动"})
                return
            self._send(404, {"error": "not found"})
        except Exception as e:
            self._send(500, {"error": str(e)})

    def log_message(self, *args):
        pass

def main():
    port = int(os.environ.get("MASK_AUDIT_PORT", "8765"))
    for p in range(port, port + 10):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    else:
        print("没有可用端口（8765-8774 均被占用），请关闭占用端口的程序后重试。")
        sys.exit(2)
    print(f"MaskAudit UI V{VERSION}: http://127.0.0.1:{p}")
    print("数据只在本机处理，不会上传；关闭本窗口即可停止服务。")
    try:
        os.startfile(f"http://127.0.0.1:{p}")
    except Exception:
        pass
    srv.serve_forever()

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        tb = traceback.format_exc()
        print(tb)
        try:
            with open(os.path.join(APP_DIR, "启动错误.txt"), "w", encoding="utf-8") as f:
                f.write(tb)
        except Exception:
            pass
        sys.exit(1)
