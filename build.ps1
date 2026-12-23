# 一键重新打包 EchoEnglish.exe（在项目根目录执行：powershell -ExecutionPolicy Bypass -File .\build.ps1）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Join-Path $root "src"
Set-Location $src

# 如缺少依赖可先执行：py -m pip install -r ..\requirements.txt
& py -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name EchoEnglish `
  --icon "assets\app.ico" `
  --add-data "assets\app.ico;assets" `
  --hidden-import win32com --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes `
  --collect-submodules win32com `
  --collect-all edge_tts `
  --collect-all certifi `
  --collect-submodules aiohttp `
  --hidden-import aiohttp --hidden-import multidict --hidden-import yarl --hidden-import frozenlist `
  --hidden-import aiosignal --hidden-import attrs --hidden-import propcache --hidden-import idna `
  --hidden-import tabulate --hidden-import typing_extensions --hidden-import aiohappyeyeballs `
  --distpath "$root\dist" `
  --workpath "$env:TEMP\echo_build" `
  --specpath "$src" `
  app.py

if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }
Copy-Item -Force "$root\dist\EchoEnglish.exe" "$root\EchoEnglish.exe"
Write-Host "打包完成：$root\EchoEnglish.exe"