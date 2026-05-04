from .constants import LOG_FILE
from .utils import now_str


class ActivityLog:
    def __init__(self):
        self._entries = []
        self._listeners = []
        if LOG_FILE.exists():
            try:
                self._entries = LOG_FILE.read_text(encoding="utf-8").splitlines()[-500:]
            except Exception:
                pass

    def add(self, level: str, message: str):
        entry = f"[{now_str()}] [{level:7s}] {message}"
        self._entries.append(entry)
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as handle:
                handle.write(entry + "\n")
        except Exception:
            pass

        for callback in self._listeners:
            try:
                callback(entry, level)
            except Exception:
                continue

    def info(self, msg):
        self.add("INFO", msg)

    def success(self, msg):
        self.add("SUCCESS", msg)

    def warn(self, msg):
        self.add("WARN", msg)

    def error(self, msg):
        self.add("ERROR", msg)

    def action(self, msg):
        self.add("ACTION", msg)

    def get_all(self):
        return list(self._entries)

    def clear(self):
        self._entries.clear()

    def on_new(self, callback):
        self._listeners.append(callback)


LOG = ActivityLog()
