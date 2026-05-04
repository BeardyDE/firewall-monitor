# Firewall Monitor

A Windows desktop app to view, manage, and monitor Windows Firewall rules — grouped by program, with snapshot comparison and smart workflows.

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![Platform](https://img.shields.io/badge/Platform-Windows-lightgrey)

## Features

- **Program groups** — firewall rules grouped by application for a clear overview
- **Enable / disable rules** — toggle rules directly from the UI
- **Snapshots** — save the current firewall state and compare it against a previous snapshot to spot changes
- **Smart Workflows** — predefined diagnostic and repair actions (e.g. Winsock reset, service checks) with optional dry-run mode
- **Activity Log** — timestamped log of every action taken in the session
- **Dark UI** — built with [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter)

## Requirements

- Windows 10 / 11
- Python 3.10+
- Dependencies (install via pip):

```
customtkinter>=5.2.0
pillow>=10.0.0
```

## Installation

```bash
git clone https://github.com/BeardyDE/firewall-monitor.git
cd firewall-monitor
pip install -r requirements.txt
```

## Usage

Run as **Administrator** for full read/write access to firewall rules:

```bash
python firewall_monitor.py
```

Or double-click **START.bat**.

> Without admin rights the app starts in read-only mode.

## Project Structure

```
firewall_monitor.py   # Entry point
fw_monitor/
  app.py              # Main window and UI logic
  firewall.py         # Reading and writing Windows Firewall rules
  snapshots.py        # Save / load / compare snapshots
  smart_workflows.py  # Predefined diagnostic workflows
  activity_log.py     # Session activity log
  ui_table.py         # Virtual scrolling table widget
  constants.py        # Colors, fonts, column definitions
  utils.py            # Helper functions
```

## License

MIT
