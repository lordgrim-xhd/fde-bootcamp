import re

text = """第一章 考勤制度
上班时间九点。

第二章 请假制度
年假五天。

第三章 报销制度
报销五个工作日到账。"""

print("=" * 60)
print("原文（repr 显示换行）")
print("=" * 60)
print(repr(text))

print()
print("=" * 60)
print("错误写法：re.split(r'\\n第', text)  ← 没有 lookahead")
print("=" * 60)
for i, p in enumerate(re.split(r"\n第", text), 1):
    print(f"  块{i}: {p!r}   ← 注意「第」字不见了")

print()
print("=" * 60)
print("正确写法：re.split(r'\\n(?=第)', text)  ← 有 lookahead")
print("=" * 60)
for i, p in enumerate(re.split(r"\n(?=第)", text), 1):
    print(f"  块{i}: {p!r}   ← 「第」字还在")

print()
print("=" * 60)
print("完整版：re.split(r'\\n(?=第[一二三四五六七八九十]+章)', text)")
print("=" * 60)
for i, p in enumerate(re.split(r"\n(?=第[一二三四五六七八九十]+章)", text), 1):
    print(f"  块{i}: {p!r}")
