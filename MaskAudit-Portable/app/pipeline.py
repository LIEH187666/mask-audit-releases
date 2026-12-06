# -*- coding: utf-8 -*-
"""一键流水线：检查 -> 复核 -> 上一轮对比 -> 生成 Excel -> 打开报告目录。"""
import os, sys, json, subprocess

APP_DIR = os.path.dirname(os.path.abspath(__file__))
INSTALL_ROOT = os.path.dirname(APP_DIR)
CFG_PATH = os.path.join(APP_DIR, "rules.json")
CFG = json.load(open(CFG_PATH, encoding="utf-8"))

def ask_root():
    print("首次使用：请填写“学院申报资料”的根目录（例如 D:\\挑战杯\\学院申报资料）。")
    p = input("路径：").strip().strip('"')
    if not os.path.isdir(p):
        print("目录不存在，退出。")
        sys.exit(1)
    CFG.setdefault("paths", {})["data_root"] = p
    json.dump(CFG, open(CFG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return p

def resolve(arg):
    root = CFG.get("paths", {}).get("data_root") or ""
    if not root or not os.path.isdir(root):
        root = ask_root()
    if not arg:
        dirs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
        print("可用学院目录：")
        for i, d in enumerate(dirs, 1):
            print(f"  {i}. {d}")
        sel = input("输入编号或目录名（也可直接粘贴完整路径）：").strip().strip('"')
        arg = dirs[int(sel) - 1] if sel.isdigit() and 0 < int(sel) <= len(dirs) else sel
    if os.path.isdir(arg):
        return os.path.abspath(arg)
    for d in os.listdir(root):
        if arg in d and os.path.isdir(os.path.join(root, d)):
            return os.path.join(root, d)
    print(f"未找到：{arg}")
    sys.exit(1)

def run(script, base):
    env = os.environ.copy()
    env["MASK_AUDIT_ROOT"] = CFG.get("paths", {}).get("data_root", "")
    env["MASK_AUDIT_CONFIG"] = CFG_PATH
    env["MASK_AUDIT_LIBS"] = os.path.join(INSTALL_ROOT, "pylibs")
    env["PYTHONIOENCODING"] = "utf-8"
    print(f"\n>>> {script}")
    subprocess.run([sys.executable, os.path.join(APP_DIR, script), base],
                   env=env, cwd=APP_DIR, check=True)

def main():
    base = resolve(sys.argv[1] if len(sys.argv) > 1 else "")
    checks = CFG.get("checks", {})
    run("run_check.py", base)
    run("verify_college.py", base)
    if checks.get("prior_ocr", True):
        has_prior = any(f.endswith((".docx", ".doc")) and "遮掩问题" in f for f in os.listdir(base))
        if has_prior:
            try:
                run("prior_college.py", base)
            except subprocess.CalledProcessError:
                print("上一轮问题 OCR 复核失败，已跳过。")
    run("generate_report_college.py", base)
    out = os.path.join(base, CFG.get("paths", {}).get("output_dir_name", "_遮眼检查报告"))
    print(f"\n完成：{out}")
    try:
        os.startfile(out)
    except Exception:
        pass

if __name__ == "__main__":
    main()
