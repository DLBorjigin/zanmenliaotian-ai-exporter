@echo off
setlocal DisableDelayedExpansion
call "%~dp0start.cmd" -LocalExport %*
exit /b %errorlevel%
