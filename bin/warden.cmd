@echo off
rem Start Warden, the machine-wide server of PicoLanes, in this window. Run it from a terminal of
rem your own, not from inside a Claude session: there it would end with the app.
rem
rem     bin\warden.cmd [--budget N] [--grace SECONDS] [--temp FOLDER] [--pipe NAME]
rem
rem It starts the newest release that is installed, or this checkout's if none is:
rem     bin\warden.cmd --install X.Y.Z | --uninstall X.Y.Z | --installed
rem
rem If a Warden is already listening it says so and starts nothing. Ctrl+C stops it, and every
rem job under it ends. WARDEN_PYTHON names the Python to use; the default is `python`.
setlocal
set "PYTHONPATH=%~dp0..\python;%PYTHONPATH%"
if not defined WARDEN_PYTHON set "WARDEN_PYTHON=python"
title Warden
"%WARDEN_PYTHON%" -m warden %*
exit /b %ERRORLEVEL%
