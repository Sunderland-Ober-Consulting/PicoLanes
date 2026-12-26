@echo off
rem The Python tests as a job of PicoLanes, run by the Drover of an earlier release
rem (python\tests\suite.py). The whole output of each run is kept in bootstrap\runs.
rem
rem     bin\tests.cmd
rem     bin\tests.cmd --only "tests/test_drover.JobFile.*"
rem
rem WARDEN_PYTHON names the Python to use; the default is `python`.
setlocal
if not defined WARDEN_PYTHON set "WARDEN_PYTHON=python"
"%WARDEN_PYTHON%" "%~dp0..\python\tests\suite.py" %*
exit /b %ERRORLEVEL%
