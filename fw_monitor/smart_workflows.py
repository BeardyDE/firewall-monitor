import datetime
import json
import subprocess
from pathlib import Path

from .constants import DATA_DIR


SMART_SNAPSHOT_DIR = DATA_DIR / "smart_snapshots"
SMART_SNAPSHOT_DIR.mkdir(exist_ok=True)


def _ps(command: str, timeout: int = 45) -> tuple[bool, str]:
    wrapped = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", wrapped],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        out = result.stdout.decode("utf-8", errors="replace").strip()
        err = result.stderr.decode("utf-8", errors="replace").strip()
        text = "\n".join([part for part in [out, err] if part]).strip()
        return result.returncode == 0, text
    except Exception as exc:
        return False, str(exc)


def create_pre_action_snapshot(workflow_id: str) -> Path:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    snap_dir = SMART_SNAPSHOT_DIR / f"{workflow_id}_{ts}"
    snap_dir.mkdir(exist_ok=True)

    # Keep backups text-based for robust restore hints and auditability.
    backup_jobs = [
        ("ipconfig_all.txt", "ipconfig /all"),
        ("netsh_winsock.txt", "netsh winsock show catalog"),
        ("services_spooler.txt", "Get-Service spooler | Format-List *"),
        ("event_system_critical.txt", "Get-WinEvent -LogName System -MaxEvents 40 | Select-Object TimeCreated, Id, LevelDisplayName, ProviderName, Message | ConvertTo-Json -Depth 4"),
    ]

    for filename, command in backup_jobs:
        ok, output = _ps(command, timeout=40)
        marker = "OK" if ok else "FAILED"
        (snap_dir / filename).write_text(f"[{marker}]\n{output}\n", encoding="utf-8")

    # Registry export as rollback aid (best effort).
    reg_key = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    reg_file = snap_dir / "explorer_advanced.reg"
    subprocess.run(
        ["reg", "export", reg_key, str(reg_file), "/y"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    manifest = {
        "workflow": workflow_id,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "snapshot_path": str(snap_dir),
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snap_dir


def _workflows() -> dict:
    return {
        "deep_health_check": {
            "title": "Deep Health Check",
            "risk": "low",
            "steps": [
                {
                    "label": "CPU/RAM/Disk Metriken sammeln",
                    "command": "Get-Counter '\\Processor(_Total)\\% Processor Time','\\Memory\\Available MBytes','\\PhysicalDisk(_Total)\\Avg. Disk Queue Length' | Select-Object -ExpandProperty CounterSamples | Select-Object Path, CookedValue | ConvertTo-Json -Depth 4",
                },
                {
                    "label": "Windows Update Events korrelieren",
                    "command": "Get-WinEvent -LogName System -MaxEvents 80 | Where-Object { $_.ProviderName -match 'WindowsUpdate|Service Control Manager|Kernel' } | Select-Object TimeCreated, Id, LevelDisplayName, ProviderName, Message | ConvertTo-Json -Depth 4",
                },
            ],
        },
        "windows11_fixer": {
            "title": "Windows 11 Fixer",
            "risk": "medium",
            "steps": [
                {
                    "label": "Explorer neu starten",
                    "command": "Stop-Process -Name explorer -Force; Start-Sleep -Seconds 1; Start-Process explorer.exe",
                },
                {
                    "label": "Taskleisten-Cache bereinigen",
                    "command": "Remove-Item -Path \"$env:APPDATA\\Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\TaskBar\\*\" -Force -ErrorAction SilentlyContinue",
                },
                {
                    "label": "Kontextmenue auf modern stellen",
                    "command": "reg add \"HKCU\\Software\\Classes\\CLSID\\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\\InprocServer32\" /f /ve",
                },
            ],
        },
        "smart_net": {
            "title": "Smart-Net Diagnose",
            "risk": "low",
            "steps": [
                {
                    "label": "Gateway und DNS pruefen",
                    "command": "Get-NetIPConfiguration | Select-Object InterfaceAlias, IPv4DefaultGateway, DNSServer | ConvertTo-Json -Depth 4",
                },
                {
                    "label": "Internet-Hop Analyse",
                    "command": "Test-NetConnection -ComputerName 1.1.1.1 -TraceRoute -InformationLevel Detailed | ConvertTo-Json -Depth 6",
                },
                {
                    "label": "Paketverlusttest",
                    "command": "Test-Connection -ComputerName 1.1.1.1 -Count 8 | Measure-Object -Property ResponseTime -Average -Maximum -Minimum | ConvertTo-Json",
                },
            ],
        },
        "software_butler": {
            "title": "Software-Butler",
            "risk": "low",
            "steps": [
                {
                    "label": "Verfuegbare Updates ermitteln",
                    "command": "winget upgrade --accept-source-agreements --disable-interactivity",
                },
                {
                    "label": "Unscharfe Restekontrolle",
                    "command": "Get-ChildItem HKCU:\\Software,HKLM:\\Software -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Adobe|Google|Mozilla' } | Select-Object -First 20 Name | ConvertTo-Json",
                },
            ],
        },
        "ghost_repair": {
            "title": "Ghost-Repair",
            "risk": "medium",
            "steps": [
                {
                    "label": "Drucker-Spooler reparieren",
                    "command": "Stop-Service spooler -Force -ErrorAction SilentlyContinue; Remove-Item -Path \"$env:SystemRoot\\System32\\spool\\PRINTERS\\*\" -Force -ErrorAction SilentlyContinue; Start-Service spooler",
                },
                {
                    "label": "DNS Cache leeren",
                    "command": "Clear-DnsClientCache",
                },
                {
                    "label": "Winsock Reset",
                    "command": "netsh winsock reset",
                },
            ],
        },
    }


def list_workflows() -> list[dict]:
    items = []
    for key, wf in _workflows().items():
        items.append({"id": key, "title": wf["title"], "risk": wf["risk"], "steps": len(wf["steps"])})
    return items


def run_workflow(workflow_id: str, dry_run: bool, event_callback):
    workflows = _workflows()
    workflow = workflows.get(workflow_id)
    if not workflow:
        raise ValueError(f"Unbekannter Workflow: {workflow_id}")

    snap_path = create_pre_action_snapshot(workflow_id)
    event_callback({"type": "snapshot", "path": str(snap_path), "workflow": workflow["title"]})

    steps = workflow["steps"]
    total = len(steps)

    for index, step in enumerate(steps, start=1):
        percent = int(((index - 1) / total) * 100)
        event_callback({
            "type": "step_start",
            "label": step["label"],
            "index": index,
            "total": total,
            "percent": percent,
        })

        if dry_run:
            event_callback({"type": "output", "text": f"[DRY RUN] {step['command']}"})
            event_callback({"type": "step_done", "index": index, "total": total, "percent": int((index / total) * 100)})
            continue

        ok, output = _ps(step["command"], timeout=90)
        if output:
            event_callback({"type": "output", "text": output})

        if not ok:
            event_callback({
                "type": "error",
                "label": step["label"],
                "index": index,
                "total": total,
                "percent": int(((index - 1) / total) * 100),
            })
            return

        event_callback({"type": "step_done", "index": index, "total": total, "percent": int((index / total) * 100)})

    event_callback({"type": "complete", "workflow": workflow["title"], "percent": 100})


def import_snapshot_registry(snapshot_path: str) -> tuple[bool, str]:
    reg_file = Path(snapshot_path) / "explorer_advanced.reg"
    if not reg_file.exists():
        return False, "Registry-Backup nicht gefunden."
    try:
        result = subprocess.run(
            ["reg", "import", str(reg_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        out = result.stdout.decode("utf-8", errors="replace").strip()
        err = result.stderr.decode("utf-8", errors="replace").strip()
        text = "\n".join([part for part in [out, err] if part])
        return result.returncode == 0, text or "Import ausgefuehrt."
    except Exception as exc:
        return False, str(exc)
