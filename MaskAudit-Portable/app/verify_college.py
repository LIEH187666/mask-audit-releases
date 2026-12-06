# -*- coding: utf-8 -*-
"""复核模糊命中（指导老师/职称）：本地模型可用时用模型，不可用时用规则兜底。
用法：python verify_college.py 管理学院
"""
import os, sys, json, re, time, urllib.request


def lp(path):
    """Windows 长路径兼容。"""
    if os.name != "nt":
        return path
    p = os.path.abspath(path)
    if p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\" + p if len(p) >= 245 else p


APP_DIR = os.path.dirname(os.path.abspath(__file__))
COLLEGE = sys.argv[1] if len(sys.argv) > 1 else "管理学院"
ROOT = os.environ.get("MASK_AUDIT_ROOT", "")
CFG_PATH = os.environ.get("MASK_AUDIT_CONFIG") or os.path.join(APP_DIR, "rules.json")
CFG = json.load(open(lp(CFG_PATH), encoding="utf-8"))
ROOT = ROOT or (CFG.get("paths") or {}).get("data_root") or ""
if not ROOT and not os.path.isdir(lp(COLLEGE)):
    raise SystemExit("未指定资料根目录：请设置 MASK_AUDIT_ROOT 或在 rules.json 的 paths.data_root 中填写。")
MODEL = CFG.get("llm", {}).get("model", "qwen3.5-9b:q6")
LLM_BASE = (CFG.get("llm", {}).get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
LLM_URL = LLM_BASE + "/api/chat"

if os.path.isdir(lp(COLLEGE)):
    BASE = os.path.abspath(COLLEGE)
else:
    BASE = [os.path.join(ROOT, d) for d in os.listdir(lp(ROOT))
            if COLLEGE in d and os.path.isdir(lp(os.path.join(ROOT, d)))][0]
OUT = os.environ.get("MASK_AUDIT_OUT") or os.path.join(BASE, "_遮眼检查报告")
DETAIL = os.path.join(OUT, "明细.json")


def llm_available():
    try:
        req = urllib.request.Request(LLM_BASE + "/api/tags")
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
        return True
    except Exception:
        return False


def llm(prompt, max_tokens=80, timeout=120):
    body = json.dumps({"model": MODEL,
                       "messages": [{"role": "user", "content": prompt}],
                       "think": False, "stream": False,
                       "options": {"temperature": 0.1, "num_predict": max_tokens}}).encode()
    req = urllib.request.Request(LLM_URL, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode()).get("message", {}).get("content", "") or ""


data = json.load(open(lp(DETAIL), encoding="utf-8"))
AMB = {"指导老师标识", "职称（待复核）"}
tpl = ("你是挑战杯匿名审查助手。判断这段文字是否“真实暴露”本校指导老师信息或学校信息。\n"
       "判定规则：\n"
       "1) 只有“指导老师/指导教师/导师”等称谓、后面没有具体姓名 → false；\n"
       "2) 出现具体姓名，或姓名+职称/头衔，可以识别到人 → true；\n"
       "3) 已用 XXXX、白框、马赛克、“已遮掩/已匿名”等替代 → false；\n"
       "4) 泛指老师/教授、引用外部学者、学生姓名、与本校无关高校 → false。\n"
       "只输出 JSON：{\"expose\":true 或 false}\n片段：\n")

targets = [(rec, h) for rec in data for h in rec.get("hits", []) if h.get("cat") in AMB]
total = len(targets)
enabled = CFG.get("llm", {}).get("enabled") is True
available = enabled and llm_available()
mode = "本地模型" if available else ("规则兜底（未启用本地模型）" if not enabled else "规则兜底")
print(f"待复核 {total} 项 | 方式：{mode}")

hit = 0
fails = 0
budget = float(CFG.get("llm_time_budget_sec", 600))
t0 = time.time()
for i, (rec, h) in enumerate(targets, 1):
    print(f"[{i}/{max(total,1)}] 复核中")
    use_llm = available and fails < 3 and (time.time() - t0) < budget
    if use_llm:
        try:
            m = re.search(r"\{.*?\}", llm(tpl + h.get("snip", "")), re.S)
            h["verified_expose"] = bool(json.loads(m.group(0)).get("expose")) if m else None
            fails = 0
        except Exception:
            fails += 1
            h["verified_expose"] = None
    elif h.get("cat") == "指导老师标识":
        # 无模型时：出现“指导老师”且后接姓名，按规则视为暴露
        h["verified_expose"] = bool(h.get("name"))
    else:
        h["verified_expose"] = None
    if h.get("verified_expose"):
        hit += 1
    if not available and i == 1:
        rec["note"] = ((rec.get("note") + "；") if rec.get("note") else "") + \
            "未使用本地模型，指导老师按标识规则判断，职称类建议人工复核"

used = time.time() - t0
print("待复核", total, "| 真实暴露", hit, "| 方式", mode,
      "| 用时 %.1f 秒" % used,
      "（超过预算后剩余项按规则处理）" if used >= budget else "")
json.dump(data, open(lp(os.path.join(OUT, "明细_核验.json")), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("输出", os.path.join(OUT, "明细_核验.json"))
