@echo off
node "%~dp0..\lib\cli.mjs" %*
exit /b %errorlevel%
