# start.ps1 —— Windows 一键启动
#
# 用法：
#   .\start.ps1
#
# 如果提示"无法加载文件，因为在此系统上禁止运行脚本"，先执行一次：
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

$ErrorActionPreference = "Stop"
chcp 65001 | Out-Null
$env:PYTHONIOENCODING = "utf-8"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host ""
Write-Host "企业制度问答 —— 启动" -ForegroundColor Cyan
Write-Host ""

# ---------- 找 Python ----------
$python = $null
foreach ($cand in @("python", "python3", "py")) {
    $cmd = Get-Command $cand -ErrorAction SilentlyContinue
    if ($cmd) { $python = $cmd.Source; break }
}

if (-not $python) {
    Write-Host "[FAIL] 找不到 Python" -ForegroundColor Red
    Write-Host "       请安装 Python 3.10+ 并加入 PATH" -ForegroundColor Yellow
    exit 1
}
Write-Host "Python: $python"

# ---------- 环境自检 ----------
& $python "scripts\check_env.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "自检未通过，已中止启动。" -ForegroundColor Yellow
    exit 1
}

# ---------- 启动 ----------
Write-Host ""
Write-Host "正在启动服务..." -ForegroundColor Cyan
Write-Host "启动后打开浏览器访问： http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "按 Ctrl+C 或直接关闭本窗口停止" -ForegroundColor DarkGray
Write-Host ""

& $python "app.py"
