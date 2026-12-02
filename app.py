"""app.py —— RAG 的网页版

启动：
    python app.py
然后浏览器打开 http://127.0.0.1:8000

接口：
    GET  /        → 页面
    POST /ask     → {"question": "..."} → {"answer": ..., "sources": [...]}
"""

import time

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from rag_core import embed, generate_answer, hybrid_retrieve, load_corpus

app = FastAPI(title="企业制度问答")

# ============================================================
# 启动时加载一次语料和向量（不要每次请求都重算）
# ============================================================
print("正在加载语料并向量化...")
CORPUS = load_corpus("docs")
CHUNKS = [item["text"] for item in CORPUS]
YEARS = [item["year"] for item in CORPUS]
VECTORS = embed(CHUNKS)
print(f"就绪：{len(set(i['source'] for i in CORPUS))} 份文档，{len(CHUNKS)} 块")


class AskRequest(BaseModel):
    question: str


class Source(BaseModel):
    file: str
    chapter: str
    score: float


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]
    elapsed: float


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    t0 = time.time()

    hit = hybrid_retrieve(
        req.question, CHUNKS, VECTORS,
        alpha=0.5, use_rewrite=True,
        years=YEARS, version_tolerance=0.05,
    )
    answer = generate_answer(req.question, hit["chunk"])

    idx = hit["index"]
    source = Source(
        file=CORPUS[idx]["source"],
        chapter=CORPUS[idx]["title"],
        score=round(hit["combined"], 3),
    )

    return AskResponse(
        answer=answer,
        sources=[source],
        elapsed=round(time.time() - t0, 2),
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
  .answer { white-space: pre-wrap; line-height: 1.7; font-size: 15px; }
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
  <div class="sub">基于 8 份公司制度文档，答案均标注出处</div>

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
  btn.textContent = '思考中...';
  box.classList.remove('hidden');
  ans.textContent = '正在检索并生成...';
  ans.classList.remove('err');
  meta.textContent = '';

  try {
    const resp = await fetch('/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: q})
    });
    const data = await resp.json();

    ans.textContent = data.answer;
    const s = data.sources[0];
    meta.innerHTML = '出处：<b>' + s.file + '</b> · ' + s.chapter +
                     '<br>检索相似度：' + s.score +
                     ' &nbsp;|&nbsp; 耗时：' + data.elapsed + 's';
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
