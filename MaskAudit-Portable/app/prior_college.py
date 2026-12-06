# -*- coding: utf-8 -*-
"""通用：OCR 上一轮“遮掩问题”记录（截图/文字），复核本次更正版是否仍有同样敏感词。
用法：python prior_college.py 管理学院
只输出统计。
"""
import os, re, sys, json, zipfile, io
APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("MASK_AUDIT_LIBS") or os.path.join(os.path.dirname(APP_DIR), "pylibs"))
import numpy as np
import fitz

COLLEGE = sys.argv[1] if len(sys.argv) > 1 else "管理学院"
ROOT = os.environ.get("MASK_AUDIT_ROOT", "")
CFG_PATH = os.environ.get("MASK_AUDIT_CONFIG") or os.path.join(APP_DIR, "rules.json")
CFG = json.load(open(CFG_PATH, encoding="utf-8"))
ROOT = ROOT or (CFG.get("paths") or {}).get("data_root") or ""
if not ROOT and not os.path.isdir(COLLEGE):
    raise SystemExit("未指定资料根目录：请设置 MASK_AUDIT_ROOT 或在 rules.json 的 paths.data_root 中填写。")
if os.path.isdir(COLLEGE):
    BASE = os.path.abspath(COLLEGE)
else:
    BASE = [os.path.join(ROOT, d) for d in os.listdir(ROOT) if COLLEGE in d and os.path.isdir(os.path.join(ROOT, d))][0]
OUT = os.environ.get("MASK_AUDIT_OUT") or os.path.join(BASE, "_遮眼检查报告")
os.makedirs(OUT, exist_ok=True)

def open_pdf(path):
    try:
        return fitz.open(path), None
    except Exception:
        import hashlib, shutil
        tmpdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp_pdf")
        os.makedirs(tmpdir, exist_ok=True)
        tmp = os.path.join(tmpdir, hashlib.md5(path.encode("utf-8")).hexdigest() + ".pdf")
        src = path
        if len(path) > 240 and not path.startswith("\\\\?\\"):
            src = "\\\\?\\" + os.path.abspath(path)
        shutil.copy2(src, tmp)
        return fitz.open(tmp), tmp
TERMS = []
for t in CFG["school_full"]: TERMS.append(("校名全称", t))
for t in CFG["school_former"]: TERMS.append(("学校前名", t))
for t in CFG["school_abbr"]: TERMS.append(("校名简称", t))
for t in CFG.get("college_terms", []): TERMS.append(("学院名称", t))
for t in CFG.get("extra_terms", []): TERMS.append(("自定义敏感词", t))
DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
LABEL_RE = re.compile(r"(指导老师|指导教师|指导教授|导师|带队老师|带队教师)[:：\s]*([\u4e00-\u9fa5·]{2,6})")
TITLE_RE = re.compile(r"(教授|副教授|讲师|助教|研究员|高级实验师|院长|系主任|辅导员|班主任)")

def docx_text(path):
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return ""
    texts = []
    for n in z.namelist():
        if re.match(r"word/(document|header\d*|footer\d*|comments)\.xml$", n):
            xml = z.read(n).decode("utf-8", "ignore")
            texts.extend(re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, re.S))
    return "\n".join(texts)

def ocr_media(path):
    from PIL import Image
    from rapidocr_onnxruntime import RapidOCR
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return ""
    ocr = RapidOCR()
    out = []
    for n in z.namelist():
        if not (n.startswith("word/media/") and n.lower().endswith((".png", ".jpg", ".jpeg"))):
            continue
        try:
            img = Image.open(io.BytesIO(z.read(n))).convert("RGB")
        except Exception:
            continue
        if min(img.size) < 80:
            continue
        res, _ = ocr(np.array(img))
        if res:
            out.extend(r[1] for r in res)
    return "\n".join(out)

def masked_pdfs():
    res = []
    for dp, dn, fn in os.walk(BASE):
        segs = dp.split(os.sep)
        if any("_遮眼检查报告" in s for s in segs): continue
        if any("无遮掩" in s or "未遮掩" in s for s in segs): continue
        if not any("遮掩版" in s for s in segs): continue
        for f in fn:
            if f.lower().endswith(".pdf") and "申报书" not in f and "项目全称" not in f:
                res.append(os.path.join(dp, f))
    return sorted(set(res))

def main():
    docs = [f for f in os.listdir(BASE) if f.lower().endswith((".docx", ".doc")) and "遮掩问题" in f]
    pdfs = masked_pdfs()
    print("上一轮记录", len(docs), "| 待查遮掩PDF", len(pdfs))
    report = []
    for pf in docs:
        p = os.path.join(BASE, pf)
        text = docx_text(p) + "\n" + ocr_media(p)
        terms = set()
        for cat, t in TERMS:
            if t in text: terms.add((cat, t))
        for m in DOI_RE.finditer(text): terms.add(("DOI", m.group(0)))
        for m in LABEL_RE.finditer(text):
            if m.group(2): terms.add(("指导老师", m.group(2)))
        for m in TITLE_RE.finditer(text): terms.add(("职称", m.group(0)))
        still = []
        for path in pdfs:
            try:
                doc, tmp = open_pdf(path)
            except Exception:
                continue
            pages = [(i + 1, doc[i].get_text("text") or "") for i in range(len(doc))]
            doc.close()
            if tmp:
                try: os.remove(tmp)
                except Exception: pass
            for cat, t in terms:
                hits = [pg for pg, txt in pages if t in txt]
                if hits:
                    still.append({"file": os.path.relpath(path, BASE), "cat": cat,
                                  "pages": hits[:20], "count": len(hits)})
        report.append({"prior": pf, "terms": len(terms), "pdfs": len(pdfs), "still": still})
        print(f"{pf} | OCR词 {len(terms)} | 仍存在项 {len(still)}")
    json.dump(report, open(os.path.join(OUT, "上一轮OCR复核.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("输出：", os.path.join(OUT, "上一轮OCR复核.json"))

if __name__ == "__main__":
    main()
