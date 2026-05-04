import ctypes
import datetime


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def now_str() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def short_time() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")
