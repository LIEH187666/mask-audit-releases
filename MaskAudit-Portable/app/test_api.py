import json, os, sys, time, urllib.parse, urllib.request
BASE = "http://127.0.0.1:8765"
def post(path, obj):
    r = urllib.request.Request(BASE+path, data=json.dumps(obj).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(r, timeout=30) as resp:
        return json.loads(resp.read().decode())
def get(path):
    with urllib.request.urlopen(BASE+path, timeout=30) as resp:
        return json.loads(resp.read().decode())
post("/api/accept", {})
if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
    print("run:", post("/api/run", {"mode": "folder", "path": sys.argv[1]}))
elif len(sys.argv) > 1 and os.path.splitext(sys.argv[1])[1].lower() in (".pdf", ".docx", ".pptx", ".xlsx", ".zip", ".7z", ".rar"):
    src = sys.argv[1]
    mode = "zip" if src.lower().endswith((".zip", ".7z", ".rar")) else "file"
    q = urllib.parse.quote(os.path.basename(src))
    req = urllib.request.Request(BASE + "/api/upload?name=" + q, data=open(src, "rb").read(), method="POST")
    with urllib.request.urlopen(req, timeout=600) as resp:
        up = json.loads(resp.read().decode())
    print("upload:", up)
    print("run:", post("/api/run", {"mode": mode, "path": up["path"]}))
else:
    print("用法: python test_api.py <资料文件夹或文件>")
    sys.exit(2)
last = None
for i in range(240):
    s = get("/api/state")["job"]
    if s["status"] != last:
        print("status:", s["status"], s["progress"], "%")
        last = s["status"]
    if s["status"] in ("done","error","cancelled"):
        break
    time.sleep(2)
s = get("/api/state")["job"]
print("final:", s["status"], s["progress"], s["report_dir"])
if s.get("result"):
    print("summary:", s["result"]["summary"], "files:", len(s["result"]["files"]))
print("errors:", s.get("errors", [])[:5])
print("log tail:", (s.get("log") or [])[-3:])
