@echo off
rem Lookout, the window that shows what Warden does, from this checkout. It is built first if
rem its source has changed, by a job of PicoLanes (lookout\lookout.job.json); that needs Visual
rem Studio 18 on the machine.
rem
rem     bin\lookout.cmd [--light | --dark] [--pipe NAME]
rem
rem WARDEN_PYTHON names the Python to use; the default is `python`.
setlocal
set "PYTHONPATH=%~dp0..\python;%PYTHONPATH%"
if not defined WARDEN_PYTHON set "WARDEN_PYTHON=python"
"%WARDEN_PYTHON%" "%~dp0..\lookout\start.py" %*
exit /b %ERRORLEVEL%
