"""app.py —— RAG 的网页版（支持流式输出）

启动：
    python app.py
浏览器：
    http://127.0.0.1:8000

接口：
    GET  /            页面
    POST /ask         普通接口，一次性返回 JSON
    POST /ask_stream  流式接口，逐行返回 NDJSON（前端用这个）
"""

import json
import time

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from rag_core import (
    embed,
    generate_answer,
    generate_answer_stream,
    load_corpus,
    two_stage_retrieve,
)

app = FastAPI(title="企业制度问答")

# ============================================================
# 启动时加载一次语料和向量
# ============================================================
print("正在加载语料并向量化...")
CORPUS = load_corpus("docs")
CHUNKS = [item["text"] for item in CORPUS]
YEARS = [item["year"] for item in CORPUS]
VECTORS = embed(CHUNKS)
print(f"就绪：{len(set(i['source'] for i in CORPUS))} 份文档，{len(CHUNKS)} 块")


class AskRequest(BaseModel):
    question: str


RERANK_THRESHOLD = 0.5          # 低于这个分，直接拒答，不调生成模型
REFUSAL = "资料中没有相关信息。"


def do_retrieve(question):
    return two_stage_retrieve(
        question, CHUNKS, VECTORS,
        alpha=0.5, use_rewrite=True, years=YEARS, top_k=8,
    )


# ============================================================
# 普通接口（给脚本 / 评测用）
# ============================================================
@app.post("/ask")
def ask(req: AskRequest):
    t0 = time.time()
    hit = do_retrieve(req.question)
    idx = hit["index"]

    # 置信度门控：精排分太低，直接拒答，不调生成模型
    gated = hit["rerank_score"] < RERANK_THRESHOLD
    answer = REFUSAL if gated else generate_answer(req.question, hit["chunk"])

    return {
        "answer": answer,
        "sources": [{
            "file": CORPUS[idx]["source"],
            "chapter": CORPUS[idx]["title"],
            "rerank_score": round(hit["rerank_score"], 3),
        }],
        "gated": gated,
        "elapsed": round(time.time() - t0, 2),
    }


# ============================================================
# 流式接口（前端用）
# ============================================================
def stream_events(question):
    """逐行 yield JSON（NDJSON），前端按行解析。"""
    hit = do_retrieve(question)
    idx = hit["index"]
    gated = hit["rerank_score"] < RERANK_THRESHOLD

    # 第一行：出处信息，前端拿到就能先显示
    meta = {
        "type": "meta",
        "file": CORPUS[idx]["source"],
        "chapter": CORPUS[idx]["title"],
        "score": round(hit["rerank_score"], 3),
        "switched": hit.get("switched_by_version", False),
        "gated": gated,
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
def ask_stream(req: AskRequest):
    return StreamingResponse(
        stream_events(req.question),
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

  <div class="card">
    <textarea id="q" placeholder="例如：我干了六年，一年能休几天年假？"></textarea>
    <button id="btn" onclick="ask()">提问</button>
    <div class="examples">
      试试：
      <span onclick="fill('我下个月结婚能休几天假？')">婚假</span>
      <span onclick="fill('出差住宿一晚最多报多少钱？')">住宿标准</span>
      <span onclick="fill('加班攒的假没休完会怎么样？')">调休</span>
      <span onclick="fill('公司有健身房吗？')">不该答的问题</span>
    </div>
  </div>

  <div class="card hidden" id="result">
    <div class="answer" id="answer"></div>
    <div class="meta" id="meta"></div>
  </div>
</div>

<script>
function fill(t) { document.getElementById('q').value = t; }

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
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: q})
    });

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
                           '（相关性 ' + ev.score + '）';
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
