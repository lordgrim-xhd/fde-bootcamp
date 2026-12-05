"""定长切分演示：看切点在哪，以及 overlap 的作用。"""


def split_text(text, size=300, overlap=50):
    """把长文本切成 size 字一块，相邻块重叠 overlap 字。"""
    chunks = []
    start = 0

    while start < len(text):
        chunk = text[start:start + size]
        chunks.append(chunk)
        start += size - overlap        # ← 关键：步长是 size - overlap

    return chunks


if __name__ == "__main__":
    with open("handbook.txt", "r", encoding="utf-8") as f:
        text = f.read()

    print(f"原文长度：{len(text)} 字\n")

    for size, overlap in [(300, 0), (300, 50), (500, 80)]:
        chunks = split_text(text, size, overlap)
        print(f"=== size={size}, overlap={overlap} → {len(chunks)} 块 ===")
        for i, c in enumerate(chunks, 1):
            print(f"  块{i} 长度={len(c):3d}  开头: {c[:15]}...  结尾: ...{c[-15:]}")
        print()