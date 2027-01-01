@echo off
setlocal EnableExtensions DisableDelayedExpansion

title Boss Captains Unified v113 + v0.14.20 - Uninstaller

echo ========================================================================
echo   Boss Captains Unified (v113 + CaptainForms.dll v0.14.20) - UNINSTALLER
echo   Middle-earth: Shadow of War (Steam v1.21)
echo ========================================================================
echo.

set "EXIT_CODE=0"
set "SRC_DIR=%~dp0"
if "%SRC_DIR:~-1%"=="\" set "SRC_DIR=%SRC_DIR:~0,-1%"

REM --- Check if ShadowOfWar.exe is currently running ---
tasklist /FI "IMAGENAME eq ShadowOfWar.exe" /NH 2>NUL | find /I "ShadowOfWar.exe" >NUL
if not errorlevel 1 goto :ERR_GAME_RUNNING
ver >NUL

REM --- Auto-detect Shadow of War root directory ---
set "GAME_DIR="
if exist "%SRC_DIR%\x64\ShadowOfWar.exe" if exist "%SRC_DIR%\x64\default.archcfg" set "GAME_DIR=%SRC_DIR%"
if defined GAME_DIR goto :FOUND_GAME

for %%I in ("%SRC_DIR%\..") do set "PARENT_DIR=%%~fI"
if exist "%PARENT_DIR%\x64\ShadowOfWar.exe" if exist "%PARENT_DIR%\x64\default.archcfg" set "GAME_DIR=%PARENT_DIR%"
if defined GAME_DIR goto :FOUND_GAME

if exist "C:\Program Files (x86)\Steam\steamapps\common\ShadowOfWar\x64\ShadowOfWar.exe" if exist "C:\Program Files (x86)\Steam\steamapps\common\ShadowOfWar\x64\default.archcfg" set "GAME_DIR=C:\Program Files (x86)\Steam\steamapps\common\ShadowOfWar"
if defined GAME_DIR goto :FOUND_GAME

if exist "D:\SteamLibrary\steamapps\common\ShadowOfWar\x64\ShadowOfWar.exe" if exist "D:\SteamLibrary\steamapps\common\ShadowOfWar\x64\default.archcfg" set "GAME_DIR=D:\SteamLibrary\steamapps\common\ShadowOfWar"
if defined GAME_DIR goto :FOUND_GAME

:PROMPT_GAME_DIR
echo Could not auto-detect your Shadow of War folder.
echo Paste the root game folder (the folder containing "mods" and "x64").
echo Example: D:\SteamLibrary\steamapps\common\ShadowOfWar
echo.
set "RAW_INPUT="
set /p "RAW_INPUT=Game folder (or press Enter to cancel): "
if not defined RAW_INPUT goto :CANCELLED

set "BCU_RAW=%RAW_INPUT%"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = $env:BCU_RAW.Trim().Trim([char]34).TrimEnd([char]92,[char]47); Write-Output $p"`) do set "CAND_DIR=%%P"
if not defined CAND_DIR goto :INVALID_GAME_DIR
if not exist "%CAND_DIR%\x64\ShadowOfWar.exe" goto :INVALID_GAME_DIR
if not exist "%CAND_DIR%\x64\default.archcfg" goto :INVALID_GAME_DIR
set "GAME_DIR=%CAND_DIR%"
goto :FOUND_GAME

:INVALID_GAME_DIR
echo.
echo [ERROR] Invalid folder! Could not find both:
echo         x64\ShadowOfWar.exe
echo         x64\default.archcfg
echo.
goto :PROMPT_GAME_DIR

:FOUND_GAME
echo [OK] Game folder detected:
echo      "%GAME_DIR%"
echo.
echo This will remove:
echo   - mods\BossCaptains_Unified.arch06
echo   - x64\plugins\CaptainForms.dll
echo   - Only the 2 BossCaptains_Unified.arch06 lines from x64\default.archcfg
echo (bink2w64.dll and all other mods will NOT be touched.)
echo.

set "CONFIRM="
set /p "CONFIRM=Proceed with uninstall? (Y/N or S/N): "
if /I "%CONFIRM%"=="Y" goto :CONFIRMED
if /I "%CONFIRM%"=="YES" goto :CONFIRMED
if /I "%CONFIRM%"=="S" goto :CONFIRMED
if /I "%CONFIRM%"=="SIM" goto :CONFIRMED
goto :CANCELLED

:CONFIRMED
set "REMOVE_INI=0"
if not exist "%GAME_DIR%\x64\plugins\CaptainForms.ini" goto :DO_UNINSTALL
echo.
set "INI_ANS="
set /p "INI_ANS=Also remove x64\plugins\CaptainForms.ini? (Y/N or S/N, default N): "
if /I "%INI_ANS%"=="Y" set "REMOVE_INI=1"
if /I "%INI_ANS%"=="YES" set "REMOVE_INI=1"
if /I "%INI_ANS%"=="S" set "REMOVE_INI=1"
if /I "%INI_ANS%"=="SIM" set "REMOVE_INI=1"

:DO_UNINSTALL
echo.
echo [1/3] Cleaning x64\default.archcfg (with timestamped backup)...
set "BCU_SELF=%~f0"
set "BCU_ARCHCFG=%GAME_DIR%\x64\default.archcfg"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:BCU_SELF); $m=':__PS_START__'; $i=$t.LastIndexOf($m); if($i -lt 0){throw 'Helper missing'}; $code=$t.Substring($i+$m.Length); Invoke-Expression $code"
if errorlevel 1 goto :ERR_CFG

echo.
echo [2/3] Removing mod files...
ver >NUL
if exist "%GAME_DIR%\mods\BossCaptains_Unified.arch06" goto :DEL_ARCH
echo       [ABSENT]  mods\BossCaptains_Unified.arch06
goto :CHECK_DLL

:DEL_ARCH
del /F /Q "%GAME_DIR%\mods\BossCaptains_Unified.arch06"
if errorlevel 1 goto :ERR_DEL
echo       [REMOVED] mods\BossCaptains_Unified.arch06

:CHECK_DLL
ver >NUL
if exist "%GAME_DIR%\x64\plugins\CaptainForms.dll" goto :DEL_DLL
echo       [ABSENT]  x64\plugins\CaptainForms.dll
goto :CHECK_INI

:DEL_DLL
del /F /Q "%GAME_DIR%\x64\plugins\CaptainForms.dll"
if errorlevel 1 goto :ERR_DEL
echo       [REMOVED] x64\plugins\CaptainForms.dll

:CHECK_INI
if not exist "%GAME_DIR%\x64\plugins\CaptainForms.ini" goto :AFTER_INI
if "%REMOVE_INI%"=="1" goto :DEL_INI
echo       [KEPT]    x64\plugins\CaptainForms.ini
goto :AFTER_INI

:DEL_INI
ver >NUL
del /F /Q "%GAME_DIR%\x64\plugins\CaptainForms.ini"
if errorlevel 1 goto :ERR_DEL
echo       [REMOVED] x64\plugins\CaptainForms.ini

:AFTER_INI
echo.
echo [3/3] Verification
if exist "%GAME_DIR%\x64\bink2w64.dll" goto :BINK_KEPT
echo       [INFO]    x64\bink2w64.dll not present
goto :DONE_MSG

:BINK_KEPT
echo       [KEPT]    x64\bink2w64.dll (untouched)

:DONE_MSG
echo.
echo [DONE] Boss Captains Unified v113 + v0.14.20 uninstalled successfully!
goto :FINISH

:ERR_GAME_RUNNING
echo [ERROR] ShadowOfWar.exe is currently running!
echo         Close the game completely and run Uninstall.bat again.
set "EXIT_CODE=1"
goto :FINISH

:ERR_CFG
echo [ERROR] Failed to update x64\default.archcfg! Check file permissions/read-only flag.
set "EXIT_CODE=1"
goto :FINISH

:ERR_DEL
echo [ERROR] Failed to remove one or more mod files! Check permissions or if the game is open.
set "EXIT_CODE=1"
goto :FINISH

:CANCELLED
echo.
echo [CANCELLED] Uninstall cancelled. Nothing was changed.
set "EXIT_CODE=0"
goto :FINISH

:FINISH
echo.
pause
exit /b %EXIT_CODE%

:__PS_START__
$ErrorActionPreference = 'Stop'
$cfgPath = $env:BCU_ARCHCFG
if (-not (Test-Path -LiteralPath $cfgPath)) {
    throw "default.archcfg not found: $cfgPath"
}

$bytes = [System.IO.File]::ReadAllBytes($cfgPath)
$enc = $null
$text = $null
if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) {
    $enc = New-Object System.Text.UTF8Encoding($true)
    $text = $enc.GetString($bytes, 3, $bytes.Length - 3)
} elseif ($bytes.Length -ge 2 -and $bytes[0] -eq 0xFF -and $bytes[1] -eq 0xFE) {
    $enc = New-Object System.Text.UnicodeEncoding($false, $true)
    $text = $enc.GetString($bytes, 2, $bytes.Length - 2)
} elseif ($bytes.Length -ge 2 -and $bytes[0] -eq 0xFE -and $bytes[1] -eq 0xFF) {
    $enc = New-Object System.Text.UnicodeEncoding($true, $true)
    $text = $enc.GetString($bytes, 2, $bytes.Length - 2)
} else {
    $enc = [System.Text.Encoding]::GetEncoding(28591)
    $text = $enc.GetString($bytes)
}

$eol = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
$hadTrailingEol = $text.EndsWith($eol)
$lines = New-Object System.Collections.Generic.List[string]
if ($text.Length -gt 0) {
    $rawLines = $text -split "\r?\n"
    $count = $rawLines.Length
    if ($hadTrailingEol -and $count -gt 0 -and $rawLines[$count - 1] -eq '') {
        $count--
    }
    for ($k = 0; $k -lt $count; $k++) {
        $lines.Add($rawLines[$k])
    }
}

$reOur = '(?i)^\s*(?:\.\.\\)?mods\\bosscaptains_unified\.arch06\s*$'
$outLines = New-Object System.Collections.Generic.List[string]
$removed = 0
for ($k = 0; $k -lt $lines.Count; $k++) {
    if ($lines[$k].Trim() -match $reOur) {
        $removed++
    } else {
        $outLines.Add($lines[$k])
    }
}

if ($removed -eq 0) {
    Write-Host "      [OK]     No BossCaptains_Unified.arch06 lines found in default.archcfg (nothing to remove)."
    exit 0
}

$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$bakPath = "$cfgPath.bak_$stamp"
$suffix = 1
while (Test-Path -LiteralPath $bakPath) {
    $bakPath = "$cfgPath.bak_${stamp}_$suffix"
    $suffix++
}
[System.IO.File]::Copy($cfgPath, $bakPath, $false)
Write-Host "      [BACKUP] $bakPath"

$newText = [string]::Join($eol, $outLines)
if ($hadTrailingEol) { $newText += $eol }
[System.IO.File]::WriteAllText($cfgPath, $newText, $enc)

Write-Host "      [REMOVED] $removed BossCaptains_Unified.arch06 line(s) from default.archcfg."
exit 0
