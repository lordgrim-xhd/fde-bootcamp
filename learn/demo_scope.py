"""演示：模块级变量 vs 局部变量（缩进决定作用域）"""

# ============================================================
# 缩进 0：模块级。整个文件（包括所有函数）都能看到
# ============================================================
INDEX = "我是一个模块级变量，谁都能读我"


def show_global():
    """函数内部，读模块级变量——不需要任何特殊写法"""
    print("  show_global 里读到：", INDEX)


def show_local():
    """函数内部定义的变量，出了这个函数就消失"""
    local_var = "我是局部变量"
    print("  show_local 里读到：", local_var)

    # 函数里也能改模块级变量，但需要先声明 global
    print("  函数里读 INDEX 也没问题：", INDEX)


def shadowing():
    """在函数里给 INDEX 赋值，会不会改掉全局的？"""
    INDEX = "我是函数里的新变量"
    print("  shadowing 里读到：", INDEX)


print("=== 1. 两个函数都能读模块级变量 ===")
show_global()
show_local()

print()
print("=== 2. 函数里赋值会创建新的局部变量，不影响全局 ===")
shadowing()
print("  函数执行完后，全局 INDEX 还是：", INDEX)

print()
print("=== 3. 局部变量出了函数就没了 ===")
try:
    print(local_var)
except NameError as e:
    print("  报错：", e)
    print("  ↑ NameError：这个变量在函数外面不存在")
