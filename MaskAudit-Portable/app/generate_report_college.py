# -*- coding: utf-8 -*-
"""生成某学院的遮掩检查结论 Excel。用法：python generate_report_college.py 管理学院"""
import os, sys, json, re, time
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill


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
if not ROOT:
    try:
        with open(os.path.join(APP_DIR, "rules.json"), encoding="utf-8") as f:
            ROOT = (json.load(f).get("paths") or {}).get("data_root") or ""
    except Exception:
        ROOT = ""
if not ROOT and not os.path.isdir(lp(COLLEGE)):
    raise SystemExit("未指定资料根目录：请设置 MASK_AUDIT_ROOT 或在 rules.json 的 paths.data_root 中填写。")
if os.path.isdir(lp(COLLEGE)):
    BASE = os.path.abspath(COLLEGE)
    NAME = os.path.basename(BASE.rstrip("\\/")) or "检查"
else:
    BASE = [os.path.join(ROOT, d) for d in os.listdir(lp(ROOT))
            if COLLEGE in d and os.path.isdir(lp(os.path.join(ROOT, d)))][0]
    NAME = COLLEGE
NAME = re.sub(r'[\\/:*?"<>|]', "_", NAME)[:40] or "检查"
OUT = os.environ.get("MASK_AUDIT_OUT") or os.path.join(BASE, "_遮眼检查报告")


detail = os.path.join(OUT, "明细_核验.json")
if not os.path.exists(lp(detail)):
    detail = os.path.join(OUT, "明细.json")
data = json.load(open(lp(detail), encoding="utf-8"))
prior_path = os.path.join(OUT, "上一轮OCR复核.json")
prior = json.load(open(lp(prior_path), encoding="utf-8")) if os.path.exists(lp(prior_path)) else []

rows = []
for idx, r in enumerate(data, 1):
    name = os.path.basename(r["file"])
    proj = r["project"]
    scope = r.get("scope", "")
    if r.get("error"):
        rows.append({"序号": idx, "项目": proj, "文件": name, "类型": r["kind"], "遮掩版本": scope,
                     "页数": r.get("pages", 0), "校名": 0, "学院": 0, "DOI": 0,
                     "指导老师": 0, "职称": 0, "疑似人脸": 0, "人名": 0, "元数据": 0,
                     "AI判定": 0, "OCR识别": 0, "页码": "",
                     "结论": "未检查", "说明": r["error"]})
        continue
    if r["kind"] == "申报书":
        d = r.get("declaration")
        decl = d or {}
        if not d:
            verdict = "未检查"
            detail = "未执行申报书表头检查（可在规则页开启）"
        else:
            verdict = decl.get("verdict", "待人工")
            detail = (decl.get("detail") or r.get("note", "")
                      or ("表头未能可靠识别，建议人工核对" if verdict == "待人工" else ""))
            if decl.get("by") == "llm" and "本地模型" not in detail:
                detail = "本地模型判定：" + detail
        ai_decl = 1 if decl.get("by") == "llm" else 0
        rows.append({"序号": idx, "项目": proj, "文件": name, "类型": "申报书", "遮掩版本": scope,
                     "页数": r["pages"],
                     "校名": 0, "学院": 0, "DOI": 0, "指导老师": 0, "职称": 0, "疑似人脸": 0,
                     "人名": 0,
                     "元数据": sum(1 for h in r.get("hits", []) if h.get("cat") == "文档元数据"),
                     "AI判定": ai_decl,
                     "OCR识别": sum(1 for h in r.get("hits", []) if h.get("by") == "ocr"),
                     "页码": "", "结论": verdict, "说明": detail})
        continue
    c = defaultdict(int); pages = defaultdict(set)
    for h in r["hits"]:
        cat = h["cat"]
        if cat in ("校名全称", "学校前名/简称", "校名简称"):
            c["校名"] += 1; pages["校名"].add(h["page"])
        elif cat == "二级学院名称":
            c["学院"] += 1; pages["学院"].add(h["page"])
        elif cat == "DOI":
            c["DOI"] += 1; pages["DOI"].add(h["page"])
        elif cat == "指导老师标识" and h.get("verified_expose"):
            c["指导老师"] += 1; pages["指导老师"].add(h["page"])
        elif cat == "职称（待复核）" and h.get("verified_expose"):
            c["职称"] += 1; pages["职称"].add(h["page"])
        elif cat == "教师名单命中":
            c["指导老师"] += 1; pages["指导老师"].add(h["page"])
        elif cat == "疑似未模糊人脸":
            c["人脸"] += 1; pages["人脸"].add(h["page"])
        elif cat in ("项目内人名", "指导老师姓名", "疑似人名"):
            c["人名"] += 1
        elif cat == "文档元数据":
            c["元数据"] += 1
        if h.get("by") == "llm":
            c["AI判定"] += 1
        elif h.get("by") == "ocr":
            c["OCR识别"] += 1
    high = c["校名"] + c["DOI"] + c["指导老师"]
    mid = c["学院"] + c["职称"]
    hit_levels = {h.get("level") for h in r["hits"]
                  if h.get("level") in ("高", "中")
                  and (h.get("cat") not in ("指导老师标识", "职称（待复核）")
                       or h.get("verified_expose"))}
    if hit_levels:
        verdict = "建议修改" if "高" in hit_levels else ("建议复核" if "中" in hit_levels else "未见异常")
    else:
        verdict = "建议修改" if high else ("建议复核" if (mid or c["人脸"] or c["元数据"]) else "未见异常")
    pg = "；".join(f"{k}第{sorted(v)}页" for k, v in sorted(pages.items()))
    rows.append({"序号": idx, "项目": proj, "文件": name, "类型": r["kind"], "遮掩版本": scope, "页数": r["pages"],
                 "校名": c["校名"], "学院": c["学院"], "DOI": c["DOI"],
                 "指导老师": c["指导老师"], "职称": c["职称"], "疑似人脸": len(pages["人脸"]),
                 "人名": c["人名"], "元数据": c["元数据"],
                 "AI判定": c["AI判定"], "OCR识别": c["OCR识别"], "页码": pg,
                 "结论": verdict, "说明": r.get("note", "")})

wb = Workbook(); ws = wb.active; ws.title = "文件明细"
headers = ["序号", "项目", "文件", "类型", "遮掩版本", "页数", "校名", "学院", "DOI", "指导老师", "职称", "疑似人脸", "人名", "元数据", "AI判定", "OCR识别", "页码", "结论", "说明"]
ws.append(headers)
for cell in ws[1]:
    cell.font = Font(bold=True); cell.fill = PatternFill("solid", fgColor="DDEBF7")
for row in rows:
    ws.append([row[h] for h in headers])
for i, w in enumerate([6, 24, 52, 10, 12, 8, 8, 8, 8, 10, 8, 10, 8, 8, 8, 9, 40, 8, 30], 1):
    ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
ws.freeze_panes = "A2"

ws2 = wb.create_sheet("汇总")
stat = defaultdict(lambda: defaultdict(int))
for r in rows:
    s = stat[r["项目"]]
    for k in ("校名", "学院", "DOI", "指导老师", "职称", "疑似人脸", "人名", "元数据", "AI判定", "OCR识别"):
        s[k] += r[k]
    s["files"] += 1
    if r["类型"] == "申报书":
        s["decl_" + r["结论"]] += 1
ws2.append(["项目", "文件数", "校名", "学院", "DOI", "指导老师", "职称", "疑似人脸", "人名", "元数据", "AI判定", "OCR识别", "申报书结论"])
for cell in ws2[1]:
    cell.font = Font(bold=True)
for p, s in stat.items():
    decl = [f"{k}{s['decl_' + k]}" for k in ("通过", "不通过", "待人工") if s.get("decl_" + k)]
    ws2.append([p, s["files"], s["校名"], s["学院"], s["DOI"], s["指导老师"], s["职称"], s["疑似人脸"], s["人名"], s["元数据"], s["AI判定"], s["OCR识别"], "/".join(decl)])
for i, w in enumerate([28, 8, 8, 8, 8, 10, 8, 10, 8, 8, 9, 9, 14], 1):
    ws2.column_dimensions[ws2.cell(row=1, column=i).column_letter].width = w

ws3 = wb.create_sheet("上一轮复核")
ws3.append(["上一轮记录", "待查PDF", "仍存在问题项"])
for x in prior:
    ws3.append([x.get("prior", ""), x.get("pdfs", 0), len(x.get("still", []))])
for i, w in enumerate([34, 12, 16], 1):
    ws3.column_dimensions[ws3.cell(row=1, column=i).column_letter].width = w

def safe_save(wb, path):
    """目标文件被占用时另存为新文件，避免报告生成失败。"""
    try:
        wb.save(lp(path))
        return path
    except PermissionError:
        stem, ext = os.path.splitext(path)
        alt = f"{stem}_{time.strftime('%H%M%S')}{ext}"
        wb.save(lp(alt))
        print(f"提示：{os.path.basename(path)} 正被占用，已另存为 {os.path.basename(alt)}")
        return alt


xlsx = os.path.join(OUT, f"{NAME}_遮掩检查结论.xlsx")
xlsx = safe_save(wb, xlsx)
tot = defaultdict(int)
for r in rows:
    for k in ("校名", "学院", "DOI", "指导老师", "职称", "疑似人脸"):
        tot[k] += r[k]
print("文件", len(rows), "|", dict(tot))
print("结论:", {k: sum(1 for r in rows if r["结论"] == k) for k in ("建议修改", "建议复核", "未见异常", "通过", "不通过", "待人工")})
print("输出:", xlsx)
