# -*- coding: utf-8 -*-
"""Ollama 兼容层：把主程序的 /api/chat 请求转发给本地 llama-server。

主程序原本只认 Ollama 接口；这个脚本在 127.0.0.1:11499 提供一个兼容接口，
后面用 llama.cpp 的 llama-server 加载 ai\\models 里的 GGUF 模型。
全部在本机运行，不联网、不上传。
"""
import os
import re
import sys
import json
import time
import signal
import atexit
import argparse
import subprocess
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import urllib.request

AI_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN_DIR = os.path.join(AI_DIR, "run")
os.makedirs(RUN_DIR, exist_ok=True)
LOG_PATH = os.path.join(RUN_DIR, "ai.log")
LLAMA_LOG = os.path.join(RUN_DIR, "llama.log")
PID_PATH = os.path.join(RUN_DIR, "shim.pid")

MODEL = ""
BACKEND = {"proc": None, "port": 0}


def log(msg):
    line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg)
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 2 * 1024 * 1024:
            os.remove(LOG_PATH)
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def find_model(explicit):
    if explicit and os.path.exists(explicit):
        return explicit
    models_dir = os.path.join(AI_DIR, "models")
    if os.path.isdir(models_dir):
        for name in sorted(os.listdir(models_dir)):
            if name.lower().endswith(".gguf"):
                return os.path.join(models_dir, name)
    return ""


def backend_ready(port, timeout=240, proc=None):
    url = "http://127.0.0.1:%d/health" % port
    start = time.time()
    while time.time() - start < timeout:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


def stop_backend():
    proc = BACKEND.get("proc")
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=8)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    BACKEND["proc"] = None


def start_backend(llama, model, port, ctx, threads):
    logf = open(LLAMA_LOG, "a", encoding="utf-8")
    cmd = [llama, "-m", model, "--host", "127.0.0.1", "--port", str(port),
           "-c", str(ctx), "-t", str(threads), "-ngl", "0", "-np", "1", "--jinja"]
    log("启动引擎：" + " ".join(cmd))
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, creationflags=flags)
    BACKEND["proc"] = proc
    BACKEND["port"] = port
    if not backend_ready(port, 240, proc):
        log("引擎启动失败或超时，详见 " + LLAMA_LOG)
        stop_backend()
        return False
    log("引擎就绪：127.0.0.1:%d" % port)
    return True


def extract_json(text):
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except Exception:
        return None


BAN_WORDS = ("情况", "信息", "名单", "成员", "负责", "申报", "团队", "指导",
             "姓名", "性别", "职务", "职称", "学院", "专业", "电话", "邮箱",
             "项目", "课题", "本人", "本院", "该校", "附件", "同上", "待定",
             "未填", "空白", "根据", "按照", "详见")
SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛"
    "奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康"
    "伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮蓝"
    "闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯昝管卢莫经房裘缪干解"
    "应宗丁宣邓郁单杭洪包诸左石崔吉钮龚程嵇邢滑裴陆荣翁荀羊惠甄曲家封芮羿储靳汲邴糜松井段富"
    "巫乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘厉戎祖武符刘景詹束龙叶幸司韶黎薄印"
    "宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴胥能苍双闻莘党翟谭贡劳逄姬申扶堵冉宰郦雍桑桂濮牛寿"
    "通边扈燕冀浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘匡国文"
    "寇广禄阙东欧沃利蔚越隆师巩聂晁勾敖融冷辛那简饶曾沙鞠丰巢关相查后荆红游权盖益桓公"
)
COMPOUND_SURNAMES = ("欧阳", "司马", "上官", "诸葛", "东方", "皇甫", "尉迟", "公羊", "赫连",
                     "澹台", "公孙", "慕容", "长孙", "宇文", "司徒", "司空", "令狐", "轩辕")


def field_value(text, labels):
    """从表头文本里取字段值（同一行冒号后优先，其次下一行）。"""
    lines = [x.strip() for x in re.split(r"[\r\n]+", text or "") if x.strip()]
    for i, line in enumerate(lines):
        for lab in labels:
            m = re.search(re.escape(lab) + r"[\s:：、,，]*(.*)$", line)
            if not m:
                continue
            value = m.group(1).strip()
            if not value and i + 1 < len(lines):
                value = lines[i + 1]
            if value:
                return value
    return ""


def pick_name(value):
    for piece in re.split(r"[、,，;；/|\s]+", value or ""):
        piece = re.sub(r"[（(][^）)]{0,12}[）)]", "", piece).strip("：:。.· ")
        piece = re.sub(r"(教授|副教授|讲师|老师|教师|同学|同志|先生|女士)$", "", piece)
        m = re.match(r"[\u4e00-\u9fa5·]{2,5}", piece)
        if not m:
            continue
        name = m.group(0)
        if any(w in name for w in BAN_WORDS):
            continue
        if "·" in name:
            if 2 <= len(name) <= 10:
                return name
            continue
        if name[:2] in COMPOUND_SURNAMES:
            if 3 <= len(name) <= 4:
                return name
            continue
        if 2 <= len(name) <= 3 and name[0] in SURNAMES:
            return name
    return ""


def rule_decl_verdict(text):
    """先用规则判断；能确定就立刻返回，不必等模型。

    这样简单表头不会被小模型带偏，模型只处理规则读不出来的复杂排版。
    """
    masked = re.search(
        r"(项目申报者|申报者|申报人|项目负责人|负责人)[\s:：、,，]*"
        r"([*＊xX×]{2,}|已打码|已遮掩|已匿名|空白|无)", text or "")
    if masked:
        return {"verdict": "待人工", "declaration_count": 0, "same_person": False,
                "reason": "表头姓名已打码或留空，请人工确认"}
    app = pick_name(field_value(text, ("项目申报者", "申报者", "申报人", "第一申报人")))
    leader = pick_name(field_value(text, ("项目负责人", "负责人")))
    if app and not leader:
        return {"verdict": "待人工", "declaration_count": 1, "same_person": False,
                "reason": "未找到负责人字段，请人工核对"}
    if app and leader:
        same = app == leader
        return {"verdict": "通过" if same else "不通过", "declaration_count": 1,
                "same_person": same,
                "reason": "规则核对（表头一致）" if same else "规则核对（表头不一致）"}
    return None


def normalize_decl(content, decl_text):
    """把模型输出规整成主程序要的 JSON，并做三条硬性防误判。

    1) 表头姓名打码/留空 -> 待人工；
    2) 找不到负责人字段 -> 待人工；
    3) same_person=false -> 不通过（避免小模型把“不同”说成“通过”）。
    同时去掉 reason 里的姓名，避免报告里二次泄露。
    """
    masked = re.search(
        r"(项目申报者|申报者|申报人|项目负责人|负责人)[\s:：、,，]*"
        r"([*＊xX×]{2,}|已打码|已遮掩|已匿名|空白|无)", decl_text or "")
    has_leader = bool(re.search(r"(项目负责人|负责人)", decl_text or ""))
    if masked or not has_leader:
        reason = ("表头姓名已打码或留空，请人工确认" if masked
                  else "未找到负责人字段，请人工核对")
        return json.dumps({"verdict": "待人工", "declaration_count": 0 if masked else None,
                           "same_person": False, "reason": reason}, ensure_ascii=False)
    data = extract_json(content) or {}
    verdict = str(data.get("verdict") or "待人工")
    same = data.get("same_person")
    count = data.get("declaration_count")
    if verdict == "待人工" or same is None:
        return json.dumps({"verdict": "待人工", "declaration_count": count,
                           "same_person": None,
                           "reason": "本地模型无法确认表头，请人工核对"},
                          ensure_ascii=False)
    if same is False:
        verdict = "不通过"
    elif same is True:
        verdict = "通过"
    reason = "本地模型判断（表头一致）" if verdict == "通过" else "本地模型判断（表头不一致）"
    return json.dumps({"verdict": verdict, "declaration_count": count,
                       "same_person": same, "reason": reason}, ensure_ascii=False)


class Handler(BaseHTTPRequestHandler):
    server_version = "MaskAuditAIShim/0.1"
    protocol_version = "HTTP/1.1"

    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/api/tags"):
            name = os.path.basename(MODEL)[:-5] if MODEL.endswith(".gguf") else "local"
            size = os.path.getsize(MODEL) if MODEL and os.path.exists(MODEL) else 0
            self._send(200, {"models": [{
                "name": name, "model": name, "size": size,
                "modified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "details": {"family": "qwen", "parameter_size": "1.7B",
                            "quantization_level": "Q4_K_M"}}]})
        elif self.path.startswith("/api/version"):
            self._send(200, {"version": "0.1.1"})
        elif self.path.startswith("/health"):
            self._send(200, {"ok": True})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/chat"):
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception as e:
            self._send(400, {"error": "bad request: %s" % e})
            return
        messages = []
        for m in req.get("messages") or []:
            messages.append({"role": m.get("role") or "user",
                             "content": str(m.get("content") or "")})
        options = req.get("options") or {}
        max_tokens = int(options.get("num_predict") or 400)
        is_decl = bool(messages) and "你是挑战杯匿名审查助手" in messages[-1]["content"]
        decl_text = ""
        if is_decl:
            # 申报书表头：开启 Qwen3 的思考，判断更稳；输出后再做硬性防误判
            top = messages[-1]["content"]
            decl_text = top.split("文本：", 1)[-1]
            messages[-1]["content"] = top.replace("/no_think", "")
            max_tokens = max(900, max_tokens)
        elif messages and req.get("think") is False and "/no_think" not in messages[-1]["content"]:
            # 复核脚本等场景：明确关闭思考，避免思考占满较短的输出预算
            messages[-1]["content"] = "/no_think\n" + messages[-1]["content"]
        if is_decl:
            quick = rule_decl_verdict(decl_text)
            if quick is not None:
                content = json.dumps(quick, ensure_ascii=False)
                log("表头判定（规则）：" + quick["verdict"])
                self._send(200, {"model": "local",
                                 "message": {"role": "assistant", "content": content},
                                 "done": True})
                return
        payload = json.dumps({
            "model": "local",
            "messages": messages,
            "stream": False,
            "temperature": options.get("temperature", 0.1),
            "max_tokens": max_tokens,
        }).encode("utf-8")
        url = "http://127.0.0.1:%d/v1/chat/completions" % BACKEND["port"]
        try:
            rq = urllib.request.Request(url, data=payload,
                                        headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(rq, timeout=600) as r:
                data = json.loads(r.read().decode("utf-8", "ignore"))
            content = (((data.get("choices") or [{}])[0].get("message") or {})
                       .get("content") or "")
            if "<｜end▁of▁thinking｜>" in content:
                content = content.split("<｜end▁of▁thinking｜>")[-1].strip()
            if is_decl:
                content = normalize_decl(content, decl_text)
                try:
                    log("表头判定：" + json.loads(content).get("verdict", ""))
                except Exception:
                    pass
            self._send(200, {"model": "local",
                             "message": {"role": "assistant", "content": content},
                             "done": True})
        except Exception as e:
            log("转发失败：%s" % e)
            self._send(503, {"error": "本地模型暂时不可用：%s" % e})


def main():
    global MODEL
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=11499)
    parser.add_argument("--backend-port", type=int, default=11500)
    parser.add_argument("--ctx", type=int, default=8192)
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--model", default="")
    parser.add_argument("--llama", default="")
    args = parser.parse_args()

    llama = args.llama or os.path.join(AI_DIR, "llama", "llama-server.exe")
    MODEL = find_model(args.model)
    if not os.path.exists(llama):
        log("找不到推理引擎：" + llama)
        return 2
    if not MODEL:
        log("找不到模型文件（ai\\models\\*.gguf）")
        return 2

    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        log("AI 模型已在运行（端口 %d 被占用）" % args.port)
        return 0

    try:
        with open(PID_PATH, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    atexit.register(stop_backend)
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: sys.exit(0))
        except Exception:
            pass

    threads = args.threads or max(2, min(8, os.cpu_count() or 4))
    log("模型：" + os.path.basename(MODEL) + " | 线程：" + str(threads))
    if not start_backend(llama, MODEL, args.backend_port, args.ctx, threads):
        try:
            os.remove(PID_PATH)
        except Exception:
            pass
        return 3
    log("Ollama 兼容接口：http://127.0.0.1:%d" % args.port)
    try:
        server.serve_forever()
    finally:
        stop_backend()
        try:
            os.remove(PID_PATH)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
