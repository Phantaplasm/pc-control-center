$ErrorActionPreference = 'Stop'
$Version = '1.0.0'
$AppName = 'PC Control Center'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $root 'dist\PCControlCenter.exe'
$installerSrc = Join-Path $root 'installer'
$releaseDir = Join-Path $root 'Установка'
$stageRoot = Join-Path $root 'build\release'

if (-not (Test-Path -LiteralPath $exe)) {
    throw "Не найден $exe. Сначала соберите EXE (build_onefile.cmd)."
}

Write-Host "  Подготовка папок..."
if (Test-Path -LiteralPath $releaseDir) { Remove-Item -LiteralPath $releaseDir -Recurse -Force }
if (Test-Path -LiteralPath $stageRoot) { Remove-Item -LiteralPath $stageRoot -Recurse -Force }
New-Item -ItemType Directory -Path $releaseDir -Force | Out-Null

$setupDir = Join-Path $stageRoot 'PCControlCenter-Setup'
$portableDir = Join-Path $stageRoot 'PCControlCenter-Portable'
New-Item -ItemType Directory -Path $setupDir -Force | Out-Null
New-Item -ItemType Directory -Path $portableDir -Force | Out-Null

Write-Host "  Копирование файлов..."
Copy-Item -LiteralPath $exe -Destination (Join-Path $setupDir 'PCControlCenter.exe') -Force
Copy-Item -LiteralPath $exe -Destination (Join-Path $portableDir 'PCControlCenter.exe') -Force
foreach ($file in @('install.cmd', 'install.ps1', 'uninstall.ps1', 'wizard.ps1')) {
    $src = Join-Path $installerSrc $file
    if (-not (Test-Path -LiteralPath $src)) { throw "Не найден $file" }
    Copy-Item -LiteralPath $src -Destination (Join-Path $setupDir $file) -Force
}
foreach ($file in @('README.md', 'app.ico')) {
    $src = Join-Path $root $file
    if (-not (Test-Path -LiteralPath $src)) { throw "Не найден $file" }
    Copy-Item -LiteralPath $src -Destination (Join-Path $setupDir $file) -Force
}
Copy-Item -LiteralPath (Join-Path $root 'README.md') -Destination (Join-Path $portableDir 'README.md') -Force

$readmeInstall = @"
PC Control Center $Version — установка
======================================

Установка
---------
Вариант 1: если у вас есть PCControlCenter-Setup-$Version.exe — запустите его
и следуйте шагам мастера (папка, ярлыки, установка).

Вариант 2: распакуйте этот архив целиком и запустите install.cmd —
откроется тот же мастер установки.

- Обычный запуск: установка в профиль текущего пользователя
  (%LOCALAPPDATA%\Programs\PCControlCenter), права администратора не нужны.
- Запуск от имени администратора: можно выбрать установку для всех
  пользователей (по умолчанию %ProgramFiles%\PCControlCenter).

Мастер создаёт выбранные ярлыки (рабочий стол, меню Пуск), добавляет
приложение в список установленных программ и может запустить его сразу.

Удаление
--------
Параметры Windows -> Приложения -> PC Control Center -> Удалить,
либо запустите uninstall.cmd в папке установки.

Портативная версия
------------------
PCControlCenter.exe можно просто скопировать на другой ПК и запустить
без установки. Логи создаются рядом с EXE.

Примечание
----------
EXE собран без цифровой подписи, поэтому SmartScreen может показать
предупреждение: "Подробнее" -> "Выполнить в любом случае".
"@
Set-Content -LiteralPath (Join-Path $setupDir 'README-INSTALL.txt') -Value $readmeInstall -Encoding UTF8
Set-Content -LiteralPath (Join-Path $releaseDir 'README-INSTALL.txt') -Value $readmeInstall -Encoding UTF8

Write-Host "  Создание архивов..."
$setupZip = Join-Path $releaseDir "PCControlCenter-Setup-$Version.zip"
$portableZip = Join-Path $releaseDir "PCControlCenter-Portable-$Version.zip"
Compress-Archive -Path (Join-Path $setupDir '*') -DestinationPath $setupZip -CompressionLevel Optimal
Compress-Archive -Path (Join-Path $portableDir '*') -DestinationPath $portableZip -CompressionLevel Optimal

# ---- single-file Setup.exe via IExpress (built into Windows) ----
$setupExe = Join-Path $releaseDir "PCControlCenter-Setup-$Version.exe"
$iexpress = Join-Path $env:SystemRoot 'System32\iexpress.exe'
$builtSetup = $false
if (Test-Path -LiteralPath $iexpress) {
    Write-Host "  Сборка одиночного Setup.exe..."
    $tmpStage = Join-Path $env:TEMP 'pcc-iexpress-stage'
    $tmpOut = Join-Path $env:TEMP 'pcc-iexpress-out'
    Remove-Item -LiteralPath $tmpStage -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $tmpOut -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Path $tmpStage -Force | Out-Null
    New-Item -ItemType Directory -Path $tmpOut -Force | Out-Null

    foreach ($file in @('PCControlCenter.exe', 'install.cmd', 'install.ps1', 'wizard.ps1', 'uninstall.ps1', 'app.ico')) {
        Copy-Item -LiteralPath (Join-Path $setupDir $file) -Destination (Join-Path $tmpStage $file) -Force
    }

    $sedPath = Join-Path $tmpOut 'setup.sed'
    $sed = @"
[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=
DisplayLicense=
FinishMessage=
TargetName=$tmpOut\PCControlCenter-Setup-$Version.exe
FriendlyName=PC Control Center Setup
AppLaunched=install.cmd
PostInstallCmd=<None>
AdminQuietInstCmd=
UserQuietInstCmd=
SourceFiles=SourceFiles
[Strings]
FILE0=PCControlCenter.exe
FILE1=install.cmd
FILE2=install.ps1
FILE3=wizard.ps1
FILE4=uninstall.ps1
FILE5=app.ico
[SourceFiles]
SourceFiles0=$tmpStage\
[SourceFiles0]
%FILE0%=
%FILE1%=
%FILE2%=
%FILE3%=
%FILE4%=
%FILE5%=
"@
    Set-Content -LiteralPath $sedPath -Value $sed -Encoding ASCII

    $proc = Start-Process -FilePath $iexpress -ArgumentList @('/N', '/Q', $sedPath) -PassThru
    $proc | Wait-Process -Timeout 300 -ErrorAction SilentlyContinue
    if (-not $proc.HasExited) {
        $proc | Stop-Process -Force -ErrorAction SilentlyContinue
        Write-Host "  ПРЕДУПРЕЖДЕНИЕ: IExpress не завершился вовремя, Setup.exe пропущен." -ForegroundColor Yellow
    }
    Start-Sleep -Milliseconds 500
    $produced = Join-Path $tmpOut "PCControlCenter-Setup-$Version.exe"
    if (Test-Path -LiteralPath $produced) {
        Move-Item -LiteralPath $produced -Destination $setupExe -Force
        $builtSetup = $true
    } else {
        Write-Host "  ПРЕДУПРЕЖДЕНИЕ: не удалось собрать Setup.exe (IExpress). ZIP-архив всё равно готов." -ForegroundColor Yellow
    }
    Remove-Item -LiteralPath $tmpStage -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $tmpOut -Recurse -Force -ErrorAction SilentlyContinue
} else {
    Write-Host "  IExpress не найден — Setup.exe пропущен." -ForegroundColor Yellow
}

Write-Host "  Контрольные суммы..."
$outputs = @($setupZip, $portableZip)
if ($builtSetup) { $outputs += $setupExe }
$hashLines = @()
foreach ($file in $outputs) {
    $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    $hashLines += "$hash  $([System.IO.Path]::GetFileName($file))"
}
Set-Content -LiteralPath (Join-Path $releaseDir 'SHA256.txt') -Value $hashLines -Encoding ASCII

Write-Host ""
Write-Host "  Готово. Папка: $releaseDir" -ForegroundColor Green
foreach ($f in (Get-ChildItem -LiteralPath $releaseDir | Sort-Object Name)) {
    $mb = [math]::Round($f.Length / 1MB, 2)
    Write-Host ("   {0,-42} {1,8} MB" -f $f.Name, $mb)
}
Write-Host ""
Write-Host "  Для переноса: PCControlCenter-Setup-$Version.exe (один файл)" -ForegroundColor DarkGray
Write-Host "  Без установки: PCControlCenter-Portable-$Version.zip" -ForegroundColor DarkGray
exit 0
