@echo off
rem The broker of private desktops, slots and ports (spec/broker.md): python -m broker.
rem
rem     bin\broker.cmd [start] [options] | status | stop [--pipe NAME]
rem     bin\broker.cmd --help
rem
rem WARDEN_PYTHON names the Python to use; the default is `python`.
setlocal
set "PYTHONPATH=%~dp0..\python;%PYTHONPATH%"
if not defined WARDEN_PYTHON set "WARDEN_PYTHON=python"
"%WARDEN_PYTHON%" -m broker %*
exit /b %ERRORLEVEL%
