@echo off
rem Double-click wrapper for deploy.ps1. Extra arguments are passed through (e.g. -WhatIf, -Remove, -Build).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy.ps1" %*
if errorlevel 1 pause
