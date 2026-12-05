#!/usr/bin/env bash
# start.sh —— Linux / macOS 一键启动
#
# 用法：
#   chmod +x start.sh
#   ./start.sh

set -e

cd "$(dirname "$0")"
export PYTHONIOENCODING=utf-8

echo ""
echo "企业制度问答 —— 启动"
echo ""

# ---------- 找 Python ----------
PYTHON=""
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        PYTHON="$cand"
        break
    fi
done

if [ -z "$PYTHON" ]; then
    echo "[FAIL] 找不到 Python"
    echo "       请安装 Python 3.10+（Ubuntu: sudo apt install python3 python3-pip）"
    exit 1
fi
echo "Python: $("$PYTHON" --version 2>&1)"

# ---------- 环境自检 ----------
if ! "$PYTHON" scripts/check_env.py; then
    echo ""
    echo "自检未通过，已中止启动。"
    exit 1
fi

# ---------- 启动 ----------
echo ""
echo "正在启动服务..."
echo "启动后打开浏览器访问： http://127.0.0.1:8000"
echo "按 Ctrl+C 停止"
echo ""

exec "$PYTHON" app.py
