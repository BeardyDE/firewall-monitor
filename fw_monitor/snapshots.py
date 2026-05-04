import datetime
import json
from pathlib import Path

from .constants import SNAPSHOTS_DIR
from .utils import now_str


def save_snapshot(rules: list, label: str = "") -> Path:
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = SNAPSHOTS_DIR / f"snapshot_{timestamp}.json"
    path.write_text(
        json.dumps(
            {
                "timestamp": now_str(),
                "label": label or f"Snapshot {timestamp}",
                "count": len(rules),
                "rules": rules,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def list_snapshots() -> list:
    snapshots = []
    for snap_file in sorted(SNAPSHOTS_DIR.glob("snapshot_*.json"), reverse=True):
        try:
            data = json.loads(snap_file.read_text(encoding="utf-8"))
            snapshots.append(
                {
                    "path": snap_file,
                    "timestamp": data["timestamp"],
                    "label": data.get("label", snap_file.stem),
                    "count": data.get("count", 0),
                }
            )
        except Exception:
            continue
    return snapshots


def load_snapshot_rules(path: Path) -> list:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("rules", [])
