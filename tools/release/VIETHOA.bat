@echo off
rem GTA VI Viet hoa - chay viethoa_patcher.py (can Python 3.8+)
chcp 65001 >nul
set "HERE=%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Khong tim thay Python. Cai Python 3 tu https://www.python.org/ ^(tick "Add python.exe to PATH"^).
  pause
  exit /b 1
)
if "%~1"=="" (
  %PY% -I "%HERE%viethoa_patcher.py" --help
  pause
  exit /b 0
)
%PY% -I "%HERE%viethoa_patcher.py" %*
exit /b %ERRORLEVEL%
