@echo off
setlocal
chcp 936 >nul
cd /d "%~dp0"
title 专注锚 · 小猫挂件

echo.
echo   专注锚 · 小猫挂件
echo   ----------------------------------
echo   启动后屏幕右下角会出现一只小猫
echo   拖它换位置 / 点它开设置 / 右键有菜单
echo.

if not exist "focus_widget.py" goto NOFILE

set "PY="

rem 1) Python 启动器（最可靠，不会跳商店）
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

rem 2) 退而求其次找 python.exe，但要跳过 WindowsApps 里的商店存根
if not defined PY (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        echo %%P^| find /i "WindowsApps" >nul
        if errorlevel 1 if not defined PY set "PY=%%P"
    )
)

rem 3) 常见安装位置兜底
if not defined PY (
    if exist "C:\D\Python\python.exe" set "PY=C:\D\Python\python.exe"
)
if not defined PY (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if not defined PY if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)

if not defined PY goto NOPY

%PY% -c "import sys" >nul 2>nul
if errorlevel 1 goto NOPY

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"
if errorlevel 1 goto OLDPY

%PY% -c "import mss, PIL, openai" >nul 2>nul
if not errorlevel 1 goto RUN

echo   缺少依赖，需要联网安装，大约 30 秒...
%PY% -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto PIPFAIL

:RUN
echo   启动中... 关闭这个窗口就会退出程序。
%PY% focus_widget.py
echo.
echo   程序已退出。
pause
exit /b 0

:NOFILE
echo   [X] 没找到 focus_widget.py，请确认 启动.bat 和它在同一个文件夹。
pause
exit /b 1

:NOPY
echo   [X] 没找到可用的 Python（3.9+）。
echo       注意：微软商店里那个 python 是假的，装了也不管用。
echo       请到 python.org 装一个，安装时勾选 Add python.exe to PATH。
pause
exit /b 1

:OLDPY
echo   [X] Python 版本太旧，需要 3.9 或更高。
pause
exit /b 1

:PIPFAIL
echo   [X] 依赖安装失败，请把上面的报错发回来。
pause
exit /b 1
