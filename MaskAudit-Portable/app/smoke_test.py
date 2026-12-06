# -*- coding: utf-8 -*-
"""遮掩检查冒烟测试：自动生成样例资料，跑完整流程并断言结果。

用法（在 MaskAudit-App 目录）：
    python smoke_test.py
    python smoke_test.py --keep      # 保留临时目录，便于排查

覆盖：文本命中、结论措辞、Excel 生成、复核脚本、并行检查、结果缓存。
"""
import os, sys, json, shutil, subprocess, tempfile, zipfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
KEEP = "--keep" in sys.argv


def pick_dir(candidates, marker):
    for c in candidates:
        if c and os.path.exists(os.path.join(c, marker)):
            return os.path.abspath(c)
    return ""


SCRIPTS = os.environ.get("MASK_AUDIT_SCRIPTS") or pick_dir([
    os.path.join(HERE, "scripts"),
    HERE,
], "run_check.py")
LIBS = os.environ.get("MASK_AUDIT_LIBS") or pick_dir([
    os.path.join(HERE, "pylibs"),
    os.path.join(HERE, "..", "pylibs"),
    os.path.join(HERE, "..", "..", "pylibs"),
], "fitz")
RULES = os.environ.get("MASK_AUDIT_CONFIG") or os.path.join(HERE, "rules.json")

CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
      '</Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>')


def make_docx(path, paragraphs):
    body = "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % t for t in paragraphs)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>%s</w:body></w:document>' % body)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", doc)


def run(script, base, env, timeout=600):
    cmd = [sys.executable, os.path.join(SCRIPTS, script), base]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=SCRIPTS, env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return p, round(time.time() - t0, 1)


def fail(msg, detail=""):
    print("[FAIL] " + msg)
    if detail:
        print(detail[-1500:])
    if not KEEP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1)


TMP = tempfile.mkdtemp(prefix="maskaudit_smoke_")
OUT = os.path.join(TMP, "out")
os.makedirs(os.path.join(TMP, "管理学院"), exist_ok=True)
make_docx(os.path.join(TMP, "管理学院", "【遮掩版】申报书.docx"),
          ["湛江科技学院 管理学院", "申报者：张三", "负责人：李四",
           "团队成员：赵六", "指导老师：王五"])
make_docx(os.path.join(TMP, "管理学院", "调研报告.docx"),
          ["湛江科技学院 外国语学院 调研报告", "指导老师：王五 教授", "调研成员：赵六"])
# 回归样本：称谓本身不算违规，只有真实姓名才算
make_docx(os.path.join(TMP, "管理学院", "老师测试.docx"),
          ["本项目由指导老师指导完成", "指导教师（已匿名）", "指导老师：已遮挡",
           "指导老师：张三", "指导老师签字", "指导教师姓名"])
# 回归样本：正文人名核查
make_docx(os.path.join(TMP, "管理学院", "人名核查.docx"),
          ["项目成员：孙七、周八。", "王五负责本次调研指导。", "学院组织本次比赛。"])
# 回归样本：团队表里多人，但项目负责人与申报者一致
make_docx(os.path.join(TMP, "管理学院", "【遮掩版】团队申报书.docx"),
          ["项目申报书", "申报者：张三", "团队成员：李四、王五", "项目负责人：张三"])
if LIBS:
    sys.path.insert(0, LIBS)
try:
    import fitz
    # 回归样本：申报者在第一页，负责人在第二页，且第一页超过 6000 字
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((30, 40), "项目申报书", fontname="china-s", fontsize=12)
    p1.insert_text((30, 70), "申报者：张三", fontname="china-s", fontsize=12)
    p1.insert_text((30, 100), ("项目研究内容说明。" * 900)[:7000],
                   fontname="china-s", fontsize=5)
    p2 = doc.new_page()
    p2.insert_text((30, 60), "负责人：张三", fontname="china-s", fontsize=12)
    doc.save(os.path.join(TMP, "管理学院", "【遮掩版】跨页申报书.pdf"))
    doc.close()
    HAS_PDF = True
except Exception:
    HAS_PDF = False

# 用一份把模型地址指向不可用端口的配置，保证按规则判断、结果可复现
RULES_LOCAL = os.path.join(TMP, "rules_smoke.json")
try:
    cfg = json.load(open(RULES, encoding="utf-8"))
    cfg.setdefault("llm", {})["ollama_url"] = "http://127.0.0.1:9"
    # 冒烟测试同时覆盖“按姓氏猜人名”这一辅助开关（默认关闭）
    cfg.setdefault("checks", {})["person_names"] = True
    cfg.setdefault("switches", {})["person.name_scan"] = True
    json.dump(cfg, open(RULES_LOCAL, "w", encoding="utf-8"), ensure_ascii=False)
except Exception:
    RULES_LOCAL = RULES

ENV = os.environ.copy()
ENV.update({
    "MASK_AUDIT_ROOT": TMP,
    "MASK_AUDIT_CONFIG": RULES_LOCAL,
    "MASK_AUDIT_LIBS": LIBS,
    "MASK_AUDIT_OUT": OUT,
    "MASK_AUDIT_CACHE": os.path.join(TMP, "cache"),
    "MASK_AUDIT_WORKERS": "2",
    "PYTHONUNBUFFERED": "1",
    "PYTHONIOENCODING": "utf-8",
})

checks = []
if not SCRIPTS:
    fail("找不到检查脚本目录（run_check.py）")
if not LIBS:
    fail("找不到依赖目录 pylibs（fitz）")

# 1. 主检查（并行）
p, sec = run("run_check.py", TMP, ENV)
if p.returncode != 0:
    fail("run_check.py 退出码 %s" % p.returncode, p.stdout + p.stderr)
detail_path = os.path.join(OUT, "明细.json")
if not os.path.exists(detail_path):
    fail("未生成 明细.json", p.stdout)
data = json.load(open(detail_path, encoding="utf-8"))
if len(data) < 2:
    fail("文件数不足：%d" % len(data), p.stdout)
cats = {h.get("cat") for r in data for h in r.get("hits", [])}
if "校名全称" not in cats:
    fail("未命中校名全称，命中类别：%s" % sorted(cats), p.stdout)
checks.append("主检查命中校名（%ss）" % sec)

# 回归：称谓本身不算违规，只标记真实姓名
rec_t = next((r for r in data if r["file"].endswith("老师测试.docx")), None)
if rec_t is None:
    fail("缺少 老师测试.docx 的结果", p.stdout)
terms = [h.get("term") for h in rec_t.get("hits", []) if h.get("cat") == "指导老师标识"]
if terms != ["张三"]:
    fail("指导老师判定异常：应为 ['张三']，实际 %s" % terms, p.stdout)
checks.append("指导老师只标记姓名（张三）")

# 回归：正文人名核查
rec_p = next((r for r in data if r["file"].endswith("人名核查.docx")), None)
if rec_p is None:
    fail("缺少 人名核查.docx 的结果", p.stdout)
pnames = {h.get("term") for h in rec_p.get("hits", []) if h.get("cat") == "疑似人名"}
if not {"孙七", "周八"}.issubset(pnames):
    fail("人名核查未识别出孙七、周八：%s" % sorted(pnames), p.stdout)
checks.append("人名核查识别出正文人名")

# 回归：项目内人名对照（姓名取自本项目申报书，再到该项目其它材料中查）
inner = {h.get("term") for h in rec_p.get("hits", []) if h.get("cat") == "项目内人名"}
teachers = {h.get("term") for h in rec_p.get("hits", []) if h.get("cat") == "指导老师姓名"}
if "王五" not in teachers:
    fail("指导老师姓名未从申报书对照出来：%s" % sorted(teachers), p.stdout)
rec_r = next((r for r in data if r["file"].endswith("调研报告.docx")), None)
inner_r = {h.get("term") for h in (rec_r or {}).get("hits", [])
           if h.get("cat") == "项目内人名"}
if "赵六" not in inner_r:
    fail("项目内人名未对照出赵六：%s" % sorted(inner_r or inner), p.stdout)
checks.append("项目内人名对照申报书姓名")

# 回归：团队表里多人，但申报者与项目负责人一致
rec_g = next((r for r in data if r["file"].endswith("团队申报书.docx")), None)
v_g = ((rec_g or {}).get("declaration") or {}).get("verdict")
if v_g != "通过":
    fail("团队申报书判定异常：%s" % v_g, p.stdout)
checks.append("团队多人时负责人比对为通过")

# 回归：申报者在第一页、负责人在第二页，应判定一致
if HAS_PDF:
    pdf = next((r for r in data if r["file"].endswith("跨页申报书.pdf")), None)
    verdict = ((pdf or {}).get("declaration") or {}).get("verdict")
    if verdict != "通过":
        fail("跨页申报书判定异常：%s" % verdict, p.stdout)
    checks.append("跨页负责人判定为通过")

# 2. 二次检查应命中缓存
p2, sec2 = run("run_check.py", TMP, ENV)
if p2.returncode != 0:
    fail("第二次 run_check.py 退出码 %s" % p2.returncode, p2.stdout + p2.stderr)
if "复用缓存" not in p2.stdout:
    fail("第二次检查未命中缓存", p2.stdout)
checks.append("二次检查复用缓存（%ss）" % sec2)

# 3. 复核脚本（无模型时走规则兜底）
p, sec = run("verify_college.py", TMP, ENV)
if p.returncode != 0:
    fail("verify_college.py 退出码 %s" % p.returncode, p.stdout + p.stderr)
if not os.path.exists(os.path.join(OUT, "明细_核验.json")):
    fail("未生成 明细_核验.json", p.stdout)
checks.append("复核脚本完成（%ss）" % sec)

# 4. 生成 Excel 并检查结论措辞
p, sec = run("generate_report_college.py", TMP, ENV)
if p.returncode != 0:
    fail("generate_report_college.py 退出码 %s" % p.returncode, p.stdout + p.stderr)
xlsx = [f for f in os.listdir(OUT) if f.endswith("结论.xlsx")] or \
       [f for f in os.listdir(OUT) if f.endswith(".xlsx")]
if not xlsx:
    fail("未生成 Excel 报告", p.stdout)
from openpyxl import load_workbook
wb = load_workbook(os.path.join(OUT, xlsx[0]))
ws = wb.active
header = [c.value for c in ws[1]]
if "结论" not in header:
    fail("Excel 缺少“结论”列：%s" % header)
if "序号" not in header:
    fail("Excel 缺少“序号”列：%s" % header)
col = header.index("结论") + 1
values = {ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)}
allowed = {"建议修改", "建议复核", "未见异常", "通过", "不通过", "待人工", "未检查"}
bad = {v for v in values if v and v not in allowed}
if bad:
    fail("Excel 结论出现旧措辞：%s" % bad)
checks.append("Excel 结论措辞正确（%s）" % "、".join(sorted(v for v in values if v)))

print("")
for c in checks:
    print("[PASS] " + c)
print("")
print("冒烟测试全部通过。临时目录：%s" % TMP)
if KEEP:
    print("已保留临时目录，便于排查。")
else:
    shutil.rmtree(TMP, ignore_errors=True)
