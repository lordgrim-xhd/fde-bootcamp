"""auth.py —— 最小认证：密码哈希 + 签名令牌

设计目标（够用，不引入额外依赖）：
    1. 密码不存明文，用 PBKDF2 + 随机盐
    2. 登录成功后签发一个带签名的令牌，内含用户名和角色
    3. 服务端验签取角色，【不再相信前端传的 role】

令牌格式（自己实现的最小 JWT）：
    base64url(payload_json) + "." + base64url(hmac_sha256(payload_b64))

为什么不直接把角色放请求体：
    请求体是用户能改的。把 role 放进去，等于让用户自己宣布"我是管理员"。
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from dotenv import load_dotenv

# 必须在本文件读环境变量之前加载 .env。
# 原因：app.py 先 import auth、后 import rag_core，而 load_dotenv() 原本只在
# rag_core 里调用。于是 auth 读 AUTH_SECRET 时 .env 还没加载，只能读到空值，
# 结果每次重启都生成新密钥 —— 用户每次都要重新登录，而且不报错。
load_dotenv()

# 签名密钥：优先从环境变量读，没有就随机生成（重启后旧令牌全部失效）
SECRET = os.environ.get("AUTH_SECRET", "")
if not SECRET:
    SECRET = secrets.token_hex(32)
    print("[auth] 警告：未设置 AUTH_SECRET，已生成临时密钥，重启后令牌失效")

SECRET_BYTES = SECRET.encode("utf-8")

TOKEN_TTL = 8 * 3600          # 令牌有效期：8 小时
PBKDF2_ROUNDS = 200_000       # 迭代次数，越大越慢越安全


# ============================================================
# 密码
# ============================================================
def hash_password(password: str, salt: str | None = None) -> str:
    """返回 "pbkdf2_sha256$轮数$盐$哈希" 格式的字符串。"""
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验密码。用 hmac.compare_digest 比较，避免时序攻击。"""
    try:
        algo, rounds, salt, expected = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds))
        return hmac.compare_digest(dk.hex(), expected)
    except (ValueError, AttributeError):
        return False


# ============================================================
# 用户表
# ============================================================
def load_users(path="users.json"):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def check_credentials(users, username: str, password: str):
    """校验账号密码，成功返回用户字典，失败返回 None。"""
    user = users.get(username)
    if not user:
        # 即使用户不存在也跑一次哈希，避免通过响应时间判断用户是否存在
        verify_password(password, hash_password("dummy"))
        return None
    if not verify_password(password, user["password"]):
        return None
    return user


# ============================================================
# 令牌
# ============================================================
def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def issue_token(username: str, role: str) -> str:
    payload = {
        "u": username,
        "r": role,
        "exp": int(time.time()) + TOKEN_TTL,
    }
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body_b64 = _b64e(body)
    sig = hmac.new(SECRET_BYTES, body_b64.encode(), hashlib.sha256).digest()
    return f"{body_b64}.{_b64e(sig)}"


def verify_token(token: str):
    """校验令牌。成功返回 payload 字典，失败返回 None。"""
    if not token or "." not in token:
        return None
    body_b64, sig_b64 = token.rsplit(".", 1)

    expected = hmac.new(SECRET_BYTES, body_b64.encode(), hashlib.sha256).digest()
    try:
        actual = _b64d(sig_b64)
    except Exception:
        return None

    # 签名比对必须用 compare_digest（普通 == 会泄露前缀匹配长度）
    if not hmac.compare_digest(expected, actual):
        return None

    try:
        payload = json.loads(_b64d(body_b64))
    except Exception:
        return None

    if payload.get("exp", 0) < time.time():
        return None                       # 过期

    return payload
