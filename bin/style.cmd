@echo off
rem The style of the Python here, put right (ruff.toml): what is left is said, to be mended by hand.
pushd "%~dp0.."
python -m ruff check --fix --no-cache .
set LEFT=%ERRORLEVEL%
python -m ruff format --no-cache .
if errorlevel 1 set LEFT=1
popd
exit /b %LEFT%
