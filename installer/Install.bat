@echo off
setlocal EnableExtensions DisableDelayedExpansion

title Boss Captains Unified v113 + v0.14.20 - Installer

echo ========================================================================
echo   Boss Captains Unified (v113 + CaptainForms.dll v0.14.20) - INSTALLER
echo   Middle-earth: Shadow of War (Steam v1.21)
echo ========================================================================
echo.

set "EXIT_CODE=0"
set "SRC_DIR=%~dp0"
if "%SRC_DIR:~-1%"=="\" set "SRC_DIR=%SRC_DIR:~0,-1%"

if not exist "%SRC_DIR%\mods\BossCaptains_Unified.arch06" goto :ERR_MISSING_SRC
if not exist "%SRC_DIR%\x64\plugins\CaptainForms.dll" goto :ERR_MISSING_SRC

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

REM Strip surrounding quotes and trailing backslash safely via PowerShell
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

REM --- Create destination directories if needed (reset ERRORLEVEL first!) ---
ver >NUL
if not exist "%GAME_DIR%\mods" mkdir "%GAME_DIR%\mods"
if errorlevel 1 goto :ERR_COPY
ver >NUL
if not exist "%GAME_DIR%\x64\plugins" mkdir "%GAME_DIR%\x64\plugins"
if errorlevel 1 goto :ERR_COPY

REM --- Check if running in-place (files already at target path) ---
set "IN_PLACE=0"
if /I "%SRC_DIR%"=="%GAME_DIR%" set "IN_PLACE=1"

if "%IN_PLACE%"=="1" goto :SKIP_SELF_COPY

echo [1/4] Copying mod files...
ver >NUL
copy /Y "%SRC_DIR%\mods\BossCaptains_Unified.arch06" "%GAME_DIR%\mods\BossCaptains_Unified.arch06" >NUL
if errorlevel 1 goto :ERR_COPY
echo       [COPIED] mods\BossCaptains_Unified.arch06

ver >NUL
copy /Y "%SRC_DIR%\x64\plugins\CaptainForms.dll" "%GAME_DIR%\x64\plugins\CaptainForms.dll" >NUL
if errorlevel 1 goto :ERR_COPY
echo       [COPIED] x64\plugins\CaptainForms.dll

if exist "%GAME_DIR%\x64\plugins\CaptainForms.ini" goto :KEEP_INI
if exist "%SRC_DIR%\x64\plugins\CaptainForms.ini" goto :COPY_INI
goto :AFTER_COPY

:COPY_INI
ver >NUL
copy /Y "%SRC_DIR%\x64\plugins\CaptainForms.ini" "%GAME_DIR%\x64\plugins\CaptainForms.ini" >NUL
if errorlevel 1 goto :ERR_COPY
echo       [COPIED] x64\plugins\CaptainForms.ini (default)
goto :AFTER_COPY

:KEEP_INI
echo       [KEPT]   x64\plugins\CaptainForms.ini (existing settings preserved)
goto :AFTER_COPY

:SKIP_SELF_COPY
echo [1/4] Source folder is the game folder; keeping files in place.

:AFTER_COPY
echo.
echo [2/4] Checking Mod Loader (bink2w64.dll)...
if exist "%GAME_DIR%\x64\bink2w64.dll" goto :BINK_OK
echo       [WARNING] bink2w64.dll was NOT found in "%GAME_DIR%\x64\".
echo                 This installer never includes or modifies bink2w64.dll.
echo                 Install ReaperAnon's Middle-Earth Mod Loader separately.
goto :AFTER_BINK

:BINK_OK
echo       [OK]     x64\bink2w64.dll found (untouched).

:AFTER_BINK
echo.
echo [3/4] Updating x64\default.archcfg (with timestamped backup)...
set "BCU_SELF=%~f0"
set "BCU_ARCHCFG=%GAME_DIR%\x64\default.archcfg"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:BCU_SELF); $m=':__PS_START__'; $i=$t.LastIndexOf($m); if($i -lt 0){throw 'Helper missing'}; $code=$t.Substring($i+$m.Length); Invoke-Expression $code"
if errorlevel 1 goto :ERR_CFG

echo.
echo [4/4] Summary
echo       - Mod archive : "%GAME_DIR%\mods\BossCaptains_Unified.arch06"
echo       - Plugin DLL  : "%GAME_DIR%\x64\plugins\CaptainForms.dll"
echo       - Config file : "%GAME_DIR%\x64\default.archcfg"
echo.
echo [DONE] Boss Captains Unified v113 + v0.14.20 installed successfully!
echo        Press [F8] in-game to open the Captain Forms panel.
goto :FINISH

:ERR_MISSING_SRC
echo [ERROR] Missing mod files next to Install.bat!
echo         Expected:
echo           mods\BossCaptains_Unified.arch06
echo           x64\plugins\CaptainForms.dll
echo         Extract the full ZIP before running Install.bat.
set "EXIT_CODE=1"
goto :FINISH

:ERR_GAME_RUNNING
echo [ERROR] ShadowOfWar.exe is currently running!
echo         Close the game completely and run Install.bat again.
set "EXIT_CODE=1"
goto :FINISH

:ERR_COPY
echo [ERROR] Failed to copy files! Check folder permissions or if the game is open.
set "EXIT_CODE=1"
goto :FINISH

:ERR_CFG
echo [ERROR] Failed to update x64\default.archcfg! Check file permissions/read-only flag.
set "EXIT_CODE=1"
goto :FINISH

:CANCELLED
echo [CANCELLED] Installation cancelled by user.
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

$lineRel = '..\Mods\BossCaptains_Unified.arch06'
$lineFlat = 'Mods\BossCaptains_Unified.arch06'
$reOur = '(?i)^\s*(?:\.\.\\)?mods\\bosscaptains_unified\.arch06\s*$'
$reOldStandalone = '(?i)^\s*(?!;).*(balrog_mvp_|witchking_mvp_|witchking_v\d+|boss_captains_old)'

$oldMatches = New-Object System.Collections.Generic.List[string]
$existingRel = 0
$existingFlat = 0
$dlcIdx = -1

for ($k = 0; $k -lt $lines.Count; $k++) {
    $l = $lines[$k]
    $t = $l.Trim()
    if ($t -match $reOldStandalone) {
        $oldMatches.Add($t)
    }
    if ($t -match $reOur) {
        if ($t.StartsWith('..')) { $existingRel++ } else { $existingFlat++ }
    }
    if ($dlcIdx -lt 0 -and $t -match '(?i)^;\s*DLC archives\.') {
        $dlcIdx = $k
    }
}

if ($oldMatches.Count -gt 0) {
    Write-Host "      [WARNING] Active old standalone mod entries detected in default.archcfg:"
    foreach ($m in $oldMatches) {
        Write-Host "                $m"
    }
    Write-Host "                (Left untouched - remove/comment them manually if they conflict.)"
}

$needsEdit = $false
if ($existingRel -ne 1 -or $existingFlat -ne 1) {
    $needsEdit = $true
} elseif ($dlcIdx -ge 0) {
    for ($k = 0; $k -lt $lines.Count; $k++) {
        if ($lines[$k].Trim() -match $reOur -and $k -gt $dlcIdx) {
            $needsEdit = $true
        }
    }
}

if (-not $needsEdit) {
    Write-Host "      [OK]     Both entries already present with no duplicates (idempotent, no change needed)."
    Write-Host "               $lineRel"
    Write-Host "               $lineFlat"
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

$outLines = New-Object System.Collections.Generic.List[string]
for ($k = 0; $k -lt $lines.Count; $k++) {
    if ($lines[$k].Trim() -notmatch $reOur) {
        $outLines.Add($lines[$k])
    }
}

$insertAt = $outLines.Count
for ($k = 0; $k -lt $outLines.Count; $k++) {
    if ($outLines[$k].Trim() -match '(?i)^;\s*DLC archives\.') {
        $insertAt = $k
        while ($insertAt -gt 0 -and $outLines[$insertAt - 1].Trim() -eq '') {
            $insertAt--
        }
        break
    }
}

$outLines.Insert($insertAt, $lineFlat)
$outLines.Insert($insertAt, $lineRel)

$newText = [string]::Join($eol, $outLines)
if ($hadTrailingEol) { $newText += $eol }
[System.IO.File]::WriteAllText($cfgPath, $newText, $enc)

Write-Host "      [ADDED]  $lineRel"
Write-Host "      [ADDED]  $lineFlat"
exit 0
