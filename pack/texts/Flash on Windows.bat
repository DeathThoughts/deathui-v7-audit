@echo off
setlocal EnableExtensions DisableDelayedExpansion
title @NAME@
cd /d "%~dp0"
set "result=1"
echo @NAME@
echo.

where fastboot >nul 2>nul
if errorlevel 1 (
    echo fastboot was not found. Download Google's platform-tools from
    echo https://developer.android.com/tools/releases/platform-tools
    echo and copy fastboot.exe, AdbWinApi.dll and AdbWinUsbApi.dll into this folder:
    cd
    goto stop
)

echo In the recovery, choose Reboot, then Fastboot. Waiting for the phone...
call :read product
if not "%value%"=="a55x" (
    set "reason=This phone is not a Galaxy A55."
    goto refuse
)
call :read is-userspace
if not "%value%"=="yes" (
    set "reason=The phone is not in the fastboot mode of the recovery."
    goto refuse
)
call :read version-bootloader
set "firmware=%value%"
set "model="
@MODELS@
if not defined model (
    set "reason=DeathUI needs the firmware @FIRMWARE@, and this phone has %firmware%. Install it with Odin first."
    goto refuse
)
echo Phone: %model%, %firmware%

rem Another ROM can have replaced this partition, and DeathUI does not start with a foreign one.
call :read current-slot
call :read partition-size:product_%value%
if /i not "%value%"=="%stockproduct%" (
    set "reason=The product partition is not the one of %firmware%. Install the full stock firmware with Odin first."
    goto refuse
)

echo Checking the images. This can take a minute...
call :check "%vendor%" %vendorsum%
if errorlevel 1 goto refuse
call :check "@SYSTEM@" @SYSTEM_SHA256@
if errorlevel 1 goto refuse

echo.
echo Writing DeathUI. Keep the cable connected.
echo The message "Invalid sparse file format at header magic" is normal.
fastboot flash vendor "%vendor%"
if errorlevel 1 goto failed
fastboot flash system "@SYSTEM@"
if errorlevel 1 goto failed

echo.
echo DeathUI is installed. Now go back to the recovery on the phone.
echo If you came from stock or another ROM, do Format Data there. Then restart to the system.
set "result=0"
goto stop

:refuse
echo.
echo %reason%
echo Nothing on the phone was changed.
goto stop

:failed
echo.
echo fastboot stopped with the error above. Do not restart the phone to the system: run this file again.

:stop
echo.
pause
exit /b %result%

rem Asks the phone for a variable. fastboot prints "name: value" to its error output.
:read
set "value="
for /f "tokens=2" %%v in ('fastboot getvar %~1 2^>^&1 ^| findstr /b /c:"%~1:"') do set "value=%%v"
exit /b 0

rem Compares the SHA-256 of a file.
:check
set "sum="
for /f "skip=1 delims=" %%s in ('certutil -hashfile "%~1" SHA256') do if not defined sum set "sum=%%s"
if defined sum set "sum=%sum: =%"
if /i "%sum%"=="%~2" exit /b 0
set "reason=This file is missing or damaged. Extract the pack again: %~1"
exit /b 1
