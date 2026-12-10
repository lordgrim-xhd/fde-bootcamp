from rag_core import load_corpus, embed, retrieve_topk

corpus = load_corpus("docs")
chunks = [item["text"] for item in corpus]
vectors = embed(chunks)

candidates, query = retrieve_topk(
    "加班攒的假没休完会怎么样？",
    chunks, vectors,
    use_rewrite=True, top_k=5,
    debug=True,                    # ← 打开开关
)

print()
print("用于检索的问题：", query)
print("候选数：", len(candidates))