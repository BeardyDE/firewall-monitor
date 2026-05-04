import ctypes
import os
import subprocess
import winreg
from pathlib import Path

from .constants import FW_REG_KEY


def _parse_fw_value(val_str: str) -> dict:
    parts = {}
    for part in val_str.split("|"):
        if "=" in part:
            key, _, value = part.partition("=")
            parts[key.strip()] = value.strip()
    return parts


def _normalize_indirect_name(value: str) -> str:
    if not value:
        return value
    normalized = value.strip().replace(", -", ",-")
    normalized = normalized.replace(",  -", ",-")
    if normalized.lower().startswith("@firewallapi.dll,"):
        comma_index = normalized.find(",")
        suffix = normalized[comma_index:]
        return f"@%SystemRoot%\\System32\\FirewallAPI.dll{suffix}"
    return normalized


def resolve_indirect_name(value: str) -> str:
    if not value or not value.startswith("@"):
        return value

    resolver = getattr(ctypes.windll.shlwapi, "SHLoadIndirectString", None)
    if resolver is None:
        return value
    resolver.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
    resolver.restype = ctypes.c_long

    candidates = [value, _normalize_indirect_name(value)]
    seen = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        buf = ctypes.create_unicode_buffer(1024)
        result = resolver(ctypes.c_wchar_p(candidate), buf, len(buf), None)
        if result == 0 and buf.value:
            return buf.value

    return value


def _normalize_app_path(value: str) -> str:
    if not value:
        return ""
    expanded = os.path.expandvars(value.strip().strip('"'))
    return expanded


def is_software_rule(rule: dict) -> bool:
    app_path = _normalize_app_path(rule.get("App", ""))
    return bool(app_path and app_path not in ("*", "System"))


def get_program_name(rule: dict) -> str:
    app_path = rule.get("App", "")
    if app_path:
        stem = Path(app_path).stem.strip()
        if stem:
            return stem
    display_name = rule.get("DisplayName", "").strip()
    if display_name:
        return display_name
    return rule.get("Name", "Unbekannt")


def group_rules_by_program(rules: list, blocked_names=None, new_names=None) -> list:
    blocked_names = blocked_names or set()
    new_names = new_names or set()
    grouped = {}

    for rule in rules:
        program_name = get_program_name(rule)
        group_key = program_name.lower()
        group = grouped.setdefault(
            group_key,
            {
                "Kind": "group",
                "GroupKey": group_key,
                "ProgramName": program_name,
                "DisplayName": program_name,
                "Rules": [],
                "RuleNames": [],
                "Paths": set(),
            },
        )
        group["Rules"].append(rule)
        group["RuleNames"].append(rule.get("Name", ""))
        if rule.get("App"):
            group["Paths"].add(rule["App"])

    result = []
    for group in grouped.values():
        rules_in_group = group["Rules"]
        directions = {rule.get("Direction", "") for rule in rules_in_group}
        actions = {rule.get("Action", "") for rule in rules_in_group}
        profiles = [rule.get("Profile", "") for rule in rules_in_group if rule.get("Profile", "")]
        unique_profiles = sorted(set(profiles))
        blocked_count = sum(1 for name in group["RuleNames"] if name in blocked_names)
        new_count = sum(1 for name in group["RuleNames"] if name in new_names)
        enabled_count = sum(1 for rule in rules_in_group if rule.get("Enabled", True))
        paths = sorted(group["Paths"])

        if directions == {"In"}:
            direction_summary = "In"
        elif directions == {"Out"}:
            direction_summary = "Out"
        else:
            direction_summary = "Both"

        if actions == {"Allow"}:
            action_summary = "Allow"
        elif actions == {"Block"}:
            action_summary = "Block"
        else:
            action_summary = "Mixed"

        result.append(
            {
                "Kind": "group",
                "GroupKey": group["GroupKey"],
                "ProgramName": group["ProgramName"],
                "DisplayName": group["ProgramName"],
                "Name": group["ProgramName"],
                "Direction": direction_summary,
                "Action": action_summary,
                "Enabled": enabled_count > 0,
                "Profile": ", ".join(unique_profiles[:2]) + (" ..." if len(unique_profiles) > 2 else ""),
                "App": paths[0] if len(paths) == 1 else (f"{len(paths)} Pfade" if paths else ""),
                "Svc": "",
                "Raw": "",
                "RuleCount": len(rules_in_group),
                "BlockedCount": blocked_count,
                "NewCount": new_count,
                "EnabledCount": enabled_count,
                "Paths": paths,
                "Rules": rules_in_group,
                "RuleNames": list(group["RuleNames"]),
                "SearchText": " ".join(
                    [group["ProgramName"]] + paths + [rule.get("DisplayName", "") for rule in rules_in_group]
                ).lower(),
            }
        )

    return sorted(result, key=lambda item: (item["ProgramName"].lower(), item["App"].lower()))


def read_rules_fast() -> list:
    rules = []
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            FW_REG_KEY,
            access=winreg.KEY_READ,
        )
    except OSError:
        return rules

    index = 0
    while True:
        try:
            name, data, _ = winreg.EnumValue(key, index)
            index += 1
        except OSError:
            break

        if not isinstance(data, str):
            continue

        parsed = _parse_fw_value(data)
        raw_display_name = parsed.get("Name", name)
        display_name = resolve_indirect_name(raw_display_name)
        rule = {
            "Name": name,
            "DisplayName": display_name,
            "Direction": parsed.get("Dir", "Out"),
            "Action": parsed.get("Action", "Allow"),
            "Enabled": parsed.get("Active", "TRUE").upper() == "TRUE",
            "Profile": parsed.get("Profile", "Any"),
            "App": _normalize_app_path(parsed.get("App", "")),
            "Svc": parsed.get("Svc", ""),
            "Raw": data,
        }
        if is_software_rule(rule):
            rules.append(rule)

    winreg.CloseKey(key)
    return rules


def set_rule_ps(rule_name: str, action: str) -> bool:
    safe_name = rule_name.replace("'", "''")
    command = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"Set-NetFirewallRule -Name '{safe_name}' -Action {action}; 'OK'"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        return "OK" in result.stdout.decode("utf-8", errors="replace")
    except Exception:
        return False
