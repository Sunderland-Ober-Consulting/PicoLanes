@echo off
rem Drover from this checkout, wherever it is called from.
rem
rem     bin\drover.cmd status --watch
rem     bin\drover.cmd run JOBFILE
rem
rem WARDEN_PYTHON names the Python to use; the default is `python`.
setlocal
set "PYTHONPATH=%~dp0..\python;%PYTHONPATH%"
if not defined WARDEN_PYTHON set "WARDEN_PYTHON=python"
"%WARDEN_PYTHON%" -m drover %*
exit /b %ERRORLEVEL%
