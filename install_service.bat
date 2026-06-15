@echo off
chcp 65001 >nul
echo ============================================
echo   NJUST 校园网守护 - 安装
echo ============================================
echo.
echo 请以管理员身份运行！
echo.

cd /d "%~dp0"

:: ---- 1. 导出 WiFi 配置 ----
echo [1/4] 导出 WiFi 配置...
for /f "tokens=2 delims=:" %%a in ('netsh wlan show profiles ^| findstr /c:":" 2^>nul') do (
    set "ssid=%%a"
    call :export "%%ssid: =%%"
)

:: ---- 2. 清理 ----
echo [2/4] 清理旧任务...
schtasks /delete /tn "NJUST Network PreLogin" /f 2>nul

:: ---- 3. 计划任务 ----
echo [3/4] 创建预登录任务...
schtasks /create ^
    /tn "NJUST Network PreLogin" ^
    /tr "D:\tools\Python12\pythonw.exe %~dp0network_service.py" ^
    /sc onstart ^
    /ru SYSTEM ^
    /delay 0000:30 ^
    /f

if %errorlevel% neq 0 (
    echo [错误] 计划任务创建失败，请检查是否以管理员运行！
    pause
    exit /b 1
)
schtasks /change /tn "NJUST Network PreLogin" /disable >nul 2>&1
echo       预登录任务已创建（默认禁用）

:: ---- 4. 托盘自启 ----
echo [4/4] 创建托盘自启快捷方式...
set VBS=%TEMP%\mklnk.vbs
(
echo Set WshShell = WScript.CreateObject^("WScript.Shell"^)
echo Set S = WshShell.CreateShortcut^(WshShell.SpecialFolders^("Startup"^) ^& "\NJUST网络守护.lnk"^)
echo S.TargetPath = "D:\tools\Python12\pythonw.exe"
echo S.Arguments = """%~dp0network_tray.py"""
echo S.WorkingDirectory = "%~dp0"
echo S.WindowStyle = 7
echo S.Save
) > "%VBS%"
cscript //nologo "%VBS%" >nul
del "%VBS%" >nul 2>&1
echo       托盘自启快捷方式已创建

echo.
echo ============================================
echo   安装完成！
echo.
echo   下次开机:
echo     预登录: 登录界面之前自动连网
echo     托盘:   登录后右下角自动出现图标
echo.
echo   先在托盘菜单开启「开机自启」再重启生效
echo ============================================
pause
goto :eof

:export
set "ssid=%~1"
if "%ssid%"=="" goto :eof
netsh wlan export profile name="%ssid%" key=clear folder="%~dp0" 2>nul
if exist "%~dp0Wi-Fi-%ssid%.xml" (
    echo       已导出: Wi-Fi-%ssid%.xml
)
goto :eof
