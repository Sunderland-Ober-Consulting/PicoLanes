@echo off
rem The release (python\tests\release.py): bump.
setlocal
set "PYTHONPATH=%~dp0..\python;%PYTHONPATH%"
if not defined WARDEN_PYTHON set "WARDEN_PYTHON=python"
"%WARDEN_PYTHON%" "%~dp0..\python\tests\release.py" bump %*
exit /b %ERRORLEVEL%
