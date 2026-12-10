"""sweep_threshold.py —— 扫描拒答阈值，看每种取值的代价

只跑检索，不调生成模型、不调裁判，所以很快（约 1 分钟）。

输出一张表：每个阈值下
    误拒     = 本来能答，却被挡掉了（越少越好）
    正确拦截 = 本来答不了，被挡住了（越多越好）
    漏拒     = 本来答不了，却放过去了（会浪费一次生成，还可能编造）

用法：python eval/sweep_threshold.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv()

from rag_core import embed, load_corpus, two_stage_retrieve

with open(ROOT / "eval" / "eval_set.json", encoding="utf-8") as f:
    cases = json.load(f)

corpus = load_corpus(ROOT / "docs")
chunks = [c["text"] for c in corpus]
years = [c["year"] for c in corpus]

print(f"语料 {len(chunks)} 块，评测集 {len(cases)} 题")
print("正在向量化...")
vectors = embed(chunks)

print("正在计算每题的精排分（不调生成模型，所以快）...")
rows = []
for c in cases:
    r = two_stage_retrieve(
        c["question"], chunks, vectors,
        alpha=0.5, use_rewrite=True, years=years, top_k=8,
    )
    rows.append({
        "id": c["id"],
        "answerable": c["answerable"],
        "score": r["rerank_score"],
    })

n_answerable = sum(1 for r in rows if r["answerable"])
n_unanswerable = len(rows) - n_answerable

print(f"  可答 {n_answerable} 题，不可答 {n_unanswerable} 题")
print()

# ---------- 先看分数分布 ----------
print("=" * 66)
print("分数分布（这是定阈值的依据）")
print("=" * 66)

ans = sorted(r["score"] for r in rows if r["answerable"])
una = sorted(r["score"] for r in rows if not r["answerable"])

print(f"  可答题 {n_answerable} 道：最低 {ans[0]:.3f}　中位 {ans[len(ans)//2]:.3f}　最高 {ans[-1]:.3f}")
print(f"  不可答 {n_unanswerable} 道：最低 {una[0]:.3f}　中位 {una[len(una)//2]:.3f}　最高 {una[-1]:.3f}")
print()
print(f"  可答题里最低的 5 个：{[f'{x:.3f}' for x in ans[:5]]}")
print(f"  不可答题里最高的 5 个：{[f'{x:.3f}' for x in una[-5:]]}")
print()

# ---------- 扫描 ----------
print("=" * 66)
print("阈值扫描")
print("=" * 66)
print(f"  {'阈值':>5} | {'误拒':>8} | {'正确拦截':>10} | {'漏拒':>6} | 说明")
print("  " + "-" * 62)

best = None
for t in [0.30, 0.40, 0.45, 0.50, 0.55, 0.60, 0.70, 0.80, 0.90]:
    false_refuse = [r for r in rows if r["answerable"] and r["score"] < t]
    correct_block = [r for r in rows if not r["answerable"] and r["score"] < t]
    missed = [r for r in rows if not r["answerable"] and r["score"] >= t]

    note = ""
    if not false_refuse:
        note = "无错杀" + ("　+ 拦住全部不可答" if not missed else "")
    if false_refuse:
        note = f"错杀题号 {[r['id'] for r in false_refuse]}"

    print(f"  {t:>5.2f} | {len(false_refuse):>8} | {len(correct_block):>10} | "
          f"{len(missed):>6} | {note}")

    # 打分：误拒权重最高（错杀会直接损失可用性）
    cost = len(false_refuse) * 3 + len(missed)
    if best is None or cost < best[0]:
        best = (cost, t, len(false_refuse), len(missed))

print()
print("=" * 66)
print(f"按「误拒 3 倍权重 + 漏拒 1 倍」计算，推荐阈值：{best[1]:.2f}")
print(f"  该阈值下：误拒 {best[2]} 题，漏拒 {best[3]} 题")
print("=" * 66)
print()
print("说明：权重是我定的。如果你的场景更怕误拒（比如内部工具，宁可答不上也别答错），")
print("      就加大误拒权重；如果更怕漏答（比如客服，宁可多试一次也别让客户等），")
print("      就减小误拒权重。")
