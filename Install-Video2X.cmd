@echo off
setlocal EnableExtensions

set "APP_INSTALLER=%~dp0Video2X-6.4.0-Windows-Installer.exe"
set "VULKAN_DLL=%WINDIR%\System32\vulkan-1.dll"

echo ==========================================
echo       Video2X Windows Setup
echo ==========================================
echo.

if not exist "%APP_INSTALLER%" (
    echo ERROR: Video2X installer was not found.
    echo Keep this file beside Video2X-6.4.0-Windows-Installer.exe.
    pause
    exit /b 1
)

if not exist "%VULKAN_DLL%" (
    echo Vulkan Runtime is missing. Installing the official Vulkan Runtime...
    echo.

    where winget >nul 2>nul
    if errorlevel 1 goto :manual

    winget install --id KhronosGroup.VulkanRT --exact --silent --accept-package-agreements --accept-source-agreements
    if errorlevel 1 goto :manual

    if not exist "%VULKAN_DLL%" (
        echo Vulkan Runtime installation finished, but vulkan-1.dll is still missing.
        goto :manual
    )
)

echo Vulkan Runtime is available.
echo Starting Video2X installer...
start "" "%APP_INSTALLER%"
exit /b 0

:manual
echo.
echo Automatic installation was not possible.
echo Install the official Vulkan Runtime or update your graphics driver.
echo Official Vulkan downloads:
echo https://vulkan.lunarg.com/sdk/home
start "" "https://vulkan.lunarg.com/sdk/home"
pause
exit /b 1
