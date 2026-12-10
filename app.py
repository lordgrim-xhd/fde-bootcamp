"""app.py —— RAG 的网页版（流式输出 + 登录认证）

启动：
    python app.py
浏览器：
    http://127.0.0.1:8000

接口：
    GET  /            页面（未登录只显示登录框）
    POST /login       登录，返回令牌
    POST /ask         普通接口，一次性返回 JSON（需令牌）
    POST /ask_stream  流式接口，逐行返回 NDJSON（需令牌）

安全说明：
    角色由【服务端】从令牌中解析，请求体里带的 role 一律忽略。
    前端改 role 不再有任何作用。
"""

import json
import time

import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from auth import check_credentials, issue_token, load_users, verify_token
from index_store import VectorIndex
from rag_core import (
    ROLE_ACCESS,
    allowed_indices,
    generate_answer,
    generate_answer_stream,
    two_stage_retrieve,
)

app = FastAPI(title="企业制度问答")

# ============================================================
# 索引：持久化在 SQLite 里，启动时只处理「新增/改动」的文件
# ============================================================
print("正在同步向量索引...")
INDEX = VectorIndex(db_path="index.db", docs_folder="docs")
SYNC_RESULT = INDEX.sync()
CORPUS, VECTORS = INDEX.load_all()
CHUNKS = [item["text"] for item in CORPUS]
YEARS = [item["year"] for item in CORPUS]

# 预先算好每个角色的可见块集合，避免每次请求重复算
ROLE_INDICES = {role: allowed_indices(CORPUS, role) for role in ROLE_ACCESS}

USERS = load_users("users.json")

print(f"就绪：{len(set(i['source'] for i in CORPUS))} 份文档，{len(CHUNKS)} 块")
print(f"   本次同步：新增 {len(SYNC_RESULT['added'])} / 改动 {len(SYNC_RESULT['updated'])}"
      f" / 跳过 {len(SYNC_RESULT['unchanged'])}")
for role, idxs in ROLE_INDICES.items():
    print(f"   {role:9s} 可见 {len(idxs):2d} 块")
print(f"   账号 {len(USERS)} 个")


def reload_index() -> dict:
    """重新同步索引并替换内存里的语料/向量。返回同步统计。"""
    global CORPUS, CHUNKS, YEARS, VECTORS, ROLE_INDICES

    result = INDEX.sync()
    CORPUS, VECTORS = INDEX.load_all()
    CHUNKS = [item["text"] for item in CORPUS]
    YEARS = [item["year"] for item in CORPUS]
    ROLE_INDICES = {role: allowed_indices(CORPUS, role) for role in ROLE_ACCESS}

    result["chunks"] = len(CHUNKS)
    return result


class LoginRequest(BaseModel):
    username: str
    password: str


class AskRequest(BaseModel):
    question: str
    # 注意：这里【没有】role 字段。角色来自令牌，前端改不了。


RERANK_THRESHOLD = 0.75          # 低于这个分，直接拒答，不调生成模型
REFUSAL = "资料中没有相关信息。"

# 启动时打印关键配置。
# 用途：改了代码但忘了重启时，日志里打的是旧值，一眼就能发现。
print(f"   拒答阈值：{RERANK_THRESHOLD}")


# ============================================================
# 认证
# ============================================================
@app.post("/login")
def login(req: LoginRequest):
    user = check_credentials(USERS, req.username, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token = issue_token(req.username, user["role"])
    return {
        "token": token,
        "role": user["role"],
        "name": user["name"],
    }


def current_user(authorization: str | None) -> dict:
    """从 Authorization 头解析当前用户。失败抛 401。"""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")
    payload = verify_token(authorization[len("Bearer "):])
    if not payload:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return payload


@app.post("/reindex")
def reindex(authorization: str | None = Header(default=None)):
    """重新同步知识库。只有 admin 能调。

    往 docs/ 里加文件后调用这个接口即可生效，不用重启服务。
    """
    user = current_user(authorization)
    if user["r"] != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")

    result = reload_index()
    return {
        "added": result["added"],
        "updated": result["updated"],
        "removed": result["removed"],
        "unchanged": len(result["unchanged"]),
        "chunks": result["chunks"],
    }
@app.get("/stats")
def index_stats(authorization: str | None = Header(default=None)):
    user = current_user(authorization)      # 第 1 行：校验登录，不是合法用户会抛 401
    return INDEX.stats()                    # 第 2 行：直接返回统计字典

def do_retrieve(question, role):
    return two_stage_retrieve(
        question, CHUNKS, VECTORS,
        alpha=0.5, use_rewrite=True, years=YEARS, top_k=8,
        allowed=ROLE_INDICES.get(role, set()),
    )


# ============================================================
# 普通接口（给脚本 / 评测用）
# ============================================================
@app.post("/ask")
def ask(req: AskRequest, authorization: str | None = Header(default=None)):
    user = current_user(authorization)      # 401 会在这里抛出
    role = user["r"]                        # 角色来自令牌，不用请求体

    t0 = time.time()
    hit = do_retrieve(req.question, role)

    # 没有任何可见文档（或精排分太低）→ 拒答
    if hit["index"] is None:
        return {
            "answer": REFUSAL,
            "sources": [],
            "gated": True,
            "role": role,
            "elapsed": round(time.time() - t0, 2),
        }

    idx = hit["index"]
    gated = hit["rerank_score"] < RERANK_THRESHOLD
    answer = REFUSAL if gated else generate_answer(req.question, hit["chunk"])

    return {
        "answer": answer,
        "sources": [{
            "file": CORPUS[idx]["source"],
            "chapter": CORPUS[idx]["title"],
            "dept": CORPUS[idx]["dept"],
            "rerank_score": round(hit["rerank_score"], 3),
        }],
        "gated": gated,
        "role": role,                       # 服务端实际采用的角色（回显，便于排查）
        "elapsed": round(time.time() - t0, 2),
    }


# ============================================================
# 流式接口（前端用）
# ============================================================
def stream_events(question, role):
    """逐行 yield JSON（NDJSON），前端按行解析。"""
    hit = do_retrieve(question, role)

    # 一个块都看不到：直接拒答，不调任何模型
    if hit["index"] is None:
        yield json.dumps({
            "type": "meta", "file": "", "chapter": "",
            "score": 0.0, "switched": False, "gated": True,
            "reason": "no_visible_docs", "role": role,
        }, ensure_ascii=False) + "\n"
        yield json.dumps({"type": "delta", "text": REFUSAL}, ensure_ascii=False) + "\n"
        yield json.dumps({"type": "done", "elapsed": 0.0}, ensure_ascii=False) + "\n"
        return

    idx = hit["index"]
    gated = hit["rerank_score"] < RERANK_THRESHOLD

    # 第一行：出处信息，前端拿到就能先显示
    meta = {
        "type": "meta",
        "file": CORPUS[idx]["source"],
        "chapter": CORPUS[idx]["title"],
        "dept": CORPUS[idx]["dept"],
        "score": round(hit["rerank_score"], 3),
        "switched": hit.get("switched_by_version", False),
        "gated": gated,
        "role": role,
    }
    yield json.dumps(meta, ensure_ascii=False) + "\n"

    t0 = time.time()
    if gated:
        yield json.dumps({"type": "delta", "text": REFUSAL}, ensure_ascii=False) + "\n"
    else:
        for delta in generate_answer_stream(question, hit["chunk"]):
            yield json.dumps({"type": "delta", "text": delta}, ensure_ascii=False) + "\n"

    yield json.dumps(
        {"type": "done", "elapsed": round(time.time() - t0, 2)},
        ensure_ascii=False,
    ) + "\n"


@app.post("/ask_stream")
def ask_stream(req: AskRequest, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    role = user["r"]
    return StreamingResponse(
        stream_events(req.question, role),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no"},   # 让 Nginx 不要缓冲
    )


HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>企业制度问答</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 40px 20px;
    font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
    background: #f5f6f8; color: #1a1a1a;
  }
  .wrap { max-width: 760px; margin: 0 auto; }
  h1 { font-size: 22px; margin: 0 0 6px; }
  .sub { color: #6b7280; font-size: 14px; margin-bottom: 24px; }
  .card {
    background: #fff; border-radius: 12px; padding: 20px;
    box-shadow: 0 1px 3px rgba(0,0,0,.08); margin-bottom: 16px;
  }
  textarea {
    width: 100%; padding: 12px; font-size: 15px; font-family: inherit;
    border: 1px solid #d1d5db; border-radius: 8px; resize: vertical;
    min-height: 72px; outline: none;
  }
  textarea:focus { border-color: #2563eb; }
  button {
    margin-top: 12px; padding: 10px 22px; font-size: 15px;
    background: #2563eb; color: #fff; border: 0; border-radius: 8px;
    cursor: pointer;
  }
  button:disabled { background: #9ca3af; cursor: default; }
  .rolebar { margin-bottom: 12px; font-size: 14px; color: #374151; }
  .rolebar select {
    padding: 6px 10px; font-size: 14px; border: 1px solid #d1d5db;
    border-radius: 6px; background: #fff; cursor: pointer;
  }
  .loginrow { display: flex; gap: 10px; }
  .loginrow input {
    flex: 1; padding: 10px 12px; font-size: 15px; font-family: inherit;
    border: 1px solid #d1d5db; border-radius: 8px; outline: none;
  }
  .loginrow input:focus { border-color: #2563eb; }
  .userbar {
    margin-bottom: 12px; font-size: 14px; color: #374151;
    display: flex; justify-content: space-between; align-items: center;
  }
  .userbar a { color: #6b7280; font-size: 13px; text-decoration: none; }
  .userbar a:hover { color: #2563eb; text-decoration: underline; }
  .errbox { margin-top: 10px; font-size: 13px; color: #b91c1c; min-height: 18px; }
  .examples { margin-top: 14px; font-size: 13px; color: #6b7280; }
  .examples span {
    display: inline-block; margin: 4px 6px 0 0; padding: 4px 10px;
    background: #eef2ff; color: #3730a3; border-radius: 20px; cursor: pointer;
  }
  .answer { white-space: pre-wrap; line-height: 1.7; font-size: 15px; min-height: 24px; }
  .cursor { display: inline-block; width: 8px; height: 16px; background: #2563eb;
            vertical-align: middle; animation: blink 1s steps(2) infinite; }
  @keyframes blink { 50% { opacity: 0; } }
  .meta { margin-top: 16px; padding-top: 14px; border-top: 1px solid #eee;
          font-size: 13px; color: #6b7280; }
  .meta b { color: #374151; }
  .hidden { display: none; }
  .err { color: #b91c1c; }
</style>
</head>
<body>
<div class="wrap">
  <h1>企业制度问答</h1>
  <div class="sub">基于 10 份公司制度文档（Markdown + Word），答案均标注出处</div>

  <div class="card" id="logincard">
    <div class="rolebar">请登录。演示账号密码统一为 <b>demo1234</b></div>
    <div class="loginrow">
      <input id="u" placeholder="用户名（employee / hr / finance / it / admin）" autocomplete="username">
      <input id="p" type="password" placeholder="密码" autocomplete="current-password"
             onkeydown="if(event.key==='Enter') doLogin()">
    </div>
    <button id="loginbtn" onclick="doLogin()">登录</button>
    <div class="errbox" id="loginerr"></div>
  </div>

  <div class="card hidden" id="maincard">
    <div class="userbar">
      当前身份：<b id="who"></b>
      <a href="#" onclick="doLogout(); return false;">退出登录</a>
    </div>
    <textarea id="q" placeholder="例如：我干了六年，一年能休几天年假？"></textarea>
    <button id="btn" onclick="ask()">提问</button>
    <div class="examples">
      试试：
      <span onclick="fill('我下个月结婚能休几天假？')">婚假</span>
      <span onclick="fill('出差住宿一晚最多报多少钱？')">住宿标准</span>
      <span onclick="fill('加班攒的假没休完会怎么样？')">调休</span>
      <span onclick="fill('公积金缴存比例是多少？')">公积金（只有 HR 能看）</span>
      <span onclick="fill('公司有健身房吗？')">不该答的问题</span>
    </div>
  </div>

  <div class="card hidden" id="result">
    <div class="answer" id="answer"></div>
    <div class="meta" id="meta"></div>
  </div>
</div>

<script>
let TOKEN = '';
let WHO = '';

function fill(t) { document.getElementById('q').value = t; }

async function doLogin() {
  const btn = document.getElementById('loginbtn');
  const err = document.getElementById('loginerr');
  err.textContent = '';
  btn.disabled = true;
  btn.textContent = '登录中...';

  try {
    const resp = await fetch('/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        username: document.getElementById('u').value.trim(),
        password: document.getElementById('p').value
      })
    });
    const data = await resp.json();

    if (!resp.ok) {
      err.textContent = data.detail || '登录失败';
      return;
    }

    TOKEN = data.token;
    WHO = data.name;
    document.getElementById('who').textContent = WHO;
    document.getElementById('logincard').classList.add('hidden');
    document.getElementById('maincard').classList.remove('hidden');
  } catch (e) {
    err.textContent = '网络错误：' + e;
  } finally {
    btn.disabled = false;
    btn.textContent = '登录';
  }
}

function doLogout() {
  TOKEN = '';
  WHO = '';
  document.getElementById('result').classList.add('hidden');
  document.getElementById('maincard').classList.add('hidden');
  document.getElementById('logincard').classList.remove('hidden');
  document.getElementById('p').value = '';
}

async function ask() {
  const q = document.getElementById('q').value.trim();
  if (!q) return;

  const btn = document.getElementById('btn');
  const box = document.getElementById('result');
  const ans = document.getElementById('answer');
  const meta = document.getElementById('meta');

  btn.disabled = true;
  btn.textContent = '生成中...';
  box.classList.remove('hidden');
  ans.classList.remove('err');
  ans.textContent = '';
  meta.textContent = '';

  let text = '';

  try {
    const resp = await fetch('/ask_stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + TOKEN
      },
      body: JSON.stringify({question: q})
    });

    if (resp.status === 401) {
      doLogout();
      document.getElementById('loginerr').textContent = '登录已失效，请重新登录。';
      return;
    }
    if (!resp.ok) {
      ans.textContent = '服务返回错误：' + resp.status;
      ans.classList.add('err');
      return;
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buf = '';

    while (true) {
      const {done, value} = await reader.read();
      if (done) break;

      buf += decoder.decode(value, {stream: true});
      const lines = buf.split('\\n');
      buf = lines.pop();                 // 最后一行可能不完整，留到下一轮

      for (const line of lines) {
        if (!line.trim()) continue;
        const ev = JSON.parse(line);

        if (ev.type === 'meta') {
          meta.innerHTML = '出处：<b>' + ev.file + '</b> · ' + ev.chapter +
                           '（部门 ' + ev.dept + '，相关性 ' + ev.score + '）';
          if (ev.switched) {
            meta.innerHTML += ' <span style="color:#2563eb">[已按版本规则切换]</span>';
          }
          if (ev.gated) {
            meta.innerHTML += ' <span style="color:#b45309">[相关性不足，直接拒答]</span>';
          }
        } else if (ev.type === 'delta') {
          text += ev.text;
          ans.textContent = text;
        } else if (ev.type === 'done') {
          meta.innerHTML += ' &nbsp;|&nbsp; 耗时：' + ev.elapsed + 's';
        }
      }
    }
  } catch (e) {
    ans.textContent = '出错了：' + e;
    ans.classList.add('err');
  } finally {
    btn.disabled = false;
    btn.textContent = '提问';
  }
}
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index():
    return HTML_PAGE


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
