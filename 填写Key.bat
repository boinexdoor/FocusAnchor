@echo off
setlocal
chcp 936 >nul
cd /d "%~dp0"
title 专注锚 - 填写 API Key

if not exist "填写APIKey.py" goto NOFILE

set "PY="

rem 1) py 启动器（最可靠）
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

rem 2) PATH 里的 python（跳过 WindowsApps 商店假货）
if not defined PY (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        echo %%P^| find /i "WindowsApps" >nul
        if errorlevel 1 if not defined PY set "PY=%%P"
    )
)

rem 3) 常见安装位置
if not defined PY (
    if exist "C:\D\Python\python.exe" set "PY=C:\D\Python\python.exe"
)
if not defined PY (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if not defined PY if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)

if not defined PY goto NOPY

%PY% "填写APIKey.py"
if errorlevel 1 pause
exit /b 0

:NOPY
echo.
echo   [X] 没找到可用的 Python（需要 3.9 以上）
echo       请到 python.org 下载安装，安装时一定勾选
echo       "Add python.exe to PATH"
echo       注意：微软商店里那个 python 是跳转壳，装了也跑不了
echo.
pause
exit /b 1

:NOFILE
echo.
echo   [X] 没找到 填写APIKey.py
echo       请把本文件和 focus_widget.py 放在同一个文件夹里
echo.
pause
exit /b 1