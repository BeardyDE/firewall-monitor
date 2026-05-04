import os
from pathlib import Path

DATA_DIR = Path(os.getenv("APPDATA", ".")) / "FirewallMonitor"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"
LOG_FILE = DATA_DIR / "activity.log"
DATA_DIR.mkdir(exist_ok=True)
SNAPSHOTS_DIR.mkdir(exist_ok=True)

FW_REG_KEY = (
    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters"
    r"\FirewallPolicy\FirewallRules"
)

C = {
    "bg": "#080810",
    "bg2": "#0F0F1A",
    "bg3": "#161625",
    "bg4": "#1E1E32",
    "bg5": "#26263E",
    "border": "#2A2A48",
    "accent": "#6366F1",
    "accent_dim": "#2D2F8F",
    "accent_h": "#818CF8",
    "green": "#10B981",
    "green_dim": "#064E3B",
    "red": "#EF4444",
    "red_dim": "#7F1D1D",
    "amber": "#F59E0B",
    "amber_dim": "#78350F",
    "cyan": "#06B6D4",
    "cyan_dim": "#164E63",
    "purple": "#A855F7",
    "text": "#E8E8F8",
    "text2": "#8888AA",
    "text3": "#484868",
    "white": "#FFFFFF",
    "row_even": "#0F0F1A",
    "row_odd": "#131322",
    "row_sel": "#1E1E42",
}

FONT_MONO = ("Consolas", 10)
ROW_H = 26

COL_DEFS = [
    ("STATUS", 78, "center"),
    ("SOFTWARE", 330, "w"),
    ("RICHTUNG", 90, "center"),
    ("AKTION", 90, "center"),
    ("PROFIL", 90, "center"),
    ("AKTIV", 52, "center"),
    ("TYP", 72, "center"),
]
