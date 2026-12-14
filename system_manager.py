"""System management helpers for Windows.

This module intentionally uses stdlib + PowerShell commands so the draft can run
without third-party packages. Some actions require elevated privileges.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
import re
import ctypes


CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass
class CommandResult:
    ok: bool
    output: str
    error: str = ""
    code: int = 0
    raw_output: str = ""
    raw_error: str = ""


def _mojibake_score(text: str) -> int:
    score = 0
    for ch in text:
        o = ord(ch)
        if 0x0410 <= o <= 0x044F or o == 0x0401 or o == 0x0451:
            score += 2
        elif ch.isascii() and (ch.isalnum() or ch in " \t\r\n.,:;!?()-_/\\[]{}\"'@#%+=*<>|"):
            score += 1
        elif 0x00C0 <= o <= 0x00FF or 0x2500 <= o <= 0x259F:
            score -= 3
        elif 0x0400 <= o <= 0x04FF:
            score -= 1  # rare Cyrillic symbols often appear in mojibake
    return score


def _decode_bytes(data: bytes | None) -> str:
    if not data:
        return ""
    # Prefer UTF-8 (we request UTF-8 from PowerShell). Only fall back for legacy output.
    for enc in ("utf-8", "utf-8-sig"):
        try:
            text = data.decode(enc)
        except Exception:
            continue
        # Valid UTF-8, but sometimes legacy bytes can be mis-decoded; sanity check.
        if "\ufffd" not in text:
            return text

    candidates: list[tuple[int, str]] = []
    for enc in ("cp1251", "cp866", "mbcs"):
        try:
            text = data.decode(enc)
        except Exception:
            continue
        candidates.append((_mojibake_score(text), text))
        # Common mojibake: cp866 bytes decoded as cp1251. Try to repair.
        if enc == "cp1251":
            try:
                repaired = text.encode("cp1251").decode("cp866")
                candidates.append((_mojibake_score(repaired) + 1, repaired))
            except Exception:
                pass
    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]
    return data.decode("utf-8", errors="replace")


def _decode_clixml_errors(text: str) -> str:
    """Extract human-readable messages from PowerShell CLIXML stderr.

    PowerShell -EncodedCommand writes error records as CLIXML, e.g.
    <S S="Error">Get-Process : Cannot find ..._x000D__x000A_</S>
    Without this the UI only sees the generic "PowerShell error".
    """
    body = text.split("#< CLIXML", 1)[1]
    parts = re.findall(r'<S S="Error">(.*?)</S>', body, flags=re.S)
    if not parts:
        return ""
    lines: list[str] = []
    for part in parts:
        line = (
            part.replace("_x000D_", "")
            .replace("_x000A_", "\n")
            .replace("_x0009_", "\t")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&quot;", '"')
            .replace("&apos;", "'")
            .replace("&amp;", "&")
        )
        line = line.strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _clean_stream(text: str) -> str:
    # PowerShell may emit CLIXML progress/error records in stderr.
    text = text.strip()
    if "#< CLIXML" in text:
        pre = text.split("#< CLIXML", 1)[0].strip()
        extracted = _decode_clixml_errors(text)
        if pre and extracted:
            return pre + "\n" + extracted
        return pre or extracted
    return text


def _run(cmd: list[str], timeout: int = 20) -> CommandResult:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=False,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        raw_out = _decode_bytes(proc.stdout)
        raw_err = _decode_bytes(proc.stderr)
        return CommandResult(
            ok=proc.returncode == 0,
            output=_clean_stream(raw_out),
            error=_clean_stream(raw_err),
            code=proc.returncode,
            raw_output=raw_out,
            raw_error=raw_err,
        )
    except FileNotFoundError as e:
        return CommandResult(False, "", f"Command not found: {e}", 127)
    except subprocess.TimeoutExpired:
        return CommandResult(False, "", "Command timed out", 124)
    except Exception as e:  # pragma: no cover - defensive
        return CommandResult(False, "", str(e), 1)


_PS_PREFIX = (
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
    "$OutputEncoding=[System.Text.Encoding]::UTF8; "
    "$ErrorActionPreference='Stop'; "
    "$ProgressPreference='SilentlyContinue'; "
)


def run_powershell(script: str, timeout: int = 25) -> CommandResult:
    return _run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            _PS_PREFIX + script,
        ],
        timeout=timeout,
    )


def get_base_dir() -> Path:
    """Folder for logs/config: next to the EXE when frozen, else next to this file."""
    if getattr(sys, "frozen", False):
        try:
            return Path(sys.executable).resolve().parent
        except Exception:
            pass
    return Path(__file__).resolve().parent


DEBUG_LOG_NAME = "pc_control_center_debug.log"


def _log_debug(message: str) -> None:
    """Best-effort technical log for troubleshooting PowerShell/JSON issues."""
    try:
        path = get_base_dir() / DEBUG_LOG_NAME
        if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
            try:
                path.unlink()
            except Exception:
                pass
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {message}\n")
    except Exception:
        pass


def _ps_json(script: str, timeout: int = 25) -> tuple[bool, Any, str]:
    # Run script in a subexpression so multi-statement scripts work reliably,
    # and always produce JSON (including empty arrays). Use -EncodedCommand to
    # avoid quoting issues with $_, quotes, and newlines.
    import base64

    script = script.strip()
    wrapped = (
        "$__r = @(& { " + script + " }); "
        "$__json = if (@($__r).Count -eq 0) { '[]' } "
        "else { @($__r) | ConvertTo-Json -Depth 6 -Compress }; "
        "[Console]::Out.Write($__json)"
    )
    full = _PS_PREFIX + wrapped
    encoded = base64.b64encode(full.encode("utf-16-le")).decode("ascii")
    res = _run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-OutputFormat",
            "Text",
            "-EncodedCommand",
            encoded,
        ],
        timeout=timeout,
    )
    if not res.ok:
        err_text = res.error or res.output or "PowerShell error"
        raw_err = getattr(res, "raw_error", "") or res.error
        raw_out = getattr(res, "raw_output", "") or res.output
        _log_debug(
            "PS FAILURE (code={})\nSCRIPT:\n{}\nSTDERR:\n{}\nSTDOUT:\n{}".format(
                res.code, script[:4000], raw_err[:4000], raw_out[:2000]
            )
        )
        return False, None, err_text
    text = res.output.strip().lstrip("\ufeff")
    if not text:
        return True, [], ""
    try:
        return True, json.loads(text), ""
    except json.JSONDecodeError:
        # Sometimes PowerShell emits warnings before JSON; try to salvage JSON tail.
        for i, ch in enumerate(text):
            if ch in "[{":
                try:
                    return True, json.loads(text[i:]), ""
                except json.JSONDecodeError:
                    break
        _log_debug(f"PS JSON PARSE FAILURE\nSCRIPT:\n{script[:2000]}\nOUTPUT:\n{text[:2000]}")
        return False, None, f"Failed to parse JSON: {text[:200]}"


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def get_system_overview() -> dict[str, Any]:
    info: dict[str, Any] = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "hostname": platform.node(),
        "user": os.environ.get("USERNAME") or os.environ.get("USER") or "",
        "python": sys.version.split()[0],
    }

    ok, data, err = _ps_json(
        "$os=Get-CimInstance Win32_OperatingSystem;"
        "$cs=Get-CimInstance Win32_ComputerSystem;"
        "$cpu=Get-CimInstance Win32_Processor | Select-Object -First 1;"
        "$cpuLoad=(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average;"
        "[pscustomobject]@{"
        "OsName=$os.Caption;"
        "OsVersion=$os.Version;"
        "Build=$os.BuildNumber;"
        "LastBoot=$os.LastBootUpTime.ToString('yyyy-MM-dd HH:mm:ss');"
        "TotalRamGB=[math]::Round($os.TotalVisibleMemorySize/1MB,2);"
        "FreeRamGB=[math]::Round($os.FreePhysicalMemory/1MB,2);"
        "CpuName=$cpu.Name;"
        "CpuCores=$cpu.NumberOfCores;"
        "CpuLogical=$cpu.NumberOfLogicalProcessors;"
        "CpuLoad=[math]::Round([double]($cpuLoad),1);"
        "ProcessCount=@(Get-Process).Count;"
        "}"
    )
    if ok and isinstance(data, dict):
        info.update(data)
        try:
            total = float(data.get("TotalRamGB") or 0)
            free = float(data.get("FreeRamGB") or 0)
            used = max(0.0, total - free)
            info["UsedRamGB"] = round(used, 2)
            info["RamPercent"] = round((used / total * 100), 1) if total else 0.0
        except Exception:
            pass
    else:
        info["overview_error"] = err

    ok, disks, err = _ps_json(
        "Get-CimInstance Win32_LogicalDisk -Filter \"DriveType=3\" | "
        "Select-Object DeviceID, VolumeName, "
        "@{N='SizeGB';E={[math]::Round($_.Size/1GB,2)}}, "
        "@{N='FreeGB';E={[math]::Round($_.FreeSpace/1GB,2)}}"
    )
    info["disks"] = _as_list(disks) if ok else []
    if not ok:
        info["disks_error"] = err

    return info


def list_processes(limit: int = 200) -> list[dict[str, Any]]:
    ok, data, err = _ps_json(
        "Get-Process | Sort-Object CPU -Descending | "
        f"Select-Object -First {int(limit)} "
        "Id, ProcessName, CPU, @{N='MemoryMB';E={[math]::Round($_.WorkingSet64/1MB,1)}}, "
        "StartTime, Path"
    )
    if not ok:
        return [{"error": err}]
    items = _as_list(data)
    # Normalize StartTime for JSON friendliness
    for item in items:
        st = item.get("StartTime")
        if hasattr(st, "isoformat"):
            item["StartTime"] = st.isoformat()
        item["CPU"] = round(float(item.get("CPU") or 0), 1)
    return items


def list_windows() -> list[dict[str, Any]]:
    ok, data, err = _ps_json(
        "Get-Process | Where-Object { $_.MainWindowTitle } | "
        "Sort-Object ProcessName | "
        "Select-Object Id, ProcessName, MainWindowTitle, "
        "@{N='MemoryMB';E={[math]::Round($_.WorkingSet64/1MB,1)}}"
    )
    if not ok:
        return [{"error": err}]
    return _as_list(data)


def kill_process(pid: int) -> CommandResult:
    if not isinstance(pid, int) or pid <= 0:
        return CommandResult(False, "", "Invalid PID")
    return run_powershell(f"Stop-Process -Id {pid} -Force -ErrorAction Stop; 'OK'")


def start_process(command: str) -> CommandResult:
    if not command or not command.strip():
        return CommandResult(False, "", "Empty command")
    # Use Start-Process for GUI apps/commands.
    safe = command.replace("'", "''")
    return run_powershell(f"Start-Process -FilePath '{safe}'; 'OK'", timeout=15)


def list_startup_apps() -> list[dict[str, Any]]:
    script = r"""
    $items = @()
    $runKeys = @(
      'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run',
      'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run',
      'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run'
    )
    foreach ($k in $runKeys) {
      if (Test-Path $k) {
        $props = Get-ItemProperty -Path $k
        $props.PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' } | ForEach-Object {
          $items += [pscustomobject]@{ Name=$_.Name; Command=[string]$_.Value; Source=$k; Type='Registry' }
        }
      }
    }
    $startup = [Environment]::GetFolderPath('Startup')
    if (Test-Path $startup) {
      Get-ChildItem -Path $startup -File -ErrorAction SilentlyContinue | ForEach-Object {
        $items += [pscustomobject]@{ Name=$_.BaseName; Command=$_.FullName; Source='StartupFolder'; Type='Folder' }
      }
    }
    $items | Sort-Object Name -Unique
    """
    ok, data, err = _ps_json(script)
    if not ok:
        return [{"error": err}]
    return _as_list(data)


def add_startup_app(name: str, command: str, scope: str = "user") -> CommandResult:
    name = (name or "").strip()
    command = (command or "").strip()
    if not name or not command:
        return CommandResult(False, "", "Укажите имя и команду/путь")
    if scope not in ("user", "machine"):
        return CommandResult(False, "", "Неверная область")
    key = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" if scope == "user" else r"HKLM:\Software\Microsoft\Windows\CurrentVersion\Run"
    safe_name = name.replace("'", "''")
    safe_cmd = command.replace("'", "''")
    ps = (
        f"$k='{key}'; if (!(Test-Path $k)) {{ New-Item -Path $k -Force | Out-Null }}; "
        f"New-ItemProperty -Path $k -Name '{safe_name}' -Value '{safe_cmd}' -PropertyType String -Force | Out-Null; 'OK'"
    )
    return run_powershell(ps, timeout=20)


def remove_startup_app(name: str, source: str) -> CommandResult:
    name = (name or "").strip()
    source = (source or "").strip()
    if not name or not source:
        return CommandResult(False, "", "Не указано имя или источник")
    safe_name = name.replace("'", "''")
    safe_source = source.replace("'", "''")
    if source == "StartupFolder":
        ps = (
            "$p=[Environment]::GetFolderPath('Startup'); "
            f"$f=Get-ChildItem -Path $p -File -ErrorAction SilentlyContinue | Where-Object {{ $_.BaseName -eq '{safe_name}' }} | Select-Object -First 1; "
            "if ($null -eq $f) { throw 'Файл автозагрузки не найден' }; "
            "Remove-Item -LiteralPath $f.FullName -Force; 'OK'"
        )
    else:
        ps = (
            f"$k='{safe_source}'; if (!(Test-Path $k)) {{ throw 'Ключ реестра не найден' }}; "
            f"Remove-ItemProperty -Path $k -Name '{safe_name}' -ErrorAction Stop; 'OK'"
        )
    return run_powershell(ps, timeout=20)


def list_services(limit: int = 250) -> list[dict[str, Any]]:
    ok, data, err = _ps_json(
        "Get-Service | Sort-Object Status, DisplayName | "
        f"Select-Object -First {int(limit)} Name, DisplayName, Status, StartType"
    )
    if not ok:
        return [{"error": err}]
    items = _as_list(data)
    status_map = {
        "1": "Остановлена", "Stopped": "Остановлена",
        "2": "Запускается", "StartPending": "Запускается",
        "3": "Останавливается", "StopPending": "Останавливается",
        "4": "Работает", "Running": "Работает",
        "5": "Продолжается", "ContinuePending": "Продолжается",
        "6": "Приостанавливается", "PausePending": "Приостанавливается",
        "7": "Приостановлена", "Paused": "Приостановлена",
    }
    start_map = {
        "0": "Отключена", "Disabled": "Отключена",
        "1": "Загрузка", "Boot": "Загрузка",
        "2": "Система", "System": "Система",
        "3": "Авто", "Automatic": "Авто", "Auto": "Авто",
        "4": "Вручную", "Manual": "Вручную",
    }
    for item in items:
        if "error" in item:
            continue
        status = str(item.get("Status", "")).strip()
        start = str(item.get("StartType", "")).strip()
        item["Status"] = status_map.get(status, status)
        item["StartType"] = start_map.get(start, start)
    return items


def set_service(name: str, action: str) -> CommandResult:
    if not name or not name.strip():
        return CommandResult(False, "", "Empty service name")
    action = action.lower().strip()
    safe = name.replace("'", "''")
    if action == "start":
        cmd = f"Start-Service -Name '{safe}' -ErrorAction Stop; 'OK'"
    elif action == "stop":
        cmd = f"Stop-Service -Name '{safe}' -Force -ErrorAction Stop; 'OK'"
    elif action == "restart":
        cmd = f"Restart-Service -Name '{safe}' -Force -ErrorAction Stop; 'OK'"
    else:
        return CommandResult(False, "", "Unsupported action")
    return run_powershell(cmd, timeout=40)


def get_network_info() -> dict[str, Any]:
    ok, adapters, err = _ps_json(
        "Get-NetIPConfiguration | Select-Object InterfaceAlias, InterfaceDescription, "
        "@{N='IPv4';E={$_.IPv4Address.IPAddress}}, "
        "@{N='IPv6';E={$_.IPv6Address.IPAddress}}, "
        "@{N='DNSServer';E={$_.DnsServer.ServerAddresses}}"
    )
    result: dict[str, Any] = {"adapters": _as_list(adapters) if ok else []}
    if not ok:
        result["adapters_error"] = err

    ipconfig = _run(["ipconfig", "/all"], timeout=20)
    result["ipconfig_ok"] = ipconfig.ok
    result["ipconfig"] = ipconfig.output if ipconfig.ok else ipconfig.error
    return result


def quick_action(action: str) -> CommandResult:
    action = action.lower().strip()
    commands = {
        "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
        "shutdown": ["shutdown", "/s", "/t", "0"],
        "restart": ["shutdown", "/r", "/t", "0"],
        "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    }
    if action not in commands:
        return CommandResult(False, "", f"Unknown action: {action}")
    # Sleep/lock may return before completing; that's expected.
    return _run(commands[action], timeout=10)


def open_settings(page: str = "") -> CommandResult:
    page = (page or "").strip()
    uri = f"ms-settings:{page}" if page else "ms-settings:"
    return _run(["cmd", "/c", "start", "", uri], timeout=10)



APP_LOG_NAME = "pc_control_center.log"


def get_app_log_path(project_dir: str | Path | None = None) -> Path:
    base = Path(project_dir).resolve() if project_dir else get_base_dir()
    return base / APP_LOG_NAME


def log_event(message: str, project_dir: str | Path | None = None, level: str = "INFO") -> None:
    try:
        path = get_app_log_path(project_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] [{level}] {message}\n")
    except Exception:
        pass


def read_app_log(project_dir: str | Path | None = None, limit: int = 200) -> str:
    path = get_app_log_path(project_dir)
    if not path.exists():
        return "Лог пока пуст."
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max(1, limit):])
    except Exception as e:
        return f"Не удалось прочитать лог: {e}"


DEBUG_LOG_FILE = "pc_control_center_debug.log"
CRASH_LOG_FILE = "pc_control_center_crash.log"


def get_debug_log_path(project_dir: str | Path | None = None) -> Path:
    base = Path(project_dir).resolve() if project_dir else get_base_dir()
    return base / DEBUG_LOG_FILE


def get_crash_log_path(project_dir: str | Path | None = None) -> Path:
    base = Path(project_dir).resolve() if project_dir else get_base_dir()
    return base / CRASH_LOG_FILE


def _read_log_tail(path: Path, limit: int) -> str:
    if not path.exists():
        return "Лог пока пуст."
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines:
            return "Лог пока пуст."
        return "\n".join(lines[-max(1, limit):])
    except Exception as e:
        return f"Не удалось прочитать лог: {e}"


def read_debug_log(project_dir: str | Path | None = None, limit: int = 400) -> str:
    """Technical log: raw PowerShell scripts, stderr/stdout and JSON failures."""
    return _read_log_tail(get_debug_log_path(project_dir), limit)


def read_crash_log(project_dir: str | Path | None = None, limit: int = 400) -> str:
    """Crash log written by main.py when the app fails to start or raises."""
    return _read_log_tail(get_crash_log_path(project_dir), limit)


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_process_details(pid: int) -> dict[str, Any]:
    safe_pid = int(pid)
    ps = rf"""
    $ErrorActionPreference='SilentlyContinue'
    $p = Get-CimInstance Win32_Process -Filter "ProcessId={safe_pid}" | Select-Object -First 1
    if ($null -eq $p) {{
      [pscustomobject]@{{ Error='Процесс не найден или уже завершён' }}
      return
    }}
    $owner = ''
    try {{
      $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue
      if ($o -and $o.ReturnValue -eq 0) {{ $owner = "$($o.Domain)\$($o.User)" }}
    }} catch {{}}
    $proc = $null
    try {{ $proc = Get-Process -Id {safe_pid} -ErrorAction SilentlyContinue }} catch {{}}
    $created = ''
    try {{
      if ($p.CreationDate) {{
        $created = [Management.ManagementDateTimeConverter]::ToDateTime($p.CreationDate).ToString('yyyy-MM-dd HH:mm:ss')
      }}
    }} catch {{}}
    $handles = $null
    $ws = $null
    try {{
      if ($proc) {{
        $handles = $proc.HandleCount
        $ws = [math]::Round($proc.WorkingSet64/1MB,1)
      }}
    }} catch {{}}
    [pscustomobject]@{{
      Id=$p.ProcessId
      Name=$p.Name
      Path=[string]$p.ExecutablePath
      CommandLine=[string]$p.CommandLine
      CreationDate=$created
      ParentProcessId=$p.ParentProcessId
      Threads=$p.ThreadCount
      Handles=$handles
      WorkingSetMB=$ws
      Owner=$owner
    }}
    """
    ok, data, err = _ps_json(ps, timeout=20)
    if not ok or not isinstance(data, dict):
        return {"error": err or "Не удалось получить детали процесса"}
    if data.get("Error"):
        return {"error": str(data.get("Error"))}
    return data


def kill_process_tree(pid: int) -> CommandResult:
    safe_pid = int(pid)
    return run_powershell(f"taskkill /PID {safe_pid} /T /F", timeout=20)


def open_process_location(pid: int) -> CommandResult:
    details = get_process_details(pid)
    path = str(details.get("Path") or "").strip()
    if not path:
        return CommandResult(False, "", "Путь к файлу процесса недоступен")
    p = Path(path)
    if not p.exists():
        return CommandResult(False, "", f"Файл не найден: {path}")
    return _run(["explorer.exe", "/select,", str(p)], timeout=10)


def get_service_details(name: str) -> dict[str, Any]:
    safe = (name or "").replace("'", "''")
    ps = rf"""
    $ErrorActionPreference='SilentlyContinue'
    $s = Get-CimInstance Win32_Service -Filter "Name='{safe}'" | Select-Object -First 1
    if ($null -eq $s) {{
      [pscustomobject]@{{ Error='Служба не найдена' }}
      return
    }}
    [pscustomobject]@{{
      Name=$s.Name
      DisplayName=$s.DisplayName
      State=$s.State
      StartMode=$s.StartMode
      PathName=[string]$s.PathName
      StartName=[string]$s.StartName
      ProcessId=$s.ProcessId
      Description=[string]$s.Description
    }}
    """
    ok, data, err = _ps_json(ps, timeout=20)
    if not ok or not isinstance(data, dict):
        return {"error": err or "Не удалось получить детали службы"}
    if data.get("Error"):
        return {"error": str(data.get("Error"))}
    return data


def set_service_startup(name: str, mode: str) -> CommandResult:
    name = (name or "").strip()
    mode = (mode or "").strip().lower()
    mapping = {
        "auto": "Automatic",
        "automatic": "Automatic",
        "manual": "Manual",
        "disabled": "Disabled",
    }
    if name == "":
        return CommandResult(False, "", "Не указана служба")
    if mode not in mapping:
        return CommandResult(False, "", "Режим: auto/manual/disabled")
    safe = name.replace("'", "''")
    ps = f"Set-Service -Name '{safe}' -StartupType {mapping[mode]}; 'OK'"
    return run_powershell(ps, timeout=20)


def create_scheduled_task_once(name: str, command: str, run_at: datetime) -> CommandResult:
    name = (name or "").strip()
    command = (command or "").strip()
    if not name or not command:
        return CommandResult(False, "", "Укажите имя задачи и команду")
    if run_at <= datetime.now():
        return CommandResult(False, "", "Время должно быть в будущем")
    date_s = run_at.strftime("%d.%m.%Y")  # Windows schtasks expects local format; /SD accepts locale; use PowerShell for reliability
    time_s = run_at.strftime("%H:%M")
    safe_name = name.replace("'", "''")
    safe_cmd = command.replace("'", "''")
    safe_date = run_at.strftime("yyyy-MM-dd HH:mm:ss")
    # Use Register-ScheduledTask for reliable datetime handling
    ps = f"""
    $name='{safe_name}'
    $cmd='{safe_cmd}'
    $dt=[datetime]::ParseExact('{run_at.strftime('%Y-%m-%d %H:%M:%S')}','yyyy-MM-dd HH:mm:ss',$null)
    $exe='powershell.exe'
    $arg="-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"& {{ {safe_cmd.replace('`','``').replace('"','`"')} }}; exit $LASTEXITCODE`""
    # Better: run through cmd /c for general commands
    $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c $($cmd.Replace('"','`"'))"
    $trigger = New-ScheduledTaskTrigger -Once -At $dt
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable:$false
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    'OK'
    """
    return run_powershell(ps, timeout=30)


def create_scheduled_task(name: str, command: str, when: str = "ONLOGON") -> CommandResult:
    name = (name or "").strip()
    command = (command or "").strip()
    when = (when or "ONLOGON").strip().upper()
    if not name or not command:
        return CommandResult(False, "", "Укажите имя задачи и команду")
    allowed = {"ONLOGON", "DAILY", "HOURLY"}
    if when not in allowed:
        return CommandResult(False, "", f"Поддерживаемые триггеры: {', '.join(sorted(allowed))}")
    safe_name = name.replace('"', '`"')
    safe_cmd = command.replace("'", "''")
    ps = f"""
    $name='{safe_name}'
    $cmd='{safe_cmd}'
    $trigger = switch ('{when}') {{ 'ONLOGON' {{ New-ScheduledTaskTrigger -AtLogOn }} 'DAILY' {{ New-ScheduledTaskTrigger -Daily -At 09:00 }} 'HOURLY' {{ $t=New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddHours(1); $t.RepetitionInterval='PT1H'; $t }} default {{ New-ScheduledTaskTrigger -AtLogOn }} }}
    $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c $($cmd.Replace('"','`"'))"
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Force | Out-Null
    'OK'
    """
    return run_powershell(ps, timeout=30)


def delete_scheduled_task(name: str) -> CommandResult:
    full = (name or "").strip()
    if not full:
        return CommandResult(False, "", "Укажите имя задачи")
    safe = full.replace('"', '`"')
    return run_powershell(f'schtasks /Delete /TN "{safe}" /F', timeout=20)


def run_scheduled_task_now(name: str) -> CommandResult:
    task_path, task_name = _split_task_full(name)
    if not task_name:
        return CommandResult(False, "", "Укажите имя задачи")
    safe_name = task_name.replace("'", "''")
    safe_path = task_path.replace("'", "''")
    ps = f"Start-ScheduledTask -TaskName '{safe_name}'"
    if safe_path:
        ps += f" -TaskPath '{safe_path}'"
    ps += " -ErrorAction Stop; 'OK'"
    return run_powershell(ps, timeout=30)


def set_scheduled_task_enabled(name: str, enabled: bool) -> CommandResult:
    task_path, task_name = _split_task_full(name)
    if not task_name:
        return CommandResult(False, "", "Укажите имя задачи")
    safe_name = task_name.replace("'", "''")
    safe_path = task_path.replace("'", "''")
    cmd = "Enable-ScheduledTask" if enabled else "Disable-ScheduledTask"
    ps = f"{cmd} -TaskName '{safe_name}'"
    if safe_path:
        ps += f" -TaskPath '{safe_path}'"
    ps += " -ErrorAction Stop | Out-Null; 'OK'"
    return run_powershell(ps, timeout=30)


def _split_task_full(name: str) -> tuple[str, str]:
    """Split a full task path like '\\Folder\\Task' into (path, name)."""
    n = (name or "").strip()
    if not n:
        return "", ""
    if n.startswith("\\"):
        idx = n.rfind("\\")
        if idx > 0:
            return n[: idx + 1], n[idx + 1:]
        return "\\", n[1:]
    return "", n


def get_scheduled_task_info(name: str) -> dict[str, Any]:
    task_path, task_name = _split_task_full(name)
    if not task_name:
        return {"error": "Не указано имя задачи"}
    safe_name = task_name.replace("'", "''")
    safe_path = task_path.replace("'", "''")
    ps = rf"""
    $ErrorActionPreference='SilentlyContinue'
    $taskName='{safe_name}'
    $taskPath='{safe_path}'
    if ($taskPath) {{
      $t = Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction SilentlyContinue | Select-Object -First 1
      $i = Get-ScheduledTaskInfo -TaskName $taskName -TaskPath $taskPath -ErrorAction SilentlyContinue
    }} else {{
      $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue | Select-Object -First 1
      $i = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
    }}
    if ($null -eq $t) {{
      [pscustomobject]@{{ Error='Задача не найдена' }}
      return
    }}
    $last=''; $next=''; $code=''
    if ($i) {{
      if ($i.LastRunTime) {{ $last = $i.LastRunTime.ToString('yyyy-MM-dd HH:mm:ss') }}
      if ($i.NextRunTime) {{ $next = $i.NextRunTime.ToString('yyyy-MM-dd HH:mm:ss') }}
      $code = [string]$i.LastTaskResult
    }}
    $actions = ''
    try {{
      $actions = (@($t.Actions) | ForEach-Object {{
        $exe = [string]$_.Execute
        $arg = [string]$_.Arguments
        $clsId = [string]$_.ClassId
        $data = [string]$_.Data
        if ($exe) {{ ($exe + ' ' + $arg).Trim() }}
        elseif ($clsId) {{ ('COM handler: ' + $clsId + ' ' + $data).Trim() }}
        else {{ '' }}
      }} | Where-Object {{ $_ }}) -join '; '
    }} catch {{}}
    [pscustomobject]@{{
      TaskName=$t.TaskName
      TaskPath=$t.TaskPath
      State=[string]$t.State
      Description=[string]$t.Description
      LastRunTime=$last
      NextRunTime=$next
      LastTaskResult=$code
      Actions=$actions
    }}
    """
    ok, data, err = _ps_json(ps, timeout=20)
    if not ok or not isinstance(data, dict):
        return {"error": err or "Не удалось получить детали задачи"}
    if data.get("Error"):
        return {"error": str(data.get("Error"))}
    return data


def list_scheduled_tasks(limit: int = 250) -> list[dict[str, Any]]:
    # enriched
    ps = f"""
    Get-ScheduledTask | Sort-Object TaskName | Select-Object -First {int(limit)} |
      ForEach-Object {{
        $i = $null; try {{ $i = Get-ScheduledTaskInfo -TaskName $_.TaskName -TaskPath $_.TaskPath -ErrorAction SilentlyContinue }} catch {{}}
        [pscustomobject]@{{
          TaskName=$_.TaskName
          TaskPath=$_.TaskPath
          State=[string]$_.State
          Description=[string]$_.Description
          LastRunTime=if($i -and $i.LastRunTime){{ $i.LastRunTime.ToString('yyyy-MM-dd HH:mm:ss') }} else {{''}}
          NextRunTime=if($i -and $i.NextRunTime){{ $i.NextRunTime.ToString('yyyy-MM-dd HH:mm:ss') }} else {{''}}
          LastTaskResult=if($i){{ [string]$i.LastTaskResult }} else {{''}}
        }}
      }}
    """
    ok, data, err = _ps_json(ps, timeout=35)
    if not ok:
        return [{"error": err}]
    return _as_list(data)


def cleanup_temp_files() -> CommandResult:
    ps = r"""
    $paths = @($env:TEMP, "$env:SystemRoot\Temp") | Where-Object { $_ -and (Test-Path $_) }
    $deleted = 0; $failed = 0; $bytes = 0
    foreach ($root in $paths) {
      Get-ChildItem -LiteralPath $root -Force -ErrorAction SilentlyContinue | ForEach-Object {
        try {
          $size = if ($_.PSIsContainer) { (Get-ChildItem -LiteralPath $_.FullName -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum } else { $_.Length }
          Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction Stop
          $deleted++; if ($size) { $bytes += [long]$size }
        } catch { $failed++ }
      }
    }
    [pscustomobject]@{ Deleted=$deleted; Failed=$failed; BytesFreed=[long]$bytes }
    """
    ok, data, err = _ps_json(ps, timeout=120)
    if not ok or not isinstance(data, dict):
        return CommandResult(False, "", err or "Ошибка очистки")
    mb = round(float(data.get("BytesFreed", 0) or 0) / 1024 / 1024, 1)
    return CommandResult(True, f"Удалено: {data.get('Deleted',0)}, ошибок: {data.get('Failed',0)}, освобождено: {mb} MB")


def empty_recycle_bin() -> CommandResult:
    ps = "Clear-RecycleBin -Force -ErrorAction SilentlyContinue; 'OK'"
    return run_powershell(ps, timeout=120)


def flush_dns() -> CommandResult:
    return _run(["ipconfig", "/flushdns"], timeout=20)


def get_network_connections(limit: int = 100) -> list[dict[str, Any]]:
    ps = f"""
    Get-NetTCPConnection -ErrorAction SilentlyContinue | Sort-Object State,LocalPort | Select-Object -First {int(limit)} |
      ForEach-Object {{
        $pname=''
        try {{ $pname=(Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName }} catch {{}}
        [pscustomobject]@{{
          LocalAddress=$_.LocalAddress; LocalPort=$_.LocalPort; RemoteAddress=$_.RemoteAddress; RemotePort=$_.RemotePort;
          State=[string]$_.State; OwningProcess=$_.OwningProcess; ProcessName=$pname
        }}
      }}
    """
    ok, data, err = _ps_json(ps, timeout=25)
    if not ok:
        return [{"error": err}]
    return _as_list(data)


def ping_host(host: str) -> CommandResult:
    host = (host or "").strip()
    if not host:
        return CommandResult(False, "", "Укажите хост")
    if not re.fullmatch(r"[A-Za-z0-9\.\-:]+", host):
        return CommandResult(False, "", "Недопустимый хост")
    return _run(["ping", "-n", "4", host], timeout=30)

def export_snapshot(path: str | Path) -> CommandResult:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "created_at": datetime.now().isoformat(),
        "overview": get_system_overview(),
        "windows": list_windows(),
        "processes": list_processes(limit=120),
        "startup": list_startup_apps(),
        "services": list_services(limit=120),
        "network": get_network_info(),
    }
    try:
        target.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        return CommandResult(True, str(target))
    except Exception as e:
        return CommandResult(False, "", str(e))



def get_project_transfer_info(project_dir: str | Path) -> dict[str, Any]:
    p = Path(project_dir).resolve()
    files = []
    total = 0
    for f in p.rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts:
            size = f.stat().st_size
            total += size
            files.append({"path": str(f.relative_to(p)), "size": size})
    return {
        "project_dir": str(p),
        "file_count": len(files),
        "total_bytes": total,
        "files": files,
    }
