param(
    [switch]$Silent
)

$ErrorActionPreference = 'SilentlyContinue'
$AppName = 'PC Control Center'
$installDir = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $Silent) {
    Write-Host ""
    Write-Host "  Удаление $AppName" -ForegroundColor Cyan
    Write-Host "  Папка: $installDir"
    Write-Host ""
    $answer = Read-Host "  Удалить приложение? [y/N]"
    if ($answer -notmatch '^(y|yes|д|да)$') {
        Write-Host "  Отменено."
        exit 0
    }
}

Write-Host "  Останавливаю приложение..."
$procs = Get-Process -Name 'PCControlCenter' -ErrorAction SilentlyContinue
if ($procs) {
    $procs | Stop-Process -Force -ErrorAction SilentlyContinue
    $procs | Wait-Process -Timeout 8 -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 500

$shortcuts = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$AppName\$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('CommonPrograms')) "$AppName\$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('CommonPrograms')) "$AppName.lnk")
)
foreach ($lnk in $shortcuts) {
    if (Test-Path -LiteralPath $lnk) {
        Remove-Item -LiteralPath $lnk -Force -ErrorAction SilentlyContinue
    }
}
foreach ($folder in @(
    (Join-Path ([Environment]::GetFolderPath('Programs')) $AppName),
    (Join-Path ([Environment]::GetFolderPath('CommonPrograms')) $AppName)
)) {
    if (Test-Path -LiteralPath $folder) {
        Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$regKeys = @(
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCControlCenter',
    'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PCControlCenter',
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\PCControlCenter.exe',
    'HKLM:\Software\Microsoft\Windows\CurrentVersion\App Paths\PCControlCenter.exe'
)
foreach ($key in $regKeys) {
    if (Test-Path $key) {
        Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "  Удаляю файлы..."
Set-Location $env:TEMP
Start-Sleep -Milliseconds 300
for ($i = 0; $i -lt 10; $i++) {
    if (-not (Test-Path -LiteralPath $installDir)) { break }
    Remove-Item -LiteralPath $installDir -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $installDir) { Start-Sleep -Milliseconds 400 }
}

if (Test-Path -LiteralPath $installDir) {
    # Папку нельзя удалить изнутри сразу — планируем удаление после выхода.
    $cmd = 'ping 127.0.0.1 -n 3 >nul & rmdir /s /q "' + $installDir + '"'
    Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', $cmd -WindowStyle Hidden
    Write-Host "  Файлы будут удалены после закрытия окна."
} else {
    Write-Host "  Готово. $AppName удалён." -ForegroundColor Green
}
if (-not $Silent) { Start-Sleep -Seconds 2 }
