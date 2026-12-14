# PC Control Center — графический мастер установки (PowerShell + WinForms).
# Запускается из install.cmd. Копирует файлы, создаёт ярлыки и запись в списке программ.

param(
    [switch]$AllUsers
)

$ErrorActionPreference = 'Stop'
$AppName = 'PC Control Center'
$Version = '1.0.0'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$installPs1 = Join-Path $scriptDir 'install.ps1'
$appExe = Join-Path $scriptDir 'PCControlCenter.exe'
$iconPath = Join-Path $scriptDir 'app.ico'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

if (-not (Test-Path -LiteralPath $installPs1)) {
    [System.Windows.Forms.MessageBox]::Show("Не найден install.ps1 рядом с мастером.`nРаспакуйте архив целиком.", $AppName, 'OK', 'Error') | Out-Null
    exit 1
}
if (-not (Test-Path -LiteralPath $appExe)) {
    [System.Windows.Forms.MessageBox]::Show("Не найден PCControlCenter.exe рядом с мастером.`nРаспакуйте архив целиком.", $AppName, 'OK', 'Error') | Out-Null
    exit 1
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
$isElevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$script:isElevated = $isElevated

$colBg = [System.Drawing.Color]::FromArgb(11, 18, 32)
$colSurface = [System.Drawing.Color]::FromArgb(20, 31, 56)
$colInput = [System.Drawing.Color]::FromArgb(15, 25, 48)
$colBorder = [System.Drawing.Color]::FromArgb(42, 61, 99)
$colText = [System.Drawing.Color]::FromArgb(238, 244, 255)
$colMuted = [System.Drawing.Color]::FromArgb(149, 166, 196)
$colAccent = [System.Drawing.Color]::FromArgb(109, 140, 255)
$colOk = [System.Drawing.Color]::FromArgb(52, 211, 153)
$colErr = [System.Drawing.Color]::FromArgb(251, 113, 133)

$form = New-Object System.Windows.Forms.Form
$form.Text = "$AppName — установка"
$form.ClientSize = New-Object System.Drawing.Size(560, 472)
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.StartPosition = 'CenterScreen'
$form.BackColor = $colBg
$form.ForeColor = $colText
$form.Font = New-Object System.Drawing.Font('Segoe UI', 9)
if (Test-Path -LiteralPath $iconPath) {
    try { $form.Icon = New-Object System.Drawing.Icon($iconPath) } catch {}
}

function New-Label([string]$text, [int]$x, [int]$y, [int]$w, [int]$h, $size = 9, $style = 'Regular', $color = $null) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text
    $l.Location = New-Object System.Drawing.Point($x, $y)
    $l.Size = New-Object System.Drawing.Size($w, $h)
    $l.Font = New-Object System.Drawing.Font('Segoe UI', $size, [System.Drawing.FontStyle]::$style)
    $l.ForeColor = if ($color) { $color } else { $colText }
    $l.BackColor = [System.Drawing.Color]::Transparent
    $form.Controls.Add($l)
    return $l
}

New-Label 'PC Control Center' 24 16 460 38 20 'Bold' | Out-Null
New-Label "Установка версии $Version · Windows 10/11" 26 56 460 20 9.5 'Regular' $colMuted | Out-Null

$line = New-Object System.Windows.Forms.Panel
$line.Location = New-Object System.Drawing.Point(24, 88)
$line.Size = New-Object System.Drawing.Size(512, 1)
$line.BackColor = $colBorder
$form.Controls.Add($line)

New-Label 'Папка установки' 24 104 300 20 9 'Regular' $colMuted | Out-Null

$defaultDir = if ($isElevated) {
    Join-Path $env:ProgramFiles 'PCControlCenter'
} else {
    Join-Path $env:LOCALAPPDATA 'Programs\PCControlCenter'
}

$txtPath = New-Object System.Windows.Forms.TextBox
$txtPath.Location = New-Object System.Drawing.Point(24, 126)
$txtPath.Size = New-Object System.Drawing.Size(384, 30)
$txtPath.Text = $defaultDir
$txtPath.BackColor = $colInput
$txtPath.ForeColor = $colText
$txtPath.BorderStyle = 'FixedSingle'
$txtPath.Font = New-Object System.Drawing.Font('Segoe UI', 10)
$form.Controls.Add($txtPath)

$btnBrowse = New-Object System.Windows.Forms.Button
$btnBrowse.Text = 'Обзор...'
$btnBrowse.Location = New-Object System.Drawing.Point(416, 125)
$btnBrowse.Size = New-Object System.Drawing.Size(120, 32)
$btnBrowse.FlatStyle = 'Flat'
$btnBrowse.FlatAppearance.BorderSize = 0
$btnBrowse.BackColor = $colSurface
$btnBrowse.ForeColor = $colText
$btnBrowse.Font = New-Object System.Drawing.Font('Segoe UI Semibold', 9)
$form.Controls.Add($btnBrowse)

function New-Check([string]$text, [int]$y, [bool]$checked) {
    $c = New-Object System.Windows.Forms.CheckBox
    $c.Text = $text
    $c.Location = New-Object System.Drawing.Point(26, $y)
    $c.Size = New-Object System.Drawing.Size(500, 24)
    $c.Checked = $checked
    $c.ForeColor = $colText
    $c.BackColor = $colBg
    $c.UseVisualStyleBackColor = $false
    $c.FlatStyle = 'Standard'
    $form.Controls.Add($c)
    return $c
}

$chkDesktop = New-Check 'Создать ярлык на рабочем столе' 172 $true
$chkMenu = New-Check 'Создать ярлык в меню Пуск' 200 $true
$chkLaunch = New-Check 'Запустить PC Control Center после установки' 228 $true

$hint = New-Label ("Без прав администратора приложение устанавливается в профиль текущего пользователя.`nЗапуск мастера от имени администратора разрешает установку в Program Files.") 24 262 512 36 8.5 'Regular' $colMuted

$progress = New-Object System.Windows.Forms.ProgressBar
$progress.Location = New-Object System.Drawing.Point(24, 312)
$progress.Size = New-Object System.Drawing.Size(512, 6)
$progress.Style = 'Continuous'
$progress.Value = 0
$form.Controls.Add($progress)

$status = New-Label 'Готово к установке.' 24 326 512 22 9 'Regular' $colMuted

$btnCancel = New-Object System.Windows.Forms.Button
$btnCancel.Text = 'Отмена'
$btnCancel.Location = New-Object System.Drawing.Point(24, 384)
$btnCancel.Size = New-Object System.Drawing.Size(110, 42)
$btnCancel.FlatStyle = 'Flat'
$btnCancel.FlatAppearance.BorderSize = 0
$btnCancel.BackColor = $colSurface
$btnCancel.ForeColor = $colText
$btnCancel.Font = New-Object System.Drawing.Font('Segoe UI Semibold', 10)
$form.Controls.Add($btnCancel)

$btnInstall = New-Object System.Windows.Forms.Button
$btnInstall.Text = 'Установить'
$btnInstall.Location = New-Object System.Drawing.Point(360, 384)
$btnInstall.Size = New-Object System.Drawing.Size(176, 42)
$btnInstall.FlatStyle = 'Flat'
$btnInstall.FlatAppearance.BorderSize = 0
$btnInstall.BackColor = $colAccent
$btnInstall.ForeColor = [System.Drawing.Color]::White
$btnInstall.Font = New-Object System.Drawing.Font('Segoe UI Semibold', 10)
$form.Controls.Add($btnInstall)

$script:proc = $null
$script:done = $false
$script:installing = $false
$script:launch = $false
$script:targetExe = $null

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 250

$btnBrowse.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = 'Выберите папку для установки PC Control Center'
    $dlg.ShowNewFolderButton = $true
    $dlg.SelectedPath = $txtPath.Text
    if ($dlg.ShowDialog() -eq 'OK') { $txtPath.Text = $dlg.SelectedPath }
})

$btnCancel.Add_Click({ if (-not $script:installing) { $form.Close() } })

$btnInstall.Add_Click({
    if ($script:done) { $form.Close(); return }

    $dir = $txtPath.Text.Trim()
    if (-not $dir) {
        [System.Windows.Forms.MessageBox]::Show('Укажите папку установки.', $AppName, 'OK', 'Warning') | Out-Null
        return
    }

    $script:installing = $true
    $script:launch = $chkLaunch.Checked
    $script:targetExe = Join-Path $dir 'PCControlCenter.exe'

    $txtPath.Enabled = $false
    $btnBrowse.Enabled = $false
    $chkDesktop.Enabled = $false
    $chkMenu.Enabled = $false
    $chkLaunch.Enabled = $false
    $btnInstall.Enabled = $false
    $btnCancel.Enabled = $false
    $status.ForeColor = $colMuted
    $status.Text = 'Копирую файлы...'
    $progress.Style = 'Marquee'
    $progress.MarqueeAnimationSpeed = 24

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'powershell.exe'
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.WorkingDirectory = $scriptDir

    $psArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$installPs1`" -InstallDir `"$dir`" -NoLaunch"
    if (-not $chkDesktop.Checked) { $psArgs += ' -NoDesktopShortcut' }
    if (-not $chkMenu.Checked) { $psArgs += ' -NoMenuShortcut' }
    if ($script:isElevated) {
        $userRoot = [System.IO.Path]::GetFullPath($env:USERPROFILE)
        $targetRoot = [System.IO.Path]::GetFullPath($dir)
        if ($targetRoot.StartsWith($userRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            $psArgs += ' -CurrentUser'
        }
    }
    $psi.Arguments = $psArgs

    try {
        $script:proc = [System.Diagnostics.Process]::Start($psi)
        $timer.Start()
    } catch {
        $script:installing = $false
        $progress.Style = 'Continuous'
        $progress.Value = 0
        $status.ForeColor = $colErr
        $status.Text = "Ошибка запуска установщика: $($_.Exception.Message)"
        $btnInstall.Enabled = $true
        $btnCancel.Enabled = $true
        $txtPath.Enabled = $true
        $btnBrowse.Enabled = $true
        $chkDesktop.Enabled = $true
        $chkMenu.Enabled = $true
        $chkLaunch.Enabled = $true
    }
})

$timer.Add_Tick({
    if ($null -eq $script:proc) { return }
    if (-not $script:proc.HasExited) { return }

    $timer.Stop()
    $out = ''
    try { $out = $script:proc.StandardOutput.ReadToEnd() } catch {}
    try { $out += $script:proc.StandardError.ReadToEnd() } catch {}
    $script:installing = $false
    $progress.Style = 'Continuous'

    if ($script:proc.ExitCode -eq 0) {
        $progress.Value = 100
        $status.ForeColor = $colOk
        $status.Text = 'Готово. Приложение установлено.'
        $btnInstall.Text = 'Завершить'
        $btnInstall.Enabled = $true
        $btnCancel.Enabled = $false
        $script:done = $true
        if ($script:launch -and (Test-Path -LiteralPath $script:targetExe)) {
            try { Start-Process -FilePath $script:targetExe -WorkingDirectory (Split-Path -Parent $script:targetExe) } catch {}
        }
    } else {
        $progress.Value = 0
        $status.ForeColor = $colErr
        $status.Text = "Установка не завершена (код $($script:proc.ExitCode))."
        $btnInstall.Text = 'Повторить'
        $btnInstall.Enabled = $true
        $btnCancel.Enabled = $true
        $txtPath.Enabled = $true
        $btnBrowse.Enabled = $true
        $chkDesktop.Enabled = $true
        $chkMenu.Enabled = $true
        $chkLaunch.Enabled = $true
        $details = ($out -split "`r?`n" | Where-Object { $_ -match 'ОШИБКА|ERROR' } | Select-Object -Last 1)
        if (-not $details) { $details = ($out -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -Last 1) }
        [System.Windows.Forms.MessageBox]::Show("Не удалось установить приложение.`n`n$details`n`nПроверьте права доступа к папке и повторите.", $AppName, 'OK', 'Error') | Out-Null
    }
})

$form.Add_FormClosing({
    param($sender, $e)
    if ($script:installing) { $e.Cancel = $true; return }
})

$form.Add_Shown({ $form.Activate() })
[System.Windows.Forms.Application]::Run($form) | Out-Null
exit 0
