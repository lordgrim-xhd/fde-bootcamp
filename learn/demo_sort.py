scored = [
    (0.66, "第三章 报销制度"),
    (0.39, "第四章 差旅制度"),
    (0.75, "第二章 请假制度"),
]

print("排序前：")
for s in scored:
    print("   ", s)

scored.sort(key=lambda x: x[0], reverse=True)

print("\n排序后（按分数降序）：")
for s in scored:
    print("   ", s)


print("\n" + "=" * 55)
print("如果不用 key，直接 sort(reverse=True) 会怎样")
print("=" * 55)

a = [(0.5, "bbb"), (0.5, "aaa"), (0.9, "ccc")]
print("排序前：", a)
a.sort(reverse=True)
print("排序后：", a)
print("→ 分数相同时，它会去比第二项的字符串，结果不可预期")

print("\n" + "=" * 55)
print("等价写法：定义一个普通函数")
print("=" * 55)


def get_score(item):
    return item[0]


b = [(0.66, "第三章"), (0.75, "第二章")]
b.sort(key=get_score, reverse=True)
print("用函数当 key：", b)
