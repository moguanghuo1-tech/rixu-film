@echo off
setlocal
chcp 65001 >nul
title 日序 · Rixu
pushd "%~dp0"
if not exist "发布\日序 · Rixu-1.2.5.exe" goto development
start "" "发布\日序 · Rixu-1.2.5.exe" %*
popd
endlocal
exit /b 0
:development
if exist ".venv\Scripts\python.exe" set "PATH=%~dp0.venv\Scripts;%PATH%"
python -X utf8 -B -c "from PIL import Image;import sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 goto fallback
python -X utf8 -B "app\main.py" %*
if errorlevel 1 goto problem
goto end
:fallback
py -3 -X utf8 -B -c "from PIL import Image;import sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if errorlevel 1 goto missing
py -3 -X utf8 -B "app\main.py" %*
if errorlevel 1 goto problem
goto end
:missing
echo 请参照 README.md 安装 64 位 Python 3.14 和依赖，再构建桌面版。
:problem
echo 请参考同目录的使用说明。
pause
popd
exit /b 1
:end
popd
endlocal
