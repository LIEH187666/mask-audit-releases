# -*- coding: utf-8 -*-
"""全本地遮掩检查：解剖 PDF 文本层 / 元数据 / 图片人脸，输出本地报告。
不联网；控制台只打印统计，不打印原文。
"""
import os, re, json, sys, time, html, hashlib, subprocess
from collections import defaultdict
import zipfile

import fitz  # PyMuPDF
APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("MASK_AUDIT_LIBS") or os.path.join(os.path.dirname(APP_DIR), "pylibs"))  # OpenCV 4.x
import cv2
import numpy as np

ROOT = os.environ.get("MASK_AUDIT_ROOT", "")
COLLEGE = sys.argv[1] if len(sys.argv) > 1 else "外国语学院"
CFG_PATH = os.environ.get("MASK_AUDIT_CONFIG") or os.path.join(APP_DIR, "rules.json")

with open(CFG_PATH, encoding="utf-8") as f:
    CFG = json.load(f)
ROOT = ROOT or (CFG.get("paths") or {}).get("data_root") or ""

# 风险等级默认值；规则包可按类别覆盖
DEFAULT_LEVELS = {
    "校名全称": "高", "学校前名/简称": "高", "校名简称": "高", "校训": "中",
    "二级学院名称": "中", "指导老师标识": "高", "教师名单命中": "高",
    "职称（待复核）": "中", "DOI": "高", "邮箱": "中",
    "疑似未模糊人脸": "中", "文档元数据": "中", "自定义敏感词": "中",
}
LEVELS = dict(DEFAULT_LEVELS)
LEVELS.update({str(k): str(v) for k, v in (CFG.get("levels") or {}).items()})

CUSTOM_PATTERNS = []
for c in CFG.get("custom_regex") or []:
    try:
        CUSTOM_PATTERNS.append((str(c.get("名称") or "自定义规则"), re.compile(str(c.get("表达式", "")))))
    except re.error:
        print("提示：自定义正则无效，已跳过：", c.get("名称"))

def lp(path):
    """Windows 长路径兼容：路径过长时加 \\\\?\\ 前缀。"""
    if os.name != "nt":
        return path
    try:
        p = os.path.abspath(path)
    except Exception:
        return path
    if p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\" + p if len(p) >= 245 else p


def find_base():
    if os.path.isdir(lp(COLLEGE)):
        return os.path.abspath(COLLEGE)
    try:
        for d in os.listdir(lp(ROOT)):
            if COLLEGE in d and os.path.isdir(lp(os.path.join(ROOT, d))):
                return os.path.join(ROOT, d)
    except Exception:
        pass
    raise SystemExit(f"未找到 {COLLEGE} 目录")


def short_base(base):
    """资料目录过深时，在 Temp 下建一个短路径目录联接，避免 260 字符限制。"""
    base = os.path.abspath(base)
    if os.name != "nt" or len(base) < 240:
        return base
    tmp = os.environ.get("TEMP") or os.path.expanduser("~")
    link = os.path.join(tmp, "MaskAudit_base_" + hashlib.md5(base.encode("utf-8")).hexdigest()[:10])
    if not os.path.isdir(lp(link)):
        try:
            subprocess.run(["cmd", "/c", "mklink", "/J", link, base],
                           capture_output=True, timeout=20)
        except Exception:
            pass
    return link if os.path.isdir(lp(link)) else base


if not ROOT and not os.path.isdir(COLLEGE):
    raise SystemExit("未指定资料根目录：请设置 MASK_AUDIT_ROOT 或在 rules.json 的 paths.data_root 中填写。")
BASE = short_base(find_base())
def lp_force(path):
    """强制加长路径前缀，用于遍历（即使根目录本身很短）。"""
    if os.name != "nt":
        return path
    p = os.path.abspath(path)
    return p if p.startswith("\\\\?\\") else "\\\\?\\" + p


# Windows 下始终用长路径前缀遍历，避免子目录超过 260 字符时 os.walk 静默漏文件
WALK_ROOT = lp_force(BASE)
OUT = os.environ.get("MASK_AUDIT_OUT") or os.path.join(BASE, "_遮眼检查报告")

SCRIPT_VERSION = "P3-2026-11-21"


def say_long_path():
    if os.name == "nt" and len(BASE) >= 200:
        print("提示：资料路径较长，已启用长路径兼容；若仍有文件失败，"
              "建议把资料文件夹移到较短的路径（如较短的本地目录）后重试。")

say_long_path()
os.makedirs(lp(OUT), exist_ok=True)

ROSTER = set()
rp = os.path.join(os.path.dirname(CFG_PATH), CFG.get("teacher_roster_file", "teachers.txt"))
if os.path.exists(rp):
    for line in open(rp, encoding="utf-8", errors="ignore"):
        name = line.strip()
        if name and not name.startswith("#"):
            ROSTER.add(name)

STUDENT_NAMES = set(str(x).strip() for x in (CFG.get("student_names") or []) if str(x).strip())

SW = CFG.get("switches") or {}


def sw(key, default="违规"):
    """三态开关：违规 / 提示 / 忽略。提示级命中不计入高、中风险。"""
    v = SW.get(key, default)
    if isinstance(v, bool):
        return "违规" if v else "忽略"
    s = str(v)
    return s if s in ("违规", "提示", "忽略") else default


def sw_on(key, default=True):
    v = SW.get(key, default)
    if isinstance(v, bool):
        return v
    s = str(v)
    if s in ("开", "是", "true", "True"):
        return True
    if s in ("关", "否", "false", "False"):
        return False
    return default


def sw_level(key, normal="高"):
    s = sw(key)
    return "低" if s == "提示" else normal


# ---------- 检查结果缓存：同一文件 + 同一规则，第二次直接复用 ----------
CACHE_DIR = os.environ.get("MASK_AUDIT_CACHE") or \
    os.path.join(os.path.dirname(os.path.abspath(CFG_PATH)), "cache")
CACHE_ON = os.environ.get("MASK_AUDIT_NO_CACHE", "") not in ("1", "true", "True")
_CFG_HASH = hashlib.md5(
    (json.dumps(CFG, sort_keys=True, ensure_ascii=False) + SCRIPT_VERSION).encode("utf-8")
).hexdigest()[:10]


def cache_key(path, salt=""):
    """文件内容 MD5 + 规则指纹（+ 项目人名指纹），任何一项变化都会重新检查。"""
    h = hashlib.md5()
    with open(lp(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return f"{h.hexdigest()}_{_CFG_HASH}" + (f"_{salt}" if salt else "")


def cache_get(key):
    if not CACHE_ON or not key:
        return None
    try:
        with open(lp(os.path.join(CACHE_DIR, key + ".json")), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def cache_put(key, rec):
    if not CACHE_ON or not key:
        return
    try:
        os.makedirs(lp(CACHE_DIR), exist_ok=True)
        p = os.path.join(CACHE_DIR, key + ".json")
        tmp = p + ".tmp"
        with open(lp(tmp), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(lp(tmp), lp(p))
    except Exception:
        pass


def cache_prune(limit=800):
    """缓存只保留最近使用的若干条，避免长期占用磁盘。"""
    if not CACHE_ON:
        return
    try:
        items = [(os.path.getmtime(os.path.join(CACHE_DIR, n)), os.path.join(CACHE_DIR, n))
                 for n in os.listdir(CACHE_DIR) if n.endswith(".json")]
        if len(items) <= limit:
            return
        items.sort()
        for _, p in items[:len(items) - limit]:
            try:
                os.remove(p)
            except Exception:
                pass
    except Exception:
        pass


TERMS = []
def add_terms(cat, values, key, level):
    if sw(key) == "忽略":
        return
    lv = "低" if sw(key) == "提示" else level
    for t in values:
        if str(t).strip():
            TERMS.append((cat, str(t).strip(), lv))

add_terms("校名全称", CFG["school_full"], "school.full", "高")
add_terms("学校前名/简称", CFG["school_former"], "school.former", "高")
add_terms("校名简称", CFG["school_abbr"], "school.abbr", "高")
add_terms("校训", CFG.get("school_motto", []), "school.motto", "中")
add_terms("二级学院名称", CFG.get("college_terms", []), "college.terms", "中")
add_terms("自定义敏感词", CFG.get("extra_terms", []), "school.blacklist", "中")
add_terms("学院简称", CFG.get("college_abbr", []), "college.abbr", "中")
add_terms("学生姓名", CFG.get("student_names", []), "student.name", "中")
add_terms("学院名称", CFG.get("college_extra", []), "college.full", "中")

EN_NAMES = CFG.get("school_en") if sw("school.en_name") != "忽略" else []
EN_LEVEL = "低" if sw("school.en_name") == "提示" else "中"
STUDENT_PHONE = sw("student.phone") != "忽略"
STUDENT_SID = sw("student.sid") != "忽略"
STUDENT_EMAIL = sw("student.email") != "忽略"
TEACHER_POST = sw("teacher.post") != "忽略"

TITLE_RE = re.compile(r"(教授|副教授|讲师|助教|研究员|高级实验师|实验师)")
POST_RE = re.compile(r"(院长|副院长|系主任|教研室主任|辅导员|班主任|党委书记|副书记)")
LABEL_RE = re.compile(r"(指导老师|指导教师|指导教授|导师|带队老师|带队教师|项目顾问|推荐专家)")
# 这些不是人名：称谓后跟这些词时不能判为“暴露了老师姓名”
NAME_STOP = {"已遮挡", "已遮掩", "已匿名", "匿名", "签字", "签名", "姓名", "职称",
             "职务", "信息", "评语", "一栏", "栏", "待定", "暂无", "无", "略",
             "老师", "教师", "教授", "副教授", "讲师", "助教", "同志", "等人",
             "团队", "成员", "名单", "本人", "指导"}


NAME_TAIL_BAD = "负是 的在有和与及等了不很会将把被由对从向为说做用"


def label_person(tail):
    """只把紧跟在“指导老师/导师”等称谓后的真实姓名视为命中。

    “指导老师”四个字本身是正常表述，不算违规；括号里的“已匿名/签名”等说明也不算。
    """
    t = (tail or "").lstrip(" \t\r\n\u3000")
    t = re.sub(r"^[:：、,，]\s*", "", t)
    # 中文姓名一般 2–3 字；保留“阿依古丽·买买提”这类带间隔号的姓名
    m = re.match(r"([\u4e00-\u9fa5]{2,3}(?:·[\u4e00-\u9fa5]{2,6})?)", t)
    if not m:
        return None
    name = m.group(1)
    while len(name) > 2 and name[-1] in NAME_TAIL_BAD:
        name = name[:-1]
    if name in NAME_STOP or any(w in name for w in ("遮挡", "遮掩", "匿名", "签字", "签名", "姓名")):
        return None
    rest = t[len(name):len(name) + 2]
    if rest and not re.match(r"[\s:：、,，。;；)\]】/（(等]", rest) \
            and not re.match(r"(教授|副教授|讲师|助教|老师|教师|同志|等人|同学|负责|指导|组织|带领|参与|协助|完成|进行|开展|担任|审核|提供|设计)", rest):
        return None
    return name


# ---------- 人名核查：不依赖“指导老师”标签，尽量把正文中的人名找出来 ----------
PERSON_SURNAMES = set(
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
                     "澹台", "公孙", "慕容", "长孙", "宇文", "司徒", "司空", "令狐", "轩辕",
                     "独孤", "南宫", "西门", "夏侯", "万俟", "闻人", "宗政", "濮阳", "公冶",
                     "太叔", "申屠", "仲孙", "钟离", "鲜于", "闾丘", "巫马", "公西", "颛孙",
                     "壤驷", "公良", "漆雕", "乐正", "宰父", "谷梁", "拓跋", "夹谷", "百里",
                     "东郭", "南门", "羊舌", "微生", "梁丘", "左丘", "即墨", "达奚")
PERSON_STOP = ("学院", "大学", "学校", "专业", "班级", "年级", "团队", "项目", "名称", "管理",
               "研究", "技术", "工程", "中心", "委员", "办公", "部门", "公司", "企业", "集团",
               "基金", "专利", "论文", "报告", "作品", "大赛", "竞赛", "计划", "方案", "系统",
               "平台", "数据", "分析", "创新", "创业", "实践", "调查", "问卷", "案例", "设计",
               "成果", "总结", "简介", "电话", "手机", "邮箱", "地址", "日期", "时间", "城市",
               "省份", "国家", "政府", "团委", "学生", "社团", "协会", "书记", "院长", "主任",
               "老师", "教师", "教授", "讲师", "助教", "同学", "先生", "女士", "同志", "小组",
               "队员", "成员", "队长", "组长", "负责", "申报", "姓名", "性别", "学号", "课程", "教材",
               "实验", "设备", "材料", "产品", "市场", "经济", "社会", "文化", "教育", "科技",
               "信息", "网络", "智能", "数字", "乡村", "振兴", "挑战", "第一", "第二", "第三",
               "第四", "第五")
PERSON_CUES = ("指导老师", "指导教师", "导师", "教师", "教授", "副教授", "讲师",
               "负责人", "成员", "队员", "申报者", "申报人", "队长", "组长", "主任",
               "院长", "书记", "姓名", "签字", "联系人", "作者", "同学", "电话", "邮箱")


def find_person_names(text, roster=None, extra=None, limit=40):
    """按“常见姓氏 + 上下文线索 / 名单列举 / 已知名单”找疑似人名。

    结果仅作辅助发现，默认按“提示”级展示，不计入高、中风险。
    """
    text = text or ""
    roster = roster or set()
    extra = extra or set()
    found = {}
    # 称谓内部的字不能作为姓名起点（避免从“指导老师”里切出“师张”之类）
    blocked = bytearray(len(text))
    for w in ("指导老师", "指导教师", "指导教授", "导师", "教师", "教授", "副教授",
              "讲师", "助教", "老师", "带队老师", "带队教师", "项目顾问", "推荐专家"):
        for m in re.finditer(w, text):
            for k in range(m.start(), m.end()):
                blocked[k] = 1

    def consider(name, pos, cue):
        if len(name) < 2 or len(found) >= limit:
            return
        if not all("\u4e00" <= ch <= "\u9fa5" or ch == "·" for ch in name):
            return
        if any(w in name for w in PERSON_STOP):
            return
        info = found.setdefault(name, {"count": 0, "ctx": "", "cue": False})
        info["count"] += 1
        info["cue"] = info["cue"] or cue
        if not info["ctx"]:
            a, b = max(0, pos - 30), min(len(text), pos + len(name) + 30)
            info["ctx"] = re.sub(r"\s+", " ", text[a:b]).strip()

    for i, ch in enumerate(text):
        cands = []
        if ch in PERSON_SURNAMES:
            cands = [text[i:i + 2], text[i:i + 3]]
        for c in COMPOUND_SURNAMES:
            if text.startswith(c, i):
                cands = [text[i:i + len(c) + 1], text[i:i + len(c) + 2]]
                break
        for name in cands:
            if len(name) < 2 or len(name) > 5:
                continue
            name = name.strip()
            if not name:
                continue
            # 称谓内部的字不作为姓名起点
            if blocked[i]:
                continue
            # 姓名末尾一般不会是人名后常见的动词/助词
            while len(name) > 2 and name[-1] in NAME_TAIL_BAD:
                name = name[:-1]
            if name[-1] in NAME_TAIL_BAD:
                continue
            ctx = text[max(0, i - 18): i + len(name) + 18]
            cue = any(c in ctx for c in PERSON_CUES)
            known = name in roster or name in extra
            # 名单列举：张三、李四、王五
            listed = bool(re.match(r"^[、,，/]", text[i + len(name): i + len(name) + 1] or "")) or \
                     bool(re.search(r"[、,，/]$", text[max(0, i - 1):i] or ""))
            if cue or known or listed:
                consider(name, i, cue or known)

    return found
NAME_RE = re.compile(r"[\u4e00-\u9fa5·]{2,6}")
DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(r"https?://[^\s)）】]+")
FUND_RE = re.compile(r"(?:基金|项目)[^\n]{0,12}?(?:编号|No\.?)\s*[:：]?\s*([A-Za-z0-9\-]{6,})")
PATENT_RE = re.compile(r"(?:专利号|申请号|登记号|软著)[^\n]{0,6}?[:：]?\s*([A-Za-z0-9.\-]{6,})")
RESIDUE_RE = re.compile(r"(?:\*{2,}|X{2,}|x{2,}|Ｘ{2,}|×{2,}|＊{2,})\s*学院")
PHONE_RE = re.compile(r"1[3-9]\d{9}")
SID_RE = re.compile(r"\b\d{12}\b")

def snip(text, start, end, width=40):
    a = max(0, start - width); b = min(len(text), end + width)
    return re.sub(r"\s+", " ", text[a:b]).strip()

SUPPORTED = {".pdf", ".docx", ".pptx", ".xlsx"}
LEGACY = {".doc": "Word 97-2003", ".ppt": "PowerPoint 97-2003", ".xls": "Excel 97-2003",
          ".wps": "WPS 文字", ".et": "WPS 表格", ".dps": "WPS 演示"}

def scope_of(rel):
    """判断文件的遮掩版本状态。未标注的文件同样纳入检查，避免漏检。"""
    parts = re.split(r"[\\/]", rel)
    # 单文件检查会复制成“【遮掩版】原名”；显式前缀优先，避免原名里的
    # “无遮掩版/未遮掩”把这次明确指定的检查对象排除掉
    for seg in parts:
        if seg.startswith("【遮掩版】"):
            return "遮掩版"
    for seg in parts:
        if any(k in seg for k in ("无遮掩", "未遮掩", "未脱敏", "无脱敏")):
            return "非遮掩版"
    for seg in parts:
        if "遮掩版" in seg or "脱敏版" in seg:
            return "遮掩版"
    return "未标注"

def classify(name):
    if "申报书" in name:
        return "申报书"
    if re.search(r"调研报告|作品文本|报告", name):
        return "调研报告"
    if re.search(r"ppt|PPT|路演|演示", name):
        return "PPT"
    if "附加材料" in name or "佐证" in name:
        return "佐证材料"
    return "其他"


def error_of(e):
    """把单个文件的异常归类为使用者能理解的原因。"""
    s = f"{type(e).__name__}: {e}"
    low = s.lower()
    if "password" in low or "encrypted" in low or "needpass" in low or "加密" in s:
        return "文档已加密，需要密码才能读取。请用 WPS/PDF 工具去掉密码或导出未加密版本后重试"
    if "badzip" in low or "not a zip" in low or "eof" in low:
        return "文件损坏或不是有效的 Office 文档"
    if "filenotfound" in low or "no such file" in low:
        return "文件不存在或路径过长"
    if "permission" in low:
        return "文件被占用或没有读取权限"
    if "unsupported" in low or "format" in low:
        return "文件格式异常或版本不受支持"
    if "memoryerror" in low or "内存不足" in s:
        return "内存不足，建议关闭其他程序后重试，或把资料分成小批检查"
    return re.sub(r"\s+", " ", s)[:120]

def scan_text_units(units, decl_names=None):
    """units: [(页码或切片序号, 文本)]，PDF 按页，Office 按页/幻灯片/工作表。

    decl_names: 本项目申报书中提取的姓名 {"学生": [...], "老师": [...]}，
    只在该项目的其它材料里对照查找，不再靠姓氏猜名字。
    """
    hits = []

    def add(pno, cat, term, text, start, end, level):
        hits.append({"page": pno, "cat": cat, "term": term,
                     "snip": snip(text, start, end), "level": level})

    name_level = sw_level("person.project", "中") if decl_names else ""
    for pno, text in units:
        for cat, term, level in TERMS:
            for m in re.finditer(re.escape(term), text):
                add(pno, cat, term, text, m.start(), m.end(), level)
        for en in EN_NAMES:
            for m in re.finditer(re.escape(en), text, re.I):
                add(pno, "英文校名", en, text, m.start(), m.end(), EN_LEVEL)
        if sw("teacher.infer_from_label") != "忽略":
            for m in LABEL_RE.finditer(text):
                tail = text[m.end():m.end() + 30]
                name = label_person(tail)
                if name:
                    # 记录姓名而不是“指导老师”称谓本身
                    hits.append({"page": pno, "cat": "指导老师标识", "term": name,
                                 "name": name, "label": m.group(0),
                                 "snip": snip(text, m.start(), m.end() + len(name) + 6),
                                 "level": sw_level("teacher.name", "高")})
        if CFG.get("checks", {}).get("titles", True) and sw("teacher.title") != "忽略":
            for m in TITLE_RE.finditer(text):
                add(pno, "职称（待复核）", m.group(0), text, m.start(), m.end(),
                    sw_level("teacher.title", "中"))
        if TEACHER_POST:
            for m in POST_RE.finditer(text):
                add(pno, "教师职务", m.group(0), text, m.start(), m.end(),
                    sw_level("teacher.post", "中"))
        if CFG.get("checks", {}).get("doi", True) and sw("text.doi") != "忽略":
            for m in DOI_RE.finditer(text):
                add(pno, "DOI", m.group(0), text, m.start(), m.end(), sw_level("text.doi", "高"))
        if sw("teacher.contact") != "忽略" or STUDENT_EMAIL:
            for m in EMAIL_RE.finditer(text):
                key = "student.email" if STUDENT_EMAIL else "teacher.contact"
                add(pno, "邮箱", m.group(0), text, m.start(), m.end(), sw_level(key, "中"))
        if STUDENT_PHONE:
            for m in PHONE_RE.finditer(text):
                add(pno, "手机号", m.group(0), text, m.start(), m.end(),
                    sw_level("student.phone", "高"))
        if STUDENT_SID:
            for m in SID_RE.finditer(text):
                add(pno, "学号", m.group(0), text, m.start(), m.end(),
                    sw_level("student.sid", "中"))
        if sw_on("doc.hyperlinks", False):
            for m in URL_RE.finditer(text):
                add(pno, "超链接", m.group(0), text, m.start(), m.end(), "中")
        if sw("text.fund") != "忽略":
            for m in FUND_RE.finditer(text):
                add(pno, "基金项目", m.group(1), text, m.start(), m.end(),
                    sw_level("text.fund", "中"))
        if sw("text.patent_no") != "忽略":
            for m in PATENT_RE.finditer(text):
                add(pno, "专利/登记号", m.group(1), text, m.start(), m.end(),
                    sw_level("text.patent_no", "中"))
        if sw("college.replaced_residue") != "忽略":
            for m in RESIDUE_RE.finditer(text):
                add(pno, "替换残留", m.group(0), text, m.start(), m.end(),
                    sw_level("college.replaced_residue", "高"))
        for name, rx in CUSTOM_PATTERNS:
            for m in rx.finditer(text):
                hits.append({"page": pno, "cat": name, "term": m.group(0),
                             "snip": snip(text, m.start(), m.end())})
        if ROSTER and sw("teacher.name") != "忽略":
            for name in ROSTER:
                if name and name in text:
                    hits.append({"page": pno, "cat": "教师名单命中", "term": name,
                                 "snip": snip(text, text.index(name), text.index(name) + len(name)),
                                 "level": sw_level("teacher.name", "高")})
        if decl_names:
            # 只对照本项目申报书里的姓名，同一页同一姓名只记一次
            seen = {h.get("term") for h in hits if h.get("page") == pno}
            for group, cat in (("学生", "项目内人名"), ("老师", "指导老师姓名")):
                for name in decl_names.get(group) or []:
                    if not name or name in seen:
                        continue
                    m = re.search(re.escape(name), text)
                    if not m:
                        continue
                    hits.append({"page": pno, "cat": cat, "term": name,
                                 "snip": snip(text, m.start(), m.end()),
                                 "level": name_level})
                    seen.add(name)
        if CFG.get("checks", {}).get("person_names", True) and sw_on("person.name_scan", True):
            # 已由申报书人名对照命中的，不再重复记“疑似人名”
            known_on_page = {h.get("term") for h in hits if h.get("page") == pno}
            for name, info in find_person_names(text, ROSTER, STUDENT_NAMES).items():
                if name in known_on_page:
                    continue
                hits.append({"page": pno, "cat": "疑似人名", "term": name,
                             "snip": info["ctx"], "count": info["count"],
                             "is_teacher_hint": any(w in (info["ctx"] or "")
                                                    for w in ("指导", "导师", "教师", "教授", "老师")),
                             "level": sw_level("person.name", "低")})
    return hits


def scan_text_pages(doc):
    units = [(pno + 1, doc[pno].get_text("text") or "") for pno in range(len(doc))]
    return scan_text_units(units), [t for _, t in units]

def face_conf():
    v = SW.get("face.confidence")
    try:
        return float(v)
    except Exception:
        return float(CFG.get("face", {}).get("confidence", 0.8))


def face_sharp():
    v = SW.get("face.sharpness")
    try:
        return float(v)
    except Exception:
        return float(CFG.get("face_sharpness_threshold", 45.0))


def face_min_pct():
    v = SW.get("face.min_size", "3%")
    try:
        s = str(v).strip().rstrip("%")
        f = float(s)
        return f / 100.0 if f > 1 else f
    except Exception:
        return 0.03


_DET = {}


def make_face_detector():
    model_path = CFG.get("face", {}).get("model") or os.path.join(os.path.dirname(APP_DIR), "models", "yunet.onnx")
    if model_path and not os.path.isabs(model_path):
        model_path = os.path.join(os.path.dirname(os.path.abspath(CFG_PATH)), model_path)
    model_path = os.path.abspath(model_path)
    # OpenCV 读取外链模型时不支持中文路径，必要时复制到纯英文目录
    try:
        model_path.encode("ascii")
    except UnicodeEncodeError:
        import shutil
        root = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or os.path.expanduser("~")
        cache = os.path.join(root, "MaskAuditModels")
        os.makedirs(cache, exist_ok=True)
        dst = os.path.join(cache, os.path.basename(model_path))
        try:
            if (not os.path.exists(dst)) or os.path.getsize(dst) != os.path.getsize(model_path):
                shutil.copy2(model_path, dst)
            model_path = dst
        except Exception:
            pass
    try:
        key = (model_path, face_conf())
        if _DET.get("key") == key and _DET.get("obj") is not None:
            return _DET["obj"]
        det = cv2.FaceDetectorYN.create(
            model_path, "", (320, 320),
            face_conf(), 0.3, 5000)
        _DET["key"] = key
        _DET["obj"] = det
        return det
    except Exception:
        print("人脸模型不可用，已跳过人脸检测：", model_path)
        return None


def detect_in_bgr(det, bgr, label, hits):
    """在一张图上检测清晰人脸，返回（命中数, 模糊/马赛克数）。"""
    h, w = bgr.shape[:2]
    scale = 1.0
    if max(h, w) > 2000:  # 超大图先缩小，控制耗时
        scale = 2000.0 / max(h, w)
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)))
        h, w = bgr.shape[:2]
    det.setInputSize((w, h))
    try:
        _, faces = det.detect(bgr)
    except Exception:
        return 0, 0
    if faces is None:
        return 0, 0
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    thr = face_sharp()
    pct = face_min_pct()
    hit = jag = 0
    for f in faces:
        x, y, fw, fh = map(int, f[:4])
        # 过滤图标级小脸，降低误报
        if fw < max(36, int(pct * w)) or fh < max(36, int(pct * h)):
            continue
        x, y = max(0, x), max(0, y)
        roi = gray[y:y+fh, x:x+fw]
        if roi.size == 0:
            continue
        sharp = float(cv2.Laplacian(roi, cv2.CV_64F).var())
        if sharp >= thr:
            hits.append({"page": label, "cat": "疑似未模糊人脸", "term": "face",
                         "snip": f"面部分辨率 {sharp:.1f}"})
            hit += 1
        else:
            jag += 1
    return hit, jag


def scan_faces(doc, dpi=120):
    """PDF 逐页渲染后做 YuNet 人脸检测：清晰人脸视为未遮掩；模糊/马赛克不计违规。"""
    hits = []
    jagged = 0
    det = make_face_detector()
    if det is None:
        return [], 0
    for pno in range(len(doc)):
        try:
            page = doc[pno]
            if not page.get_images(full=True):
                continue
            pix = page.get_pixmap(dpi=dpi)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 4:
                bgr = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
            elif pix.n == 3:
                bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
            else:
                bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            h, j = detect_in_bgr(det, bgr, pno + 1, hits)
            jagged += j
        except Exception:
            continue
    return hits, jagged


def scan_face_images(images, det=None):
    """检查 Office 文档内嵌图片。images: [(页码/序号, 二进制)]。"""
    if det is None:
        det = make_face_detector()
    hits, jagged = [], 0
    if det is None:
        return hits, jagged
    for label, data in images:
        try:
            arr = np.frombuffer(data, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is None or min(bgr.shape[:2]) < 60:
                continue
            h, j = detect_in_bgr(det, bgr, label, hits)
            jagged += j
        except Exception:
            continue
    return hits, jagged

BAD_PERSON_WORDS = ("姓名", "性别", "学号", "学院", "专业", "年级", "班级", "电话", "手机",
                    "邮箱", "申报者", "申报人", "负责人", "成员", "团队", "项目", "名称",
                    "第一", "第二", "第三", "个人", "集体", "签名", "签字", "日期",
                    "指导", "教师", "老师", "教授", "学生", "同学", "学校", "大学")


def _one_name(s, forbid=()):
    """从字段值里取一个姓名；多人、含说明词或格式不规范时返回空。"""
    s = re.sub(r"[（(][^）)]{0,12}[）)]", " ", s or "")
    s = re.sub(r"^[\s:：、,，.。;；\-—_【】\[\]]*", "", s).strip()
    if not s:
        return ""
    first = re.split(r"[\s、,，;；/|]+", s)[0].strip("。.：:；;（）()")
    first = re.sub(r"(等人|等同学|同学|老师|教师|教授|副教授|讲师|同志|先生|女士)$", "", first)
    if not re.fullmatch(r"[\u4e00-\u9fa5·]{2,5}", first):
        return ""
    if any(w in first for w in BAD_PERSON_WORDS) or any(w in first for w in forbid):
        return ""
    return first


def collect_field_names(text, labels, forbid=()):
    """按“字段标签”提取姓名列表，返回（姓名列表, 置信度）。

    行内优先于跨行，跨行优先于整段扁平；只在标签后的一个字段值里取姓名。
    """
    raw = text or ""
    lines = [re.sub(r"[ \t\u3000]+", " ", x).strip() for x in re.split(r"[\r\n]+", raw)]
    lines = [x for x in lines if x]
    flat = re.sub(r"\s+", " ", raw)
    vals, conf = [], "low"
    # 同一行里可能连着下一个字段，取值时在下一个字段标签前截断
    stop_labels = ("项目申报者", "申报者", "申报人", "第一申报人", "项目负责人", "负责人",
                   "团队成员", "项目成员", "成员", "队员", "参与人", "指导老师",
                   "指导教师", "指导教授", "导师", "带队老师", "带队教师", "项目顾问")
    for lab in labels:
        # 申报书表头常写成“项 目 申 报 者”，允许标签字间有空格
        lrx = r"\s*".join(re.escape(c) for c in lab)
        rx = re.compile(lrx + r"[\s:：、,，]*([^\r\n]{1,50})")
        for m in rx.finditer(raw):
            value = m.group(1)
            for lab2 in stop_labels:
                lrx2 = r"\s*".join(re.escape(c) for c in lab2)
                mm = re.search(lrx2, value)
                if mm:
                    value = value[:mm.start()]
            for piece in re.split(r"[、,，;；/|]+", value):
                v = _one_name(piece, forbid)
                if v and v not in vals:
                    vals.append(v)
                    conf = "high"
        # 标签单独一行，值在下一行
        for i, ln in enumerate(lines):
            if re.fullmatch(lrx + r"[\s:：、,，]*", ln) and i + 1 < len(lines):
                v = _one_name(lines[i + 1], forbid)
                if v and v not in vals:
                    vals.append(v)
                    if conf != "high":
                        conf = "medium"
    if not vals:
        # 兜底：整段文本里找标签后的内容（只在没有换行结构时使用）
        for lab in labels:
            lrx = r"\s*".join(re.escape(c) for c in lab)
            for m in re.finditer(lrx + r"[\s:：、,，]*([\u4e00-\u9fa5·]{2,5})", flat):
                v = _one_name(m.group(1), forbid)
                if v and v not in vals:
                    vals.append(v)
                    conf = "low"
    return vals, conf


DECL_STUDENT_LABELS = ("项目申报者", "申报者", "申报人", "第一申报人", "项目负责人", "负责人")
DECL_MEMBER_LABELS = ("团队成员", "项目成员", "成员", "队员", "参与人")
DECL_TEACHER_LABELS = ("指导老师", "指导教师", "指导教授", "导师", "带队老师", "带队教师", "项目顾问")
# 从表头取名字时，明显不是姓名的词
NAME_COLLECT_BAN = ("名单", "分工", "职责", "情况", "信息", "组成", "安排", "说明", "意见",
                    "审批", "盖章", "日期", "时间", "单位", "职务", "职称", "签名", "待定",
                    "未填", "同上", "负责", "参与", "协助", "带领", "组织", "略")
NAME_TITLE_BAN = ("高级", "中级", "初级", "教授", "副教授", "讲师", "助教", "研究员",
                  "副研究员", "助理研究员", "研究实习员", "实验师", "工程师", "博士",
                  "硕士", "学士", "本科", "专科", "研究生", "评审", "专家", "评委",
                  "顾问", "签署", "推荐", "意见", "填写", "认真", "阅读")


def _looks_like_person_name(name):
    """过滤表头里抓到的非姓名片段，避免把“评审/高级/助教”当成姓名。"""
    if not name or any(w in name for w in NAME_TITLE_BAN):
        return False
    if any(w in name for w in PERSON_STOP):
        return False
    if "·" in name:
        return 2 <= len(name) <= 10
    if any(name.startswith(c) for c in COMPOUND_SURNAMES):
        return 3 <= len(name) <= 4
    return 2 <= len(name) <= 3 and name[0] in PERSON_SURNAMES


def docx_table_names(path):
    """按 docx 表格结构取申报者、合作者与指导老师姓名（比纯文本更准）。"""
    import xml.etree.ElementTree as ET
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(lp(path)) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    students, teachers = [], []
    for tbl in root.iter(w + "tbl"):
        section = ""
        for tr in tbl.findall(w + "tr"):
            cells = []
            for tc in tr.findall(w + "tc"):
                txt = "".join(t.text or "" for t in tc.iter(w + "t"))
                cells.append(re.sub(r"\s+", " ", txt).strip())
            joined = " ".join(cells)
            if "指导老师" in joined or "指导教师" in joined:
                section = "老师"
            elif "申报者情况" in joined or "合作者情况" in joined:
                section = "学生"
            if not section:
                continue
            for c in cells:
                if _looks_like_person_name(c):
                    (teachers if section == "老师" else students).append(c)
    return students, teachers


def extract_declared_names(text, path=None, ext=""):
    """从整本申报书提取申报者、成员与指导老师姓名，供“项目内人名”对照使用。"""
    text = (text or "")[:60000]
    students, _ = collect_field_names(text, DECL_STUDENT_LABELS, NAME_COLLECT_BAN)
    members, _ = collect_field_names(text, DECL_MEMBER_LABELS, NAME_COLLECT_BAN)
    teachers, _ = collect_field_names(text, DECL_TEACHER_LABELS, NAME_COLLECT_BAN)
    if ext == ".docx" and path:
        try:
            ts, tt = docx_table_names(path)
            students = ts + students
            teachers = tt + teachers
        except Exception:
            pass

    def uniq(vals):
        out = []
        for v in vals:
            if v not in out and _looks_like_person_name(v):
                out.append(v)
        return out[:20]

    tt = uniq(teachers)
    st = uniq(students + [m for m in members if m not in students])
    # 同时出现在成员与指导老师栏时，按指导老师处理
    return {"学生": [n for n in st if n not in tt], "老师": tt}


def decl_full_text(path, ext):
    """读取整本申报书文本，用于提取全部成员与指导老师姓名。

    表头判定另走 decl_scope_text（只看第一页），两者互不影响。
    """
    if ext == ".pdf":
        doc, tmp = open_pdf(path)
        try:
            parts, total = [], 0
            for i in range(len(doc)):
                t = doc[i].get_text("text") or ""
                if t:
                    parts.append(t)
                    total += len(t)
                    if total > 120000:
                        break
            return "\n".join(parts)[:120000]
        finally:
            try:
                doc.close()
            except Exception:
                pass
            if tmp:
                try:
                    os.remove(tmp)
                except Exception:
                    pass
    units, _images = load_office(path, ext)
    return "\n".join(t for _, t in units)[:60000]


def build_project_names(items):
    """按项目从各自的申报书提取姓名；未开启或申报书没有文本层时为空。"""
    if not CFG.get("checks", {}).get("person_project", True):
        return {}
    if sw("person.project") == "忽略":
        return {}
    by_proj = defaultdict(list)
    for it in items:
        if it.get("kind") == "申报书":
            by_proj[it.get("project") or ""].append(it)
    names = {}
    for proj, decls in by_proj.items():
        # 同一项目可能有多份申报书（遮掩/未遮掩），合并姓名以免漏人
        decls.sort(key=lambda x: (x.get("scope") == "非遮掩版", len(x.get("rel") or "")))
        got = {"学生": [], "老师": []}
        for it in decls:
            ext = os.path.splitext(it["path"])[1].lower()
            try:
                text = decl_full_text(it["path"], ext)
            except Exception:
                continue
            one = extract_declared_names(text, it["path"], ext)
            for k in ("学生", "老师"):
                for n in one[k]:
                    if n not in got[k] and len(got[k]) < 20:
                        got[k].append(n)
        # 同一人既是成员又出现在指导老师栏时，按指导老师算
        got["学生"] = [n for n in got["学生"] if n not in got["老师"]]
        if got["学生"] or got["老师"]:
            names[proj] = got
    return names


def decl_scope_text(text_units):
    """表头默认只看第一页；第一页缺申报者或负责人时再看第二页，避免把正文成员表算进来。"""
    texts = [t or "" for _, t in text_units]
    if not texts:
        return ""
    p1 = texts[0]
    has_app = re.search(r"(项目申报者|申报者|申报人|第一申报人)", p1)
    has_lead = re.search(r"(项目负责人|负责人)", p1)
    if has_app and has_lead:
        return p1
    return "\n".join(texts[:2])


def declaration_rule_text(text):
    """无本地模型时的表头判断：按行定位字段，并有防误判的置信度处理。"""
    raw = text or ""
    dn, dconf = collect_field_names(raw, ["项目申报者", "申报者", "申报人", "第一申报人"])
    ln, lconf = collect_field_names(raw, ["项目负责人", "负责人"],
                                    forbid=("团队", "学院", "部门", "指导"))
    # 表头姓名被打码或留空时，说明原因，避免只显示“待人工”却不说为什么
    masked = re.search(
        r"(项目申报者|申报者|申报人|项目负责人|负责人)[\s:：、,，]*"
        r"([*＊xX×]{2,}|已打码|已遮掩|已匿名|空白|无)", raw)
    if masked and (not dn or not ln):
        return {"verdict": "待人工",
                "detail": "表头姓名已打码或留空，无法比对申报者与负责人，请人工确认",
                "declaration_n": len(dn), "leader_n": len(ln), "by": "rule",
                "confidence": "low"}
    # 交叉核对：只要申报者姓名出现在“负责人”字段中，就视为一致，避免取错某个“负责人”
    if len(dn) == 1 and dn[0] in ln:
        return {"verdict": "通过", "detail": "申报者在负责人字段中（规则判断，含防误判核对）",
                "declaration_n": 1, "leader_n": len(ln), "by": "rule",
                "confidence": lconf}
    if not dn:
        verdict, detail = "待人工", "未识别到“申报者”字段，建议人工查看表头"
    elif len(dn) > 1:
        verdict, detail = "待人工", f"“申报者”字段可能含 {len(dn)} 人，建议人工核对"
    elif not ln:
        verdict, detail = "待人工", "未识别到“负责人”字段，建议人工查看"
    elif len(ln) > 1:
        verdict, detail = "待人工", f"“负责人”字段含 {len(ln)} 人，无法确认对应关系"
    elif dn[0] == ln[0]:
        verdict, detail = "通过", "表头申报者 1 人且为负责人（规则判断）"
    elif dconf == "high" and lconf == "high":
        verdict, detail = "不通过", "申报者与负责人不一致"
    else:
        # 字段格式不规范时宁可交给人工，也不误判
        verdict, detail = "待人工", "字段格式不规范，申报者与负责人无法可靠比对"
    return {"verdict": verdict, "detail": detail, "declaration_n": len(dn),
            "leader_n": len(ln), "by": "rule", "confidence": lconf}

_LLM_STATE = {"probed": False, "ok": False}


def _llm_base():
    llm = CFG.get("llm", {})
    return (llm.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")


def llm_ready(timeout=5):
    """默认不启用本地模型；启用后先用 /api/tags 快速探测，不可用则全部走规则。"""
    if CFG.get("llm", {}).get("enabled") is not True:
        _LLM_STATE["probed"] = True
        _LLM_STATE["ok"] = False
        return False
    if _LLM_STATE["probed"]:
        return _LLM_STATE["ok"]
    _LLM_STATE["probed"] = True
    try:
        import urllib.request
        with urllib.request.urlopen(_llm_base() + "/api/tags", timeout=timeout) as r:
            r.read(64)
        _LLM_STATE["ok"] = True
    except Exception:
        _LLM_STATE["ok"] = False
    return _LLM_STATE["ok"]


def llm_chat(prompt, max_tokens=400, timeout=120):
    """调用本机或内网 Ollama（think=false）；任何一次失败后本次检查不再重试。"""
    import urllib.request
    if not llm_ready():
        raise RuntimeError("本地模型不可用")
    body = json.dumps({
        "model": CFG.get("llm", {}).get("model", "qwen3.5-9b:q6"),
        "messages": [{"role": "user", "content": prompt}],
        "think": False,
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": max_tokens},
    }).encode("utf-8")
    req = urllib.request.Request(_llm_base() + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read().decode("utf-8"))
        return j.get("message", {}).get("content", "") or ""
    except Exception:
        _LLM_STATE["ok"] = False   # 超时/报错后，后续申报书直接走规则，避免拖几小时
        raise

def ai_semantic_on():
    """AI 增强总开关 + 语义判定开关都打开时才调用本地模型。"""
    return sw_on("ai.enable", True) and sw_on("ai.semantic", True)


def declaration_check_text(raw_text):
    """优先让本地模型判断表头；失败时回退到规则。"""
    text = re.sub(r"\n{2,}", "\n", raw_text or "")[:12000]
    if not text.strip():
        return {"verdict": "待人工", "detail": "未读取到文本层，可能为扫描件", "by": "rule"}
    if not ai_semantic_on():
        return declaration_rule_text(raw_text)
    prompt = (
        "/no_think\n"
        "你是挑战杯匿名审查助手。下面是某项目申报书的文本（含前两页）。只判断表头两项：\n"
        "1) “申报者”字段是否只有 1 人（表格正文里多人不算）；\n"
        "2) 该申报者是否与“负责人/项目负责人”为同一人（姓名相同即一致，忽略空格、括号、签名）。\n"
        "如果文本中找不到“负责人”字段，或无法确认，输出“待人工”，不要判“不通过”。\n"
        "只输出 JSON，不要解释，不要输出任何真实姓名：\n"
        '{"verdict":"通过|不通过|待人工","declaration_count":整数,"same_person":true或false,"reason":"不超过30字，禁止含姓名"}\n'
        "文本：\n" + text
    )
    try:
        out = llm_chat(prompt, max_tokens=300)
        m = re.search(r"\{.*?\}", out, re.S)
        if m:
            j = json.loads(m.group(0))
            verdict = j.get("verdict", "待人工")
            reason = str(j.get("reason", "") or "").strip()
            if not reason:
                reason = ("本地模型无法确认表头，请人工核对"
                          if verdict == "待人工" else "本地模型判断")
            return {"verdict": verdict, "detail": reason[:60], "by": "llm",
                    "declaration_n": j.get("declaration_count"),
                    "same_person": j.get("same_person")}
    except Exception:
        pass
    # 规则兜底用完整文本，避免负责人位于第二页、被截断后误判
    return declaration_rule_text(raw_text)

def open_pdf(path):
    """超长路径先复制到短路径再打开，返回 (doc, 临时文件)。"""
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

def _para_text(xml, para_close, tag):
    """按段落切分 XML，提取每个段落的文本，保留换行。

    只认 <w:t> / <a:t> 本身（允许带属性），不要把 <w:tab/>、<w:tbl> 等标签算进来。
    """
    pat = re.compile(r"<%s(?:\s[^>]*)?>(.*?)</%s>" % (tag, tag), re.S)
    out = []
    for chunk in xml.split(para_close):
        t = html.unescape("".join(pat.findall(chunk)))
        if t.strip():
            out.append(t)
    return "\n".join(out)


def read_docx(path, include_comments=True, include_deleted=True):
    with zipfile.ZipFile(lp(path)) as z:
        names = z.namelist()
        order = ["word/document.xml"]
        order += sorted(n for n in names
                        if re.match(r"word/(header|footer|comments|footnotes|endnotes)\d*\.xml$", n)
                        and (include_comments or "comments" not in n))
        parts = []
        for n in order:
            if n not in names:
                continue
            xml = z.read(n).decode("utf-8", "ignore")
            t = _para_text(xml, "</w:p>", "w:t")
            if include_deleted:
                deleted = html.unescape("".join(re.findall(r"<w:delText[^>]*>(.*?)</w:delText>", xml, re.S)))
                if deleted.strip():
                    t += "\n" + deleted
            if t.strip():
                parts.append(t)
        return [(1, "\n".join(parts))]


def read_pptx(path, include_notes=True):
    with zipfile.ZipFile(lp(path)) as z:
        names = z.namelist()
        slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
        slides.sort(key=lambda n: int(re.search(r"slide(\d+)\.xml", n).group(1)))
        units = []
        for i, n in enumerate(slides, 1):
            xml = z.read(n).decode("utf-8", "ignore")
            text = _para_text(xml, "</a:p>", "a:t")
            notes = f"ppt/notesSlides/notesSlide{i}.xml"
            if include_notes and notes in names:
                nx = z.read(notes).decode("utf-8", "ignore")
                text += "\n" + _para_text(nx, "</a:p>", "a:t")
            units.append((i, text))
        return units


def read_xlsx(path, include_hidden=True):
    from openpyxl import load_workbook
    wb = load_workbook(lp(path), read_only=True, data_only=True)
    units = []
    try:
        for i, ws in enumerate(wb.worksheets, 1):
            if not include_hidden and getattr(ws, "sheet_state", "visible") != "visible":
                continue
            lines = []
            for row in ws.iter_rows(values_only=True):
                vals = [str(c) for c in row if c is not None and str(c).strip() != ""]
                if vals:
                    lines.append("\t".join(vals))
            units.append((i, "\n".join(lines)))
    finally:
        wb.close()
    return units


def docx_images(path):
    with zipfile.ZipFile(lp(path)) as z:
        return [(1, z.read(n)) for n in z.namelist()
                if n.startswith("word/media/") and n.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif"))]


def pptx_images(path):
    out = []
    with zipfile.ZipFile(lp(path)) as z:
        names = set(z.namelist())
        slides = sorted([n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                        key=lambda n: int(re.search(r"slide(\d+)\.xml", n).group(1)))
        for i, n in enumerate(slides, 1):
            rels = n.replace("slides/", "slides/_rels/") + ".rels"
            if rels not in names:
                continue
            xml = z.read(rels).decode("utf-8", "ignore")
            for tgt in re.findall(r'Target="\.\./media/([^"]+)"', xml):
                p = "ppt/media/" + tgt
                if p in names and tgt.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif")):
                    out.append((i, z.read(p)))
    return out


def xlsx_images(path):
    with zipfile.ZipFile(lp(path)) as z:
        return [(1, z.read(n)) for n in z.namelist()
                if n.startswith("xl/media/") and n.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif"))]


def load_office(path, ext):
    """返回（文本单元, 内嵌图片）。文本单元为 [(页码/序号, 文本)]。"""
    if ext == ".docx":
        return read_docx(path,
                         include_comments=sw_on("doc.comments", True),
                         include_deleted=sw_on("doc.track_changes", True)), docx_images(path)
    if ext == ".pptx":
        return read_pptx(path, include_notes=sw_on("doc.speaker_notes", True)), pptx_images(path)
    if ext == ".xlsx":
        return read_xlsx(path, include_hidden=sw_on("doc.hidden", True)), xlsx_images(path)
    raise ValueError("unsupported")


def pdf_metadata(doc):
    """读取 PDF 属性与 XMP，返回 [(字段, 值)]。"""
    items = []
    try:
        for k, v in (doc.metadata or {}).items():
            if v and str(v).strip() and str(v).strip() not in ("-", "unknown"):
                items.append((str(k), str(v).strip()))
    except Exception:
        pass
    try:
        xmp = doc.get_xml_metadata() or ""
        for key in ("dc:creator", "dc:title", "dc:description", "pdf:Producer", "xmp:CreatorTool"):
            for m in re.finditer(r"<%s[^>]*>(.*?)</%s>" % (key, key), xmp, re.S):
                val = re.sub(r"\s+", " ", m.group(1)).strip()
                if val:
                    items.append((key, val))
    except Exception:
        pass
    return items


def office_metadata(path):
    """读取 Office 文档属性（docProps/core.xml、app.xml、custom.xml）。"""
    items = []
    fields = {
        "dc:creator": "作者", "cp:lastModifiedBy": "最后保存者",
        "dc:title": "标题", "dc:subject": "主题", "cp:keywords": "关键词",
        "dc:description": "备注", "cp:category": "类别",
        "Company": "单位", "Manager": "管理者", "Template": "模板",
    }
    try:
        with zipfile.ZipFile(lp(path)) as z:
            for part in ("docProps/core.xml", "docProps/app.xml", "docProps/custom.xml"):
                if part not in z.namelist():
                    continue
                xml = z.read(part).decode("utf-8", "ignore")
                for tag, val in re.findall(r"<([A-Za-z0-9:_]+)[^>]*>([^<]{1,200})</\1>", xml):
                    val = html.unescape(val).strip()
                    if not val or tag in ("cp:revision", "dcterms:created", "dcterms:modified"):
                        continue
                    items.append((fields.get(tag, tag), val))
    except Exception:
        pass
    return items


def scan_metadata(items):
    """在文档属性中查找敏感词、教师名单与邮箱。"""
    hits, seen = [], set()
    for field, val in items:
        for cat, term, level in TERMS:
            if term and term in val:
                key = (field, val, term)
                if key in seen:
                    continue
                seen.add(key)
                hits.append({"page": 0, "cat": "文档元数据", "term": term,
                             "snip": f"{field}：{val[:60]}", "level": level})
        for name in ROSTER:
            if name and name in val:
                key = (field, val, name)
                if key in seen:
                    continue
                seen.add(key)
                hits.append({"page": 0, "cat": "文档元数据", "term": name,
                             "snip": f"{field}：{val[:60]}"})
        for m in EMAIL_RE.finditer(val):
            key = (field, val, m.group(0))
            if key in seen:
                continue
            seen.add(key)
            hits.append({"page": 0, "cat": "文档元数据", "term": m.group(0),
                         "snip": f"{field}：{val[:60]}"})
    return hits


_OCR_ENGINE = {}


def ocr_image_conf(bgr):
    """本地 OCR（RapidOCR）。返回（识别文本, 平均置信度）。"""
    try:
        from rapidocr_onnxruntime import RapidOCR
        if "engine" not in _OCR_ENGINE:
            _OCR_ENGINE["engine"] = RapidOCR()
        res, _ = _OCR_ENGINE["engine"](bgr)
        if not res:
            return "", 0.0
        txt = " ".join(str(r[1]) for r in res if len(r) > 1)
        confs = []
        for r in res:
            if len(r) > 2:
                try:
                    confs.append(float(r[2]))
                except Exception:
                    pass
        return txt, (sum(confs) / len(confs) if confs else 0.0)
    except Exception as e:
        if not _OCR_ENGINE.get("warned"):
            _OCR_ENGINE["warned"] = True
            print("OCR 组件不可用，已跳过扫描件复核：", e)
        return "", 0.0


def ocr_image(bgr):
    return ocr_image_conf(bgr)[0]


def _char_count(txt):
    return len(re.sub(r"\s", "", txt or ""))


def ocr_with_retry(bgr):
    """识别一页图像文字；结果过少时旋转 90° 重试，兼容竖排文本。"""
    txt, conf = ocr_image_conf(bgr)
    if _char_count(txt) >= 6 and conf >= 0.55:
        return txt, conf
    try:
        t2, c2 = ocr_image_conf(cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE))
        if _char_count(t2) > _char_count(txt) or (c2 > conf and _char_count(t2) == _char_count(txt)):
            txt, conf = t2, c2
    except Exception:
        pass
    return txt, conf


def _prepare_for_ocr(bgr):
    """低分辨率图片先放大，提升 OCR 识别率。"""
    h, w = bgr.shape[:2]
    if max(h, w) < 1000:
        s = 1000.0 / max(h, w)
        bgr = cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_CUBIC)
    return bgr


def _page_bgr(page, dpi):
    pix = page.get_pixmap(dpi=dpi)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    if pix.n == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def ocr_pdf_pages(doc, units, max_pages=30, dpi=150):
    """对没有文本层的 PDF 页面做 OCR。

    先按较低分辨率识别；结果过少或置信度低时才提高分辨率重试，
    避免所有页面都用高分辨率渲染拖慢整体速度。
    返回（文本单元, OCR 页码, 识别过少的页数）。
    """
    ocr_pages = set()
    low = 0
    skipped = 0
    deadline = time.time() + float(CFG.get("ocr_time_budget_sec", 90))
    for pno, text in units:
        if len(text.strip()) >= 10:
            continue
        if len(ocr_pages) >= max_pages:
            break
        if time.time() > deadline:
            skipped = sum(1 for _, t in units if len(t.strip()) < 10)
            break
        try:
            txt, conf = ocr_with_retry(_prepare_for_ocr(_page_bgr(doc[pno - 1], dpi)))
            if _char_count(txt) < 4 or conf < 0.45:
                try:
                    txt2, conf2 = ocr_with_retry(_prepare_for_ocr(_page_bgr(doc[pno - 1], 260)))
                    if _char_count(txt2) > _char_count(txt) or conf2 > conf:
                        txt, conf = txt2, conf2
                except Exception:
                    pass
            if _char_count(txt) >= 4:
                units = [(p, txt if p == pno else t) for p, t in units]
                ocr_pages.add(pno)
            else:
                low += 1
        except Exception:
            continue
    return units, ocr_pages, low, skipped


def ocr_office_images(units, images, max_images=20):
    """识别 Office 内嵌图片中的文字，合并到对应页/幻灯片的文本单元。"""
    extra = defaultdict(list)
    labels, low, used = set(), 0, 0
    skipped = 0
    deadline = time.time() + float(CFG.get("ocr_time_budget_sec", 90))
    for label, data in images:
        if used >= max_images:
            break
        if time.time() > deadline:
            skipped = max(0, len(images) - used)
            break
        try:
            bgr = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
            if bgr is None or min(bgr.shape[:2]) < 80:
                continue
            used += 1
            txt, _conf = ocr_with_retry(_prepare_for_ocr(bgr))
            if len(re.sub(r"\s", "", txt)) >= 4:
                extra[label].append(txt)
                labels.add(label)
            else:
                low += 1
        except Exception:
            continue
    if extra:
        merged = []
        for p, t in units:
            merged.append((p, t + ("\n" + "\n".join(extra[p]) if extra.get(p) else "")))
        for lbl, texts in extra.items():
            if not any(p == lbl for p, _ in merged):
                merged.append((lbl, "\n".join(texts)))
        units = merged
    return units, labels, low, skipped


def free_mem_gb():
    """当前可用内存（GB）；取不到时按宽裕处理。"""
    try:
        import psutil
        return psutil.virtual_memory().available / (1024 ** 3)
    except Exception:
        return 8.0


def ocr_limits():
    """OCR 上限；内存紧张时自动降低，避免低配电脑被拖垮。"""
    pages = int(CFG.get("ocr_max_pages", 30))
    images = int(CFG.get("ocr_max_images", 20))
    if free_mem_gb() < 2.5:
        pages = min(pages, 10)
        images = min(images, 8)
    return max(1, pages), max(1, images)


def pick_workers(n):
    """并行进程数：同时参考 CPU 与可用内存，低配电脑自动降为单进程。"""
    try:
        v = int(os.environ.get("MASK_AUDIT_WORKERS", "0"))
        if v > 0:
            return max(1, min(v, 8))
    except Exception:
        pass
    cpu = os.cpu_count() or 2
    if cpu <= 2 or n <= 1:
        return 1
    avail = free_mem_gb()
    if avail < 2.0:
        return 1
    if avail < 4.0:
        return 2
    return min(4, max(2, cpu // 2))


def _print_rec(idx, total, rec):
    d = rec.get("declaration")
    print(f"[{idx}/{total}] {os.path.basename(rec.get('file', ''))[:36]} | {rec.get('pages', 0)}页 | "
          f"命中{len(rec.get('hits') or [])} | 人脸{rec.get('face_hits', 0)} | "
          + (f"申报书:{d['verdict']}" if d else "")
          + (" | 复用缓存" if rec.get("cached") else "")
          + f" | {rec.get('elapsed', 0)}s"
          + (f" | 失败:{rec['error']}" if rec.get("error") else ""), flush=True)


def process_one(item, checks):
    """检查单个文件。结果可序列化，供并行进程与缓存复用。"""
    t0 = time.time()
    ext = os.path.splitext(item["path"])[1].lower()
    rec = {"file": item["rel"], "project": item["project"], "kind": item["kind"],
           "scope": item["scope"], "pages": 0, "hits": [], "face_hits": 0,
           "face_blurred": 0, "declaration": None, "error": None, "note": "",
           "cached": False}
    # 文件名命中与内容无关，每次重算，避免文件改名后沿用旧结果
    if sw_on("file.filename_scan", True):
        base_name = os.path.basename(item["rel"])
        for cat, term, level in TERMS:
            if term and term in base_name:
                rec["hits"].append({"page": 0, "cat": "文件名", "term": term,
                                    "snip": base_name[:80], "level": level})
    name_hits = len(rec["hits"])

    decl_names = item.get("decl_names") or {}
    name_salt = ""
    if decl_names:
        name_salt = hashlib.md5(json.dumps(decl_names, sort_keys=True, ensure_ascii=False)
                                .encode("utf-8")).hexdigest()[:8]
    key = None
    cached = None
    if CACHE_ON:
        try:
            key = cache_key(item["path"], name_salt)
            cached = cache_get(key)
        except Exception:
            key = None
    if cached:
        rec["pages"] = cached.get("pages", 0)
        rec["hits"].extend(cached.get("hits") or [])
        rec["face_hits"] = cached.get("face_hits", 0)
        rec["face_blurred"] = cached.get("face_blurred", 0)
        rec["declaration"] = cached.get("declaration")
        rec["note"] = cached.get("note", "")
        rec["cached"] = True
        rec["elapsed"] = round(time.time() - t0, 1)
        return rec

    decl_on = sw_on("file.declaration_check", checks.get("declaration", True))
    decl_depth = str(SW.get("file.declaration_depth", "仅表头"))
    decl_header = sw_on("file.declaration_header_rule", True)
    tmp = None
    try:
        if ext == ".pdf":
            doc, tmp = open_pdf(item["path"])
            rec["pages"] = len(doc)
            text_units = [(pno + 1, doc[pno].get_text("text") or "") for pno in range(len(doc))]
            ocr_pages = set()
            if checks.get("scan_ocr", True) and sw_on("ocr.enable", True):
                ocr_pages_max, _ = ocr_limits()
                text_units, ocr_pages, low_pages, ocr_skipped = ocr_pdf_pages(
                    doc, text_units, ocr_pages_max)
                if ocr_skipped:
                    extra = (f"OCR 达到单文件时间上限，约 {ocr_skipped} 页未识别；"
                             f"如果担心漏检，可把资料分成小批再查")
                    rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
                if ocr_pages:
                    extra = (f"第 {len(ocr_pages)} 页无文本层，已用 OCR 识别，"
                             f"结果可能存在误差，建议人工复核")
                    rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
                if low_pages:
                    extra = (f"另有 {low_pages} 页识别结果过少，可能为手写、竖排或分辨率过低，"
                             f"请人工查看")
                    rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
            is_decl = item["kind"] == "申报书"
            if is_decl and not decl_on:
                rec["note"] = (rec["note"] + "；" if rec["note"] else "") + "按规则未检查申报书"
            else:
                if checks.get("text", True) and (not is_decl or decl_depth == "全文"):
                    text_hits = scan_text_units(text_units, None if is_decl else decl_names)
                    for h in text_hits:
                        if h["page"] in ocr_pages:
                            h["by"] = "ocr"
                    rec["hits"].extend(text_hits)
                if checks.get("faces", True) and not is_decl:
                    fh, jag = scan_faces(doc)
                    rec["face_hits"], rec["face_blurred"] = len(fh), jag
                    rec["hits"].extend(fh)
                if is_decl and decl_on and decl_header:
                    # 扫描版申报书：前两页单独做一次高分辨率 OCR，专读表头
                    if sw_on("ai.ocr_fallback", True) and \
                            sum(len(t.strip()) for _, t in text_units[:2]) < 20:
                        for i in range(min(2, len(doc))):
                            try:
                                htxt, _ = ocr_with_retry(_prepare_for_ocr(_page_bgr(doc[i], 250)))
                                if htxt.strip():
                                    text_units = [(p, (t + "\n" + htxt) if p == i + 1 else t)
                                                  for p, t in text_units]
                            except Exception:
                                pass
                    rec["declaration"] = declaration_check_text(decl_scope_text(text_units))
            if checks.get("metadata_check", True) and sw("doc.properties") != "忽略":
                rec["hits"].extend(scan_metadata(pdf_metadata(doc)))
            if not any(t.strip() for _, t in text_units) and not rec["note"]:
                rec["note"] = "未读取到文本层，可能为扫描件，建议人工查看"
            doc.close()
        else:
            units, images = load_office(item["path"], ext)
            rec["pages"] = len(units)
            ocr_labels = set()
            if checks.get("text", True) and checks.get("scan_ocr", True) \
                    and sw_on("ocr.enable", True) and images:
                _, ocr_images_max = ocr_limits()
                units, ocr_labels, low_imgs, ocr_skipped = ocr_office_images(
                    units, images, ocr_images_max)
                if ocr_skipped:
                    extra = (f"OCR 达到单文件时间上限，约 {ocr_skipped} 张图片未识别；"
                             f"如果担心漏检，可把资料分成小批再查")
                    rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
                if ocr_labels:
                    extra = (f"已用 OCR 识别 {len(ocr_labels)} 处内嵌图片文字，"
                             f"结果可能存在误差，建议人工复核")
                    rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
                if low_imgs:
                    extra = f"另有 {low_imgs} 张图片识别结果过少，可能为手写或分辨率过低，请人工查看"
                    rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
            is_decl = item["kind"] == "申报书"
            if is_decl and not decl_on:
                rec["note"] = (rec["note"] + "；" if rec["note"] else "") + "按规则未检查申报书"
            else:
                if checks.get("text", True) and (not is_decl or decl_depth == "全文"):
                    text_hits = scan_text_units(units, None if is_decl else decl_names)
                    for h in text_hits:
                        if h["page"] in ocr_labels:
                            h["by"] = "ocr"
                    rec["hits"].extend(text_hits)
                if checks.get("faces", True) and images and not is_decl:
                    fh, jag = scan_face_images(images)
                    rec["face_hits"], rec["face_blurred"] = len(fh), jag
                    rec["hits"].extend(fh)
                if is_decl and decl_on and decl_header:
                    rec["declaration"] = declaration_check_text(decl_scope_text(units))
            if checks.get("metadata_check", True) and sw("doc.properties") != "忽略":
                rec["hits"].extend(scan_metadata(office_metadata(item["path"])))
            if not any(t.strip() for _, t in units):
                rec["note"] = "文档内未读取到文字（可能为纯图片或扫描件），建议人工查看"
    except Exception as e:
        rec["error"] = error_of(e)
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except Exception:
                pass
    for h in rec["hits"]:
        if "level" not in h:
            h["level"] = LEVELS.get(h.get("cat", ""), "")
    if rec["declaration"] and not rec["declaration"].get("detail"):
        rec["declaration"]["detail"] = "表头未能可靠识别，请人工核对申报者与负责人"
    if rec["declaration"] and rec["declaration"].get("by") == "rule":
        extra = "表头由规则判断（未使用本地模型），复杂表格建议人工复核"
        rec["note"] = (rec["note"] + "；" + extra) if rec["note"] else extra
    if key and not rec["error"]:
        cache_put(key, {
            "pages": rec["pages"],
            "hits": rec["hits"][name_hits:],
            "face_hits": rec["face_hits"],
            "face_blurred": rec["face_blurred"],
            "declaration": rec["declaration"],
            "note": rec["note"],
        })
    rec["elapsed"] = round(time.time() - t0, 1)
    return rec


def main():
    files, bad, all_items = [], [], []
    skip_dirs = {"_遮眼检查报告", "tmp_pdf", "__MACOSX", ".git", ".idea"}
    for dp, dn, fn in os.walk(WALK_ROOT):
        segs = dp.split(os.sep)
        if any(s in skip_dirs or s.startswith(".") or "项目全称" in s for s in segs):
            continue
        for f in sorted(fn):
            if f.startswith("~$") or "项目全称" in f or "【……】" in f:
                continue
            ext = os.path.splitext(f)[1].lower()
            if ext not in SUPPORTED and ext not in LEGACY:
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, WALK_ROOT)
            parts = rel.split(os.sep)
            if parts[0].startswith("打回后补交"):
                proj = "补交/" + (parts[1] if len(parts) > 1 else "")
            else:
                proj = parts[0]
            item = {"path": p, "rel": rel, "project": proj, "kind": classify(f),
                    "scope": scope_of(rel)}
            scope_mode = str(SW.get("file.scope", "排除无遮掩版"))
            if ext in LEGACY:
                item.update({"file": rel, "pages": 0, "hits": [], "face_hits": 0, "face_blurred": 0,
                             "declaration": None, "error": f"旧版 {LEGACY[ext]} 格式暂不支持，"
                             f"请另存为 {ext}x 或导出 PDF 后重试"})
                bad.append(item)
                continue
            # 人名来源也包含被检查范围排除的“无遮掩版”申报书（姓名最全）
            all_items.append(item)
            if scope_mode == "仅遮掩版" and item["scope"] != "遮掩版":
                continue
            if scope_mode == "排除无遮掩版" and item["scope"] == "非遮掩版":
                continue
            files.append(item)
    files.sort(key=lambda x: x["rel"])
    # 项目内人名对照：先读各项目申报书表头，把姓名带到该项目其它材料里查
    proj_names = build_project_names(all_items)
    if proj_names:
        print(f"项目人名对照：已从 {len(proj_names)} 个项目的申报书提取到姓名")
    for it in files:
        got = proj_names.get(it["project"])
        if got:
            it["decl_names"] = got
    print(f"待检查文件：{len(files)} 个 | 无法检查：{len(bad)} 个")
    checks = CFG.get("checks", {})
    workers = pick_workers(len(files))
    if workers > 1:
        print(f"并行检查：{workers} 个进程（可用环境变量 MASK_AUDIT_WORKERS 调整）")
    results = []
    if workers > 1 and len(files) > 1:
        try:
            from concurrent.futures import ProcessPoolExecutor, as_completed
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futures = {ex.submit(process_one, it, checks): it for it in files}
                for idx, fut in enumerate(as_completed(futures), 1):
                    it = futures[fut]
                    try:
                        rec = fut.result()
                    except Exception as e:
                        rec = {"file": it["rel"], "project": it["project"], "kind": it["kind"],
                               "scope": it["scope"], "pages": 0, "hits": [], "face_hits": 0,
                               "face_blurred": 0, "declaration": None, "cached": False,
                               "error": error_of(e), "note": "", "elapsed": 0}
                    results.append(rec)
                    _print_rec(idx, len(files), rec)
        except Exception as e:
            print("并行检查不可用，已改为逐个检查：", e)
            results = []
            for idx, it in enumerate(files, 1):
                rec = process_one(it, checks)
                results.append(rec)
                _print_rec(idx, len(files), rec)
    else:
        for idx, it in enumerate(files, 1):
            rec = process_one(it, checks)
            results.append(rec)
            _print_rec(idx, len(files), rec)
    results.sort(key=lambda r: r["file"])
    cache_prune()
    results.extend(bad)
    with open(lp(os.path.join(OUT, "明细.json")), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    # 控制台总统计（Excel 报告统一由 generate_report_college.py 生成，避免两份内容不一致）
    total = defaultdict(int)
    for rec in results:
        for h in rec["hits"]:
            total[h["cat"]] += 1
    print("\n=== 汇总 ===")
    for k, v in sorted(total.items(), key=lambda x: -x[1]):
        print(f"{k}: {v}")
    print(f"文件 {len(results)} 个 | 未成功检查 {sum(1 for r in results if r.get('error'))} 个")
    print(f"明细：{os.path.join(OUT, '明细.json')}")

if __name__ == "__main__":
    main()
