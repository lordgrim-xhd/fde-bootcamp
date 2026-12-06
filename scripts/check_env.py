"""check_env.py —— 启动前自检

检查项：
    1. Python 版本
    2. 依赖是否装齐
    3. .env 是否存在、两个 key 是否配好
    4. 知识库目录是否有文档
    5. 8000 端口是否被占用

全部通过才启动。任何一项失败，给出明确的修复指令。

用法：python scripts/check_env.py
退出码：0 = 通过，1 = 有问题
"""

import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_PKGS = ["openai", "dotenv", "fastapi", "uvicorn", "pydantic", "docx"]
REQUIRED_KEYS = ["DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY"]
PORT = 8000

ok_all = True


def line(msg=""):
    print(msg)


def item(passed, title, fix=""):
    global ok_all
    mark = "OK  " if passed else "FAIL"
    print(f"  [{mark}] {title}")
    if not passed:
        ok_all = False
        if fix:
            for f in fix.strip().split("\n"):
                print(f"         → {f.strip()}")


print("=" * 60)
print("环境自检")
print("=" * 60)
line()

# ---------- 1. Python 版本 ----------
line("① Python")
major, minor = sys.version_info[:2]
ver_ok = (major, minor) >= (3, 10)
item(ver_ok, f"Python {major}.{minor}（要求 3.10+）",
     "安装 Python 3.10 或更高版本")
line()

# ---------- 2. 依赖 ----------
line("② 依赖包")
missing = []
for pkg in REQUIRED_PKGS:
    try:
        __import__(pkg)
        item(True, pkg)
    except ImportError:
        item(False, pkg)
        missing.append(pkg)
if missing:
    line()
    line("  修复：pip install -r requirements.txt")
line()

# ---------- 3. .env ----------
line("③ 密钥配置")
env_file = ROOT / ".env"
if env_file.exists():
    item(True, ".env 文件存在")
else:
    item(False, ".env 文件缺失",
         "复制模板：copy .env.example .env（Linux/Mac: cp .env.example .env）\n"
         "然后填入两个 key")

if env_file.exists():
    # 手动解析，避免依赖 dotenv 是否装好
    values = {}
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        k, v = raw.split("=", 1)
        values[k.strip()] = v.strip()

    for key in REQUIRED_KEYS:
        val = values.get(key, "")
        if not val:
            item(False, f"{key} 未填写", f"在 .env 里加一行：{key}=你的key")
        elif val in ("your_key_here", "sk-xxx", "xxx"):
            item(False, f"{key} 还是占位符", "换成真实的 key")
        else:
            item(True, f"{key} 已配置（长度 {len(val)}）")

    # AUTH_SECRET 缺失不阻断（会自动生成临时密钥），但重启后令牌失效
    auth_secret = values.get("AUTH_SECRET", "")
    if auth_secret and auth_secret != "replace_with_a_random_64_hex_string":
        item(True, "AUTH_SECRET 已配置（重启后登录状态保持）")
    else:
        print("  [WARN] AUTH_SECRET 未配置 —— 每次重启都会生成新密钥，用户需重新登录")
        print("         → 生成方法：python -c \"import secrets; print(secrets.token_hex(32))\"")
line()

# ---------- 4. 知识库 ----------
line("④ 知识库")
docs_dir = ROOT / "docs"
if not docs_dir.exists():
    item(False, "docs/ 目录不存在", "确认项目完整，或重新 clone")
else:
    exts = {".md", ".txt", ".docx"}
    files = [p for p in docs_dir.rglob("*") if p.is_file() and p.suffix.lower() in exts]
    if files:
        depts = {}
        for p in files:
            depts[p.parent.name] = depts.get(p.parent.name, 0) + 1
        detail = "，".join(f"{k} {v} 份" for k, v in sorted(depts.items()))
        item(True, f"{len(files)} 份文档（{detail}）")
    else:
        item(False, "docs/ 下没有可解析的文档", "放入 .md / .txt / .docx 文件")
line()

# ---------- 5. 端口 ----------
line("⑤ 端口")
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.settimeout(0.5)
in_use = sock.connect_ex(("127.0.0.1", PORT)) == 0
sock.close()

if in_use:
    item(False, f"端口 {PORT} 已被占用",
         f"查占用进程：netstat -ano | findstr :{PORT}\n"
         f"杀掉它：taskkill /PID <PID> /F\n"
         f"（Linux/Mac: lsof -i :{PORT} 然后 kill <PID>）")
else:
    item(True, f"端口 {PORT} 空闲")
line()

# ---------- 汇总 ----------
print("=" * 60)
if ok_all:
    print("全部通过，可以启动。")
    print("=" * 60)
    sys.exit(0)
else:
    print("有问题，请按上面的提示修复后重试。")
    print("=" * 60)
    sys.exit(1)
