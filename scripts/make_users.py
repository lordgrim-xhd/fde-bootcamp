"""make_users.py —— 生成演示账号

生成 users.json，里面存的是【密码哈希】，不是明文。

演示密码统一为 demo1234——真实环境必须换成强密码，并用单独的密钥管理。

用法：python scripts/make_users.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from auth import hash_password

DEMO_PASSWORD = "demo1234"

USERS = {
    "employee": {"role": "employee", "name": "张三（普通员工）"},
    "hr":       {"role": "hr",       "name": "李四（HR）"},
    "finance":  {"role": "finance",  "name": "王五（财务）"},
    "it":       {"role": "it",       "name": "赵六（IT）"},
    "admin":    {"role": "admin",    "name": "钱七（管理员）"},
}

out = {}
for username, info in USERS.items():
    out[username] = {
        "password": hash_password(DEMO_PASSWORD),
        "role": info["role"],
        "name": info["name"],
    }

path = ROOT / "users.json"
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

print(f"已生成 {path}")
print()
print("演示账号（密码统一为 " + DEMO_PASSWORD + "）：")
print()
print(f"  {'用户名':10s} {'角色':10s} 说明")
print("  " + "-" * 46)
for username, info in USERS.items():
    print(f"  {username:10s} {info['role']:10s} {info['name']}")
print()
print("users.json 里存的是 PBKDF2 哈希，不含明文密码。")
