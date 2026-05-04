import sys

from fw_monitor.app import App
from fw_monitor.utils import is_admin


if __name__ == "__main__":
    if sys.platform != "win32":
        print("Nur auf Windows verfuegbar.")
        sys.exit(1)

    if not is_admin():
        print("[WARNUNG] Nicht als Administrator - Schreibzugriff eingeschraenkt.")

    App().mainloop()
