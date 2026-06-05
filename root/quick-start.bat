@echo off
setlocal
set "ROOT_DIR=%~dp0"

pushd "%ROOT_DIR%" >nul
if errorlevel 1 (
    echo Failed to enter project directory: %ROOT_DIR%
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%quick-start.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo quick-start failed with exit code %EXIT_CODE%.
    echo Browser entry: http://127.0.0.1:3000
    echo Vite dev target: http://127.0.0.1:5173
    pause
)

popd >nul
endlocal & exit /b %EXIT_CODE%
