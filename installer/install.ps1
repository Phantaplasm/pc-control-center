param(
    [switch]$AllUsers,
    [switch]$CurrentUser,
    [switch]$NoLaunch,
    [switch]$NoShortcuts,
    [switch]$NoDesktopShortcut,
    [switch]$NoMenuShortcut,
    [switch]$NoRegistry,
    [string]$InstallDir
)

$ErrorActionPreference = 'Stop'
$AppName = 'PC Control Center'
$AppExe = 'PCControlCenter.exe'
$Version = '1.0.0'
$Publisher = 'PC Control Center'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Write-Head([string]$text) {
    Write-Host ""
    Write-Host "  $text" -ForegroundColor Cyan
}
function Fail([string]$text) {
    Write-Host ""
    Write-Host "  ОШИБКА: $text" -ForegroundColor Red
    exit 1
}
function Copy-WithRetry([string]$src, [string]$dst, [int]$attempts = 12) {
    for ($i = 0; $i -lt $attempts; $i++) {
        try {
            Copy-Item -LiteralPath $src -Destination $dst -Force -ErrorAction Stop
            return $true
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    return $false
}
function Test-SamePath([string]$a, [string]$b) {
    try {
        return ([System.IO.Path]::GetFullPath($a)).Equals([System.IO.Path]::GetFullPath($b), [System.StringComparison]::OrdinalIgnoreCase)
    } catch {
        return $false
    }
}

Write-Host ""
Write-Host "  ==============================================" -ForegroundColor DarkCyan
Write-Host "   $AppName — установка v$Version" -ForegroundColor Cyan
Write-Host "  ==============================================" -ForegroundColor DarkCyan

$sourceExe = Join-Path $scriptDir $AppExe
if (-not (Test-Path -LiteralPath $sourceExe)) {
    Fail "Рядом с установщиком не найден $AppExe. Распакуйте архив целиком и запустите install.cmd заново."
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
$elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if ($AllUsers -and -not $elevated) {
    Fail "Для установки для всех пользователей запустите install.cmd от имени администратора."
}

$machineWide = $AllUsers -or ($elevated -and -not $CurrentUser)

if (-not $InstallDir) {
    if ($machineWide) {
        $InstallDir = Join-Path $env:ProgramFiles 'PCControlCenter'
    } else {
        $InstallDir = Join-Path $env:LOCALAPPDATA 'Programs\PCControlCenter'
    }
}
$InstallDir = [System.IO.Path]::GetFullPath($InstallDir)
$targetExe = Join-Path $InstallDir $AppExe

if ($machineWide) {
    Write-Host "  Режим: для всех пользователей (Program Files)" -ForegroundColor DarkGray
} else {
    Write-Host "  Режим: только для текущего пользователя" -ForegroundColor DarkGray
}
Write-Host "  Папка: $InstallDir" -ForegroundColor DarkGray

Write-Head "1/4 Останавливаю запущенную копию..."
Get-Process -Name 'PCControlCenter' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 600

Write-Head "2/4 Копирую файлы..."
if (-not (Test-Path -LiteralPath $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}

$samePath = Test-SamePath $sourceExe $targetExe

if (-not $samePath) {
    if (-not (Copy-WithRetry $sourceExe $targetExe)) {
        Fail "Не удалось скопировать $AppExe (возможно, приложение ещё запущено). Закройте его и повторите."
    }
}

$uninstallPs1 = Join-Path $scriptDir 'uninstall.ps1'
if (Test-Path -LiteralPath $uninstallPs1) {
    $dstUninstall = Join-Path $InstallDir 'uninstall.ps1'
    if (-not (Test-SamePath $uninstallPs1 $dstUninstall)) {
        if (-not (Copy-WithRetry $uninstallPs1 $dstUninstall)) {
            Fail "Не удалось скопировать uninstall.ps1 в $InstallDir"
        }
    }
} else {
    Fail "Рядом с установщиком не найден uninstall.ps1. Распакуйте архив целиком."
}

$uninstallCmd = @"
@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"
pause
"@
Set-Content -LiteralPath (Join-Path $InstallDir 'uninstall.cmd') -Value $uninstallCmd -Encoding ASCII

if (-not (Test-Path -LiteralPath $targetExe)) {
    Fail "Не удалось скопировать $AppExe в $InstallDir"
}

$wantDesktop = -not $NoShortcuts -and -not $NoDesktopShortcut
$wantMenu = -not $NoShortcuts -and -not $NoMenuShortcut

if ($wantDesktop -or $wantMenu) {
    Write-Head "3/4 Создаю ярлыки..."
    $shell = New-Object -ComObject WScript.Shell

    if ($machineWide) {
        $desktop = [Environment]::GetFolderPath('CommonDesktopDirectory')
        $programs = [Environment]::GetFolderPath('CommonPrograms')
    } else {
        $desktop = [Environment]::GetFolderPath('Desktop')
        $programs = [Environment]::GetFolderPath('Programs')
    }

    $menuFolder = Join-Path $programs $AppName
    $targets = @()
    if ($wantDesktop) { $targets += (Join-Path $desktop "$AppName.lnk") }
    if ($wantMenu) {
        if (-not (Test-Path -LiteralPath $menuFolder)) {
            New-Item -ItemType Directory -Path $menuFolder -Force | Out-Null
        }
        $targets += (Join-Path $menuFolder "$AppName.lnk")
    }

    foreach ($lnkPath in $targets) {
        $lnk = $shell.CreateShortcut($lnkPath)
        $lnk.TargetPath = $targetExe
        $lnk.WorkingDirectory = $InstallDir
        $lnk.IconLocation = "$targetExe,0"
        $lnk.Description = "$AppName — управление Windows ПК"
        $lnk.Save()
    }
    $where = @()
    if ($wantDesktop) { $where += "рабочий стол" }
    if ($wantMenu) { $where += "меню Пуск" }
    Write-Host ("  Ярлыки: " + ($where -join ', ')) -ForegroundColor DarkGray
} else {
    Write-Host "  Ярлыки пропущены" -ForegroundColor DarkGray
}

if (-not $NoRegistry) {
    Write-Head "4/4 Регистрирую в списке программ..."
    $uninstallKey = if ($machineWide) {
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCControlCenter'
    } else {
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCControlCenter'
    }
    New-Item -Path $uninstallKey -Force | Out-Null
    $sizeKb = 0
    try { $sizeKb = [int]((Get-Item -LiteralPath $targetExe).Length / 1KB) } catch {}
    $uninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$InstallDir\uninstall.ps1`" -Silent"
    $props = [ordered]@{
        DisplayName     = $AppName
        DisplayVersion  = $Version
        Publisher       = $Publisher
        InstallLocation = $InstallDir
        DisplayIcon     = "$targetExe,0"
        UninstallString = $uninstallString
        QuietUninstallString = $uninstallString
        EstimatedSize   = $sizeKb
        NoModify        = 1
        NoRepair        = 1
        InstallDate     = (Get-Date -Format 'yyyyMMdd')
    }
    foreach ($k in $props.Keys) {
        $propType = 'String'
        if ($props[$k] -is [int]) { $propType = 'DWord' }
        New-ItemProperty -Path $uninstallKey -Name $k -Value $props[$k] -PropertyType $propType -Force | Out-Null
    }

    $appPathKey = if ($machineWide) {
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\App Paths\PCControlCenter.exe'
    } else {
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\PCControlCenter.exe'
    }
    New-Item -Path $appPathKey -Force | Out-Null
    Set-Item -Path $appPathKey -Value $targetExe
    Set-ItemProperty -Path $appPathKey -Name 'Path' -Value $InstallDir
} else {
    Write-Host "  Регистрация пропущена (-NoRegistry)" -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "  Установка завершена." -ForegroundColor Green
Write-Host "  Запуск: $targetExe" -ForegroundColor DarkGray
if (-not $NoRegistry) {
    Write-Host "  Удаление: Параметры → Приложения, либо $InstallDir\uninstall.cmd" -ForegroundColor DarkGray
}

if (-not $NoLaunch) {
    Start-Process -FilePath $targetExe -WorkingDirectory $InstallDir
}

exit 0
