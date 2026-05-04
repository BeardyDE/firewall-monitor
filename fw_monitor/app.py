import csv
import datetime
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .activity_log import LOG
from .constants import C, COL_DEFS, LOG_FILE, ROW_H
from .firewall import group_rules_by_program, read_rules_fast, set_rule_ps
from .smart_workflows import import_snapshot_registry, list_workflows, run_workflow
from .snapshots import list_snapshots, load_snapshot_rules, save_snapshot
from .ui_table import VirtualTable
from .utils import is_admin, now_str, short_time


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Firewall Monitor v2  -  Program Groups")
        self.geometry("1300x820")
        self.minsize(1000, 640)
        self.configure(fg_color=C["bg"])
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.all_rules = []
        self.all_groups = []
        self.snap_rules = []
        self.snap_path = None
        self.snap_time = None
        self.new_names = set()
        self.blocked_names = set()
        self.current_view = "all"
        self.smart_mode = tk.StringVar(value="Laien-Modus")
        self.smart_dry_run = tk.BooleanVar(value=True)
        self.smart_last_snapshot = None
        self.smart_running = False
        self.smart_buttons = []

        self._build_header()
        self._build_sidebar()
        self._build_notebook()
        self._build_statusbar()

        LOG.on_new(self._on_log_entry)
        LOG.info("Firewall Monitor v2 gestartet")
        if not is_admin():
            LOG.warn("Nicht als Administrator - Schreibzugriff eingeschraenkt")
        self.after(120, self._initial_load)

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color=C["bg2"], height=54, corner_radius=0)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(header, text="*", font=ctk.CTkFont("Segoe UI", 26), text_color=C["accent"], width=48).grid(
            row=0, column=0, padx=(14, 2), pady=6
        )

        title_frame = ctk.CTkFrame(header, fg_color="transparent")
        title_frame.grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            title_frame,
            text="FIREWALL MONITOR",
            font=ctk.CTkFont("Consolas", 14, weight="bold"),
            text_color=C["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_frame,
            text="v2.0  -  Programme mit Netzwerkzugriff  -  gruppiert nach Programmnamen",
            font=ctk.CTkFont("Segoe UI", 9),
            text_color=C["text3"],
        ).pack(anchor="w")

        self.lbl_snap_hdr = ctk.CTkLabel(header, text="Kein Snapshot aktiv", font=ctk.CTkFont("Consolas", 9), text_color=C["text3"])
        self.lbl_snap_hdr.grid(row=0, column=3, padx=16)

        if not is_admin():
            warn = ctk.CTkFrame(header, fg_color=C["amber_dim"], corner_radius=6)
            warn.grid(row=0, column=4, padx=(0, 14), pady=14)
            ctk.CTkLabel(warn, text="  ! KEIN ADMIN  ", font=ctk.CTkFont("Segoe UI", 9, weight="bold"), text_color=C["amber"]).pack(
                padx=6, pady=3
            )

    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(self, fg_color=C["bg2"], width=215, corner_radius=0)
        sidebar.grid(row=1, column=0, sticky="nsew", rowspan=2)
        sidebar.grid_propagate(False)

        def section(title, top=14):
            ctk.CTkLabel(sidebar, text=title, font=ctk.CTkFont("Consolas", 8, weight="bold"), text_color=C["text3"]).pack(
                anchor="w", padx=14, pady=(top, 3)
            )

        def divider():
            ctk.CTkFrame(sidebar, fg_color=C["border"], height=1).pack(fill="x", padx=10, pady=4)

        def button(label, color, command, hover=None):
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                font=ctk.CTkFont("Segoe UI", 11),
                fg_color=color,
                hover_color=hover or C["bg5"],
                text_color=C["text"],
                anchor="w",
                height=34,
                corner_radius=7,
                command=command,
            )
            btn.pack(fill="x", padx=10, pady=2)
            return btn

        section("-- SNAPSHOT --", 12)
        button("Snapshot erstellen", C["accent"], self.do_snapshot, hover=C["accent_h"])
        button("Neue Apps suchen", C["bg4"], self.do_compare)
        divider()

        section("-- GRUPPEN --")
        button("Alle neuen Gruppen sperren", C["red_dim"], self.do_block_all, hover=C["red"])
        button("Alle Gruppen entsperren", C["green_dim"], self.do_unblock_all, hover=C["green"])
        button("Programme neu laden", C["bg4"], self._initial_load)
        divider()

        section("-- ANSICHT --")
        self.btn_all = button("Alle Programme", C["bg4"], lambda: self.switch_view("all"))
        self.btn_new = button("Neue Programme", C["bg4"], lambda: self.switch_view("new"))
        self.btn_blocked = button("Gesperrte Gruppen", C["bg4"], lambda: self.switch_view("blocked"))
        divider()

        section("-- EXPORT --")
        button("Als CSV", C["bg4"], lambda: self.do_export("csv"))
        button("Als TXT", C["bg4"], lambda: self.do_export("txt"))
        divider()

        section("-- STATISTIK --")
        self.stat_total = self._stat_row(sidebar, "Programme", "-", C["cyan"])
        self.stat_shown = self._stat_row(sidebar, "Angezeigt", "-", C["text2"])
        self.stat_new = self._stat_row(sidebar, "Neue Gruppen", "-", C["amber"])
        self.stat_blk = self._stat_row(sidebar, "Gesperrt", "-", C["red"])

    def _stat_row(self, parent, title, value, color):
        frame = ctk.CTkFrame(parent, fg_color=C["bg3"], corner_radius=7)
        frame.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(frame, text=title, font=ctk.CTkFont("Segoe UI", 8), text_color=C["text3"]).pack(side="left", padx=8, pady=4)
        label = ctk.CTkLabel(frame, text=value, font=ctk.CTkFont("Consolas", 11, weight="bold"), text_color=color)
        label.pack(side="right", padx=8)
        return label

    def _build_notebook(self):
        self.nb = ctk.CTkTabview(
            self,
            fg_color=C["bg2"],
            segmented_button_fg_color=C["bg3"],
            segmented_button_selected_color=C["accent"],
            segmented_button_selected_hover_color=C["accent_h"],
            segmented_button_unselected_color=C["bg3"],
            segmented_button_unselected_hover_color=C["bg4"],
            text_color=C["text"],
            corner_radius=0,
        )
        self.nb.grid(row=1, column=1, sticky="nsew")
        for tab in ["Software", "Snapshots", "Smart Repair", "Detail", "Log"]:
            self.nb.add(tab)
        self._build_rules_tab()
        self._build_snapshots_tab()
        self._build_smart_tab()
        self._build_detail_tab()
        self._build_log_tab()

    def _build_smart_tab(self):
        tab = self.nb.tab("Smart Repair")
        tab.configure(fg_color=C["bg"])
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_columnconfigure(0, weight=3)
        tab.grid_columnconfigure(1, weight=4)

        topbar = ctk.CTkFrame(tab, fg_color=C["bg2"], height=46, corner_radius=0)
        topbar.grid(row=0, column=0, columnspan=2, sticky="ew")
        topbar.grid_propagate(False)

        ctk.CTkLabel(topbar, text="Smart Dashboard", font=ctk.CTkFont("Consolas", 12, weight="bold"), text_color=C["text"]).pack(side="left", padx=10)

        mode_switch = ctk.CTkSegmentedButton(
            topbar,
            values=["Laien-Modus", "FISI-Modus"],
            variable=self.smart_mode,
            command=lambda _: self._smart_apply_mode(),
            selected_color=C["accent"],
            selected_hover_color=C["accent_h"],
            unselected_color=C["bg3"],
            unselected_hover_color=C["bg4"],
            text_color=C["text"],
        )
        mode_switch.pack(side="left", padx=(0, 10), pady=7)

        ctk.CTkCheckBox(
            topbar,
            text="Dry-Run (nur simulieren)",
            variable=self.smart_dry_run,
            text_color=C["text2"],
            checkbox_width=18,
            checkbox_height=18,
            border_color=C["border"],
            fg_color=C["accent"],
            hover_color=C["accent_h"],
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            topbar,
            text="Undo letzter Snapshot",
            font=ctk.CTkFont("Segoe UI", 10),
            fg_color=C["red_dim"],
            hover_color=C["red"],
            command=self._smart_restore_last,
            width=160,
        ).pack(side="right", padx=8, pady=7)

        left = ctk.CTkScrollableFrame(tab, fg_color=C["bg2"], corner_radius=8)
        left.grid(row=1, column=0, sticky="nsew", padx=(10, 6), pady=10)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text="Smart-Features", font=ctk.CTkFont("Consolas", 11, weight="bold"), text_color=C["cyan"]).grid(row=0, column=0, sticky="w", padx=8, pady=(8, 6))

        for index, wf in enumerate(list_workflows(), start=1):
            card = ctk.CTkFrame(left, fg_color=C["bg3"], corner_radius=8)
            card.grid(row=index, column=0, sticky="ew", padx=8, pady=5)
            card.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(card, text=wf["title"], font=ctk.CTkFont("Segoe UI", 12, weight="bold"), text_color=C["text"]).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 0))
            ctk.CTkLabel(
                card,
                text=f"Risiko: {wf['risk']}  |  Schritte: {wf['steps']}",
                font=ctk.CTkFont("Consolas", 9),
                text_color=C["text3"],
            ).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 8))

            btn = ctk.CTkButton(
                card,
                text="Analysieren/Reparieren",
                font=ctk.CTkFont("Segoe UI", 10),
                fg_color=C["accent_dim"],
                hover_color=C["accent"],
                command=lambda item=wf["id"]: self._smart_start(item),
                width=170,
            )
            btn.grid(row=0, column=1, rowspan=2, padx=10)
            self.smart_buttons.append(btn)

        right = ctk.CTkFrame(tab, fg_color=C["bg2"], corner_radius=8)
        right.grid(row=1, column=1, sticky="nsew", padx=(6, 10), pady=10)
        right.grid_rowconfigure(4, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self.smart_mode_info = ctk.CTkLabel(right, text="Laien-Modus: Ampelfarben, einfache Aktionen, sichere Erklaerung.", font=ctk.CTkFont("Segoe UI", 10), text_color=C["text2"], anchor="w")
        self.smart_mode_info.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))

        self.smart_step_label = ctk.CTkLabel(right, text="Bereit", font=ctk.CTkFont("Consolas", 10), text_color=C["text3"], anchor="w")
        self.smart_step_label.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))

        self.smart_progress = ctk.CTkProgressBar(right, height=14, progress_color=C["accent"], fg_color=C["bg3"])
        self.smart_progress.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 10))
        self.smart_progress.set(0)

        ctk.CTkLabel(right, text="Ereignisse / Rohdaten", font=ctk.CTkFont("Consolas", 10, weight="bold"), text_color=C["text3"]).grid(row=3, column=0, sticky="w", padx=10)
        self.smart_output = ctk.CTkTextbox(right, fg_color=C["bg3"], text_color=C["text"], font=ctk.CTkFont("Consolas", 10), corner_radius=6, wrap="word")
        self.smart_output.grid(row=4, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.smart_output.insert("end", "Smart Repair bereit. Waehle ein Feature links.\n")
        self.smart_output.configure(state="disabled")

        self._smart_apply_mode()

    def _smart_apply_mode(self):
        mode = self.smart_mode.get()
        if mode == "FISI-Modus":
            self.smart_mode_info.configure(text="FISI-Modus: Vollausgabe, Workflow-Schritte, Snapshot-Pfade und CLI-Output.")
            self.smart_output.configure(text_color=C["text"])
        else:
            self.smart_mode_info.configure(text="Laien-Modus: Klare Diagnose und sichere Aktionen ohne kryptische Details.")
            self.smart_output.configure(text_color=C["text2"])

    def _smart_append_output(self, text):
        self.smart_output.configure(state="normal")
        self.smart_output.insert("end", text + "\n")
        self.smart_output.see("end")
        self.smart_output.configure(state="disabled")

    def _smart_set_running(self, running: bool):
        self.smart_running = running
        state = "disabled" if running else "normal"
        for button in self.smart_buttons:
            button.configure(state=state)

    def _smart_start(self, workflow_id):
        if self.smart_running:
            return
        self._smart_set_running(True)
        self.smart_progress.set(0)
        self.smart_step_label.configure(text="Workflow startet ...", text_color=C["amber"])
        self._smart_append_output(f"--- Starte Workflow: {workflow_id} ---")

        def emit(event):
            self.after(0, lambda evt=event: self._smart_handle_event(evt))

        def worker():
            try:
                run_workflow(workflow_id, self.smart_dry_run.get(), emit)
            except Exception as exc:
                emit({"type": "error", "label": "Runner", "index": 0, "total": 0, "percent": 0})
                emit({"type": "output", "text": f"Runner-Fehler: {exc}"})
            finally:
                self.after(0, lambda: self._smart_set_running(False))

        threading.Thread(target=worker, daemon=True).start()

    def _smart_handle_event(self, event):
        evt_type = event.get("type")
        if evt_type == "snapshot":
            self.smart_last_snapshot = event.get("path")
            self._smart_append_output(f"Snapshot erstellt: {self.smart_last_snapshot}")
            LOG.action(f"Smart-Snapshot: {self.smart_last_snapshot}")
            return

        if evt_type == "step_start":
            self.smart_progress.set(max(0, min(1, event.get("percent", 0) / 100)))
            self.smart_step_label.configure(
                text=f"Schritt {event.get('index', 0)}/{event.get('total', 0)}: {event.get('label', '')}",
                text_color=C["amber"],
            )
            return

        if evt_type == "step_done":
            self.smart_progress.set(max(0, min(1, event.get("percent", 0) / 100)))
            return

        if evt_type == "output":
            output = event.get("text", "").strip()
            if output:
                if self.smart_mode.get() == "Laien-Modus" and len(output) > 700:
                    output = output[:700] + " ..."
                self._smart_append_output(output)
            return

        if evt_type == "error":
            self.smart_step_label.configure(text=f"Fehler in: {event.get('label', 'unbekannt')}", text_color=C["red"])
            self.set_status("Smart Workflow mit Fehler beendet", C["red"])
            LOG.error(f"Smart Workflow Fehler: {event.get('label', 'unbekannt')}")
            return

        if evt_type == "complete":
            self.smart_progress.set(1)
            self.smart_step_label.configure(text=f"Fertig: {event.get('workflow', '')}", text_color=C["green"])
            self.set_status("Smart Workflow erfolgreich abgeschlossen", C["green"])
            LOG.success(f"Smart Workflow abgeschlossen: {event.get('workflow', '')}")
            self._smart_append_output("--- Workflow abgeschlossen ---")

    def _smart_restore_last(self):
        if not self.smart_last_snapshot:
            messagebox.showinfo("Undo", "Kein Smart-Snapshot verfuegbar.")
            return
        ok, text = import_snapshot_registry(self.smart_last_snapshot)
        if ok:
            LOG.success(f"Undo Registry importiert: {self.smart_last_snapshot}")
            self.set_status("Snapshot-Undo ausgefuehrt", C["green"])
            self._smart_append_output("Undo erfolgreich: Registry-Backup importiert.")
            if text:
                self._smart_append_output(text)
        else:
            LOG.error(f"Undo fehlgeschlagen: {self.smart_last_snapshot}")
            self.set_status("Snapshot-Undo fehlgeschlagen", C["red"])
            self._smart_append_output(f"Undo Fehler: {text}")

    def _build_rules_tab(self):
        tab = self.nb.tab("Software")
        tab.configure(fg_color=C["bg"])
        tab.grid_rowconfigure(2, weight=1)
        tab.grid_columnconfigure(0, weight=1)

        toolbar = ctk.CTkFrame(tab, fg_color=C["bg2"], height=42, corner_radius=0)
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.grid_columnconfigure(0, weight=1)
        toolbar.grid_propagate(False)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._apply_filter())
        ctk.CTkEntry(
            toolbar,
            textvariable=self.search_var,
            placeholder_text="Suchen: Programmname, EXE-Pfad, Aktion, Profil, Richtung ...",
            font=ctk.CTkFont("Segoe UI", 11),
            fg_color=C["bg3"],
            border_color=C["border"],
            text_color=C["text"],
            height=30,
            corner_radius=7,
        ).grid(row=0, column=0, padx=10, pady=6, sticky="ew")

        self.lbl_count = ctk.CTkLabel(toolbar, text="", font=ctk.CTkFont("Consolas", 9), text_color=C["text3"])
        self.lbl_count.grid(row=0, column=1, padx=10)

        hdr = tk.Canvas(tab, height=22, bg=C["bg3"], highlightthickness=0)
        hdr.grid(row=1, column=0, sticky="ew")
        self._hdr_canvas = hdr
        hdr.bind("<Configure>", lambda _event: self._draw_headers())
        self._draw_headers()

        self.table = VirtualTable(tab, COL_DEFS, row_h=ROW_H)
        self.table.grid(row=2, column=0, sticky="nsew")
        self.table.on_select(self._on_rule_select)
        self.table.on_rclick(self._on_rule_rclick)

    def _draw_headers(self):
        canvas = self._hdr_canvas
        canvas.delete("all")
        x = 6
        for title, width, anchor in COL_DEFS:
            center_x = x + width // 2 if anchor == "center" else x + 4
            canvas.create_text(center_x, 11, text=title, fill=C["text3"], font=("Consolas", 8, "bold"), anchor="center" if anchor == "center" else "w")
            x += width
        canvas.create_rectangle(0, 21, 4000, 22, fill=C["border"], outline="")

    def _build_snapshots_tab(self):
        tab = self.nb.tab("Snapshots")
        tab.configure(fg_color=C["bg"])
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_columnconfigure(0, weight=1)

        toolbar = ctk.CTkFrame(tab, fg_color=C["bg2"], height=42, corner_radius=0)
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.grid_propagate(False)

        for text, color, command in [("Aktualisieren", C["bg4"], self._refresh_snaps), ("Laden & Vergleichen", C["accent_dim"], self._load_sel_snap), ("Loeschen", C["red_dim"], self._del_sel_snap)]:
            ctk.CTkButton(toolbar, text=text, font=ctk.CTkFont("Segoe UI", 10), fg_color=color, hover_color=C["bg5"], text_color=C["text"], height=28, corner_radius=6, command=command).pack(side="left", padx=(8, 3), pady=7)

        self.snap_frame = ctk.CTkScrollableFrame(tab, fg_color=C["bg2"], corner_radius=0)
        self.snap_frame.grid(row=1, column=0, sticky="nsew")
        self.snap_frame.grid_columnconfigure(0, weight=1)
        self._snap_sel = None
        self._snap_rows = []
        self._refresh_snaps()

    def _snapshot_group_count(self, rules):
        return len(group_rules_by_program(rules))

    def _refresh_snaps(self):
        for widget in self.snap_frame.winfo_children():
            widget.destroy()
        self._snap_rows.clear()
        snapshots = list_snapshots()
        if not snapshots:
            ctk.CTkLabel(self.snap_frame, text="Noch keine Snapshots.\nErstelle einen mit 'Snapshot erstellen'.", font=ctk.CTkFont("Segoe UI", 11), text_color=C["text3"]).pack(pady=40)
            return

        header = ctk.CTkFrame(self.snap_frame, fg_color=C["bg3"], corner_radius=0)
        header.pack(fill="x", pady=(0, 1))
        for text, width in [("", 30), ("ZEITPUNKT", 165), ("BEZEICHNUNG", 270), ("GRUPPEN", 70), ("", 90)]:
            ctk.CTkLabel(header, text=text, width=width, font=ctk.CTkFont("Consolas", 8, weight="bold"), text_color=C["text3"]).pack(side="left", padx=4, pady=5)

        for index, snapshot in enumerate(snapshots):
            is_active = bool(self.snap_path and snapshot["path"].name == self.snap_path.name)
            bg = C["accent_dim"] if is_active else (C["bg4"] if index % 2 == 0 else C["bg3"])
            try:
                group_count = self._snapshot_group_count(load_snapshot_rules(snapshot["path"]))
            except Exception:
                group_count = snapshot.get("count", 0)

            row = ctk.CTkFrame(self.snap_frame, fg_color=bg, corner_radius=4, height=36)
            row.pack(fill="x", pady=1)
            row.pack_propagate(False)
            self._snap_rows.append((row, snapshot["path"]))

            ctk.CTkLabel(row, text="*" if is_active else "o", font=ctk.CTkFont("Segoe UI", 10), text_color=C["green"] if is_active else C["text3"], width=30).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=snapshot["timestamp"], width=165, font=ctk.CTkFont("Consolas", 10), text_color=C["cyan"]).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=snapshot["label"][:38], width=270, font=ctk.CTkFont("Segoe UI", 10), text_color=C["text"]).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=str(group_count), width=70, font=ctk.CTkFont("Consolas", 10), text_color=C["text2"]).pack(side="left", padx=4)
            ctk.CTkLabel(row, text="AKTIV" if is_active else "", font=ctk.CTkFont("Consolas", 9, weight="bold"), text_color=C["green"], width=90).pack(side="left", padx=4)

            def _select(_event, snap_path=snapshot["path"]):
                self._snap_sel = snap_path
                for snap_row, row_path in self._snap_rows:
                    snap_row.configure(fg_color=C["accent_dim"] if row_path == snap_path else C["bg4"])

            for widget in [row] + list(row.winfo_children()):
                widget.bind("<Button-1>", _select)

    def _load_sel_snap(self):
        if not self._snap_sel:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Snapshot auswaehlen.")
            return
        rules = load_snapshot_rules(self._snap_sel)
        group_count = self._snapshot_group_count(rules)
        self.snap_rules = rules
        self.snap_path = self._snap_sel
        self.snap_time = datetime.datetime.now()
        LOG.action(f"Snapshot geladen: {self._snap_sel.name} ({group_count} Programme)")
        self.lbl_snap_hdr.configure(text=f"Snapshot: {self._snap_sel.stem}  -  {group_count} Programme", text_color=C["green"])
        self.set_status(f"Snapshot '{self._snap_sel.stem}' geladen -> jetzt 'Neue Apps suchen'.", C["green"])
        self._refresh_snaps()

    def _del_sel_snap(self):
        if not self._snap_sel:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Snapshot auswaehlen.")
            return
        if messagebox.askyesno("Loeschen?", f"'{self._snap_sel.name}' wirklich loeschen?"):
            self._snap_sel.unlink(missing_ok=True)
            LOG.action(f"Snapshot geloescht: {self._snap_sel.name}")
            self._snap_sel = None
            self._refresh_snaps()

    def _build_detail_tab(self):
        tab = self.nb.tab("Detail")
        tab.configure(fg_color=C["bg"])
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(tab, text="Klick oder Rechtsklick auf eine Programmgruppe -> Details", font=ctk.CTkFont("Segoe UI", 10), text_color=C["text3"]).grid(row=0, column=0, pady=8, padx=14, sticky="w")

        self.detail_box = ctk.CTkTextbox(tab, fg_color=C["bg2"], text_color=C["text"], font=ctk.CTkFont("Consolas", 11), corner_radius=0, wrap="none")
        self.detail_box.grid(row=1, column=0, sticky="nsew")
        self.detail_box.insert("end", "Noch keine Programmgruppe ausgewaehlt.")
        self.detail_box.configure(state="disabled")

    def _group_status(self, group):
        rule_names = group.get("RuleNames", [])
        blocked_count = sum(1 for name in rule_names if name in self.blocked_names)
        new_count = sum(1 for name in rule_names if name in self.new_names)
        if rule_names and blocked_count == len(rule_names):
            return "GESPERRT"
        if blocked_count:
            return "TEILWEISE"
        if new_count:
            return "NEU"
        return "OK"

    def _show_detail(self, group):
        rule_names = group.get("RuleNames", [])
        blocked_count = sum(1 for name in rule_names if name in self.blocked_names)
        new_count = sum(1 for name in rule_names if name in self.new_names)
        lines = [
            "==============================================",
            "  PROGRAMMGRUPPE DETAIL",
            "==============================================",
            "",
            f"  Programm      : {group.get('ProgramName', '')}",
            f"  Regeln        : {group.get('RuleCount', 0)}",
            f"  Gesperrt      : {blocked_count}",
            f"  Neu           : {new_count}",
            f"  Richtung      : {group.get('Direction', '')}",
            f"  Aktion        : {group.get('Action', '')}",
            f"  Aktiv         : {group.get('EnabledCount', 0)} von {group.get('RuleCount', 0)}",
            f"  Profil        : {group.get('Profile', '') or '-'}",
            f"  STATUS        : {self._group_status(group)}",
            "",
            "-- EXE-PFADE --",
            "",
        ]
        for path in group.get("Paths", []):
            lines.append(f"  {path}")
        lines.extend(["", "-- ENTHALTENE FIREWALL-REGELN --", ""])
        for child_rule in group.get("Rules", []):
            child_name = child_rule.get("Name", "")
            child_status = "BLOCK" if child_name in self.blocked_names else ("NEU" if child_name in self.new_names else "OK")
            lines.append(f"  [{child_status:<5}] {child_rule.get('DisplayName', child_name)} | {child_rule.get('Direction', '?')} | {child_rule.get('Action', '?')}")

        self.detail_box.configure(state="normal")
        self.detail_box.delete("1.0", "end")
        self.detail_box.insert("end", "\n".join(lines))
        self.detail_box.configure(state="disabled")

    def _build_log_tab(self):
        tab = self.nb.tab("Log")
        tab.configure(fg_color=C["bg"])
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_columnconfigure(0, weight=1)
        toolbar = ctk.CTkFrame(tab, fg_color=C["bg2"], height=38, corner_radius=0)
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.grid_propagate(False)
        for text, command in [("Leeren", self._clear_log), ("Speichern", self._save_log)]:
            ctk.CTkButton(toolbar, text=text, font=ctk.CTkFont("Segoe UI", 9), fg_color=C["bg4"], hover_color=C["bg5"], text_color=C["text"], height=26, corner_radius=6, command=command).pack(side="left", padx=(8, 3), pady=6)
        ctk.CTkLabel(toolbar, text=f"Log: {LOG_FILE}", font=ctk.CTkFont("Consolas", 8), text_color=C["text3"]).pack(side="right", padx=10)

        self.log_box = ctk.CTkTextbox(tab, fg_color=C["bg2"], text_color=C["text2"], font=ctk.CTkFont("Consolas", 10), corner_radius=0, wrap="none")
        self.log_box.grid(row=1, column=0, sticky="nsew")
        for entry in LOG.get_all():
            self._insert_log(entry)
        self.log_box.see("end")

    def _insert_log(self, entry):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", entry + "\n")
        self.log_box.configure(state="disabled")

    def _on_log_entry(self, entry, _level):
        self.after(0, lambda: (self._insert_log(entry), self.log_box.see("end")))

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        LOG.clear()
        LOG.info("Log geleert")

    def _save_log(self):
        filename = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text", "*.txt"), ("Log", "*.log")], initialfile=f"fw_log_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}")
        if filename:
            Path(filename).write_text(self.log_box.get("1.0", "end"), encoding="utf-8")
            LOG.success(f"Log gespeichert: {filename}")

    def _build_statusbar(self):
        bar = ctk.CTkFrame(self, fg_color=C["bg2"], height=28, corner_radius=0)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(0, weight=1)
        self.lbl_status = ctk.CTkLabel(bar, text="Initialisiere ...", font=ctk.CTkFont("Consolas", 10), text_color=C["text2"], anchor="w")
        self.lbl_status.grid(row=0, column=0, padx=12, pady=4, sticky="ew")
        self.progress = ctk.CTkProgressBar(bar, height=3, progress_color=C["accent"], fg_color=C["bg3"], corner_radius=0)
        self.progress.grid(row=0, column=1, padx=10, pady=10)
        self.progress.set(0)
        self.progress.grid_remove()
        self.lbl_clock = ctk.CTkLabel(bar, text="", font=ctk.CTkFont("Consolas", 9), text_color=C["text3"])
        self.lbl_clock.grid(row=0, column=2, padx=10)
        self._tick()

    def _tick(self):
        self.lbl_clock.configure(text=short_time())
        self.after(1000, self._tick)

    def set_status(self, text, color=None):
        self.after(0, lambda: self.lbl_status.configure(text=text, text_color=color or C["text2"]))

    def _prog_start(self):
        self.after(0, lambda: (self.progress.grid(), self.progress.configure(mode="indeterminate"), self.progress.start()))

    def _prog_stop(self):
        self.after(0, lambda: (self.progress.stop(), self.progress.grid_remove()))

    def _new_group_count(self):
        return len([group for group in self.all_groups if any(name in self.new_names for name in group.get("RuleNames", []))])

    def _blocked_group_count(self):
        return len([group for group in self.all_groups if any(name in self.blocked_names for name in group.get("RuleNames", []))])

    def _update_stats(self):
        self.after(0, lambda: (
            self.stat_total.configure(text=str(len(self.all_groups))),
            self.stat_shown.configure(text=str(self.table.count)),
            self.stat_new.configure(text=str(self._new_group_count())),
            self.stat_blk.configure(text=str(self._blocked_group_count())),
            self.lbl_count.configure(text=f"{self.table.count} / {len(self.all_groups)} Programme"),
        ))

    def _run(self, fn, *args):
        self._prog_start()
        threading.Thread(target=lambda: (fn(*args), self._prog_stop()), daemon=True).start()

    def _rebuild_groups(self):
        self.all_groups = group_rules_by_program(self.all_rules, self.blocked_names, self.new_names)

    def _group_matches_view(self, group, view):
        rule_names = group.get("RuleNames", [])
        if view == "new":
            return any(name in self.new_names for name in rule_names)
        if view == "blocked":
            return any(name in self.blocked_names for name in rule_names)
        return True

    def _groups_for_view(self, view):
        return [group for group in self.all_groups if self._group_matches_view(group, view)]

    def _selected_rule_names(self, group):
        return [name for name in group.get("RuleNames", []) if name]

    def _refresh_table(self):
        self.table.set_data(self._groups_for_view(self.current_view))
        self.table.set_blocked(self.blocked_names)
        self.table.set_new(self.new_names)
        self._apply_filter()

    def _initial_load(self):
        self._run(self._load_worker)

    def _load_worker(self):
        self.set_status("Lade Software-Regeln mit Netzwerkzugriff ...", C["amber"])
        LOG.info("Starte Abfrage programmbasierter Firewall-Regeln via winreg ...")
        start = datetime.datetime.now()
        self.all_rules = read_rules_fast()
        self._rebuild_groups()
        duration_ms = int((datetime.datetime.now() - start).total_seconds() * 1000)
        LOG.success(f"{len(self.all_rules)} Software-Regeln in {len(self.all_groups)} Programmen geladen in {duration_ms} ms")
        self.after(0, lambda: (self._refresh_table(), self._update_stats()))
        self.set_status(f"OK  {len(self.all_groups)} Programme geladen in {duration_ms} ms  -  Snapshot -> Software installieren -> Neue Apps suchen", C["text2"])

    def do_snapshot(self):
        self._run(self._snapshot_worker)

    def _snapshot_worker(self):
        self.set_status("Snapshot wird erstellt ...", C["amber"])
        rules = read_rules_fast()
        path = save_snapshot(rules)
        self.snap_rules = rules
        self.snap_path = path
        self.snap_time = datetime.datetime.now()
        self.new_names = set()
        group_count = self._snapshot_group_count(rules)
        self._rebuild_groups()
        LOG.action(f"Snapshot erstellt: {path.name}  ({group_count} Programme)")
        self.after(0, lambda: (
            self.lbl_snap_hdr.configure(text=f"Snapshot: {short_time()}  -  {group_count} Programme", text_color=C["green"]),
            self._refresh_table(),
            self._update_stats(),
            self._refresh_snaps(),
        ))
        self.set_status(f"OK  Snapshot: {group_count} Programme gespeichert  -  Jetzt Software installieren", C["green"])

    def do_compare(self):
        if not self.snap_rules:
            messagebox.showwarning("Kein Snapshot", "Bitte zuerst einen Snapshot der Software-Regeln erstellen!")
            return
        self._run(self._compare_worker)

    def _compare_worker(self):
        self.set_status("Vergleiche aktuelle Software-Regeln mit Snapshot ...", C["amber"])
        current = read_rules_fast()
        snap_names = {rule["Name"] for rule in self.snap_rules}
        new_rules = [rule for rule in current if rule["Name"] not in snap_names]
        self.all_rules = current
        self.new_names = {rule["Name"] for rule in new_rules}
        self._rebuild_groups()
        new_groups = self._groups_for_view("new")
        LOG.action(f"Vergleich abgeschlossen: {len(new_groups)} neue Programme, {len(new_rules)} neue Software-Regeln")
        for group in new_groups:
            LOG.warn(f"  NEU: {group.get('ProgramName', '')} | Regeln: {group.get('RuleCount', 0)} | Pfad: {group.get('App', '-') or '-'}")
        self.after(0, lambda: (self._refresh_table(), self._update_stats()))
        if new_groups:
            self.set_status(f"WARN  {len(new_groups)} neue Programme gefunden! -> Rechtsklick sperrt komplette Gruppen", C["amber"])
            self.after(0, lambda: self.switch_view("new"))
        else:
            self.set_status("OK  Keine neuen Software-Regeln seit Snapshot.", C["green"])

    def do_block_all(self):
        if not self.new_names:
            messagebox.showinfo("Info", "Erst 'Neue Apps suchen' ausfuehren.")
            return
        if not messagebox.askyesno("Alle sperren?", f"Alle {self._new_group_count()} neuen Programmgruppen BLOCKIEREN?"):
            return
        self._run(self._block_all_worker)

    def _block_all_worker(self):
        count = 0
        for name in list(self.new_names):
            if set_rule_ps(name, "Block"):
                self.blocked_names.add(name)
                count += 1
                LOG.action(f"GESPERRT: {name}")
        self._rebuild_groups()
        self.after(0, lambda: (self._refresh_table(), self._update_stats()))
        self.set_status(f"{count} Software-Regel(n) blockiert.", C["red"])
        LOG.success(f"Block-Aktion: {count} Software-Regeln gesperrt")

    def do_unblock_all(self):
        if not self.blocked_names:
            self.set_status("Keine gesperrten Software-Regeln.", C["text2"])
            return
        if not messagebox.askyesno("Entsperren?", f"Alle {self._blocked_group_count()} Programmgruppen wieder erlauben?"):
            return
        self._run(self._unblock_all_worker)

    def _unblock_all_worker(self):
        count = 0
        for name in list(self.blocked_names):
            if set_rule_ps(name, "Allow"):
                self.blocked_names.discard(name)
                count += 1
                LOG.action(f"ENTSPERRT: {name}")
        self._rebuild_groups()
        self.after(0, lambda: (self._refresh_table(), self._update_stats()))
        self.set_status(f"{count} Software-Regel(n) entsperrt.", C["green"])
        LOG.success(f"Unblock-Aktion: {count} Software-Regeln entsperrt")

    def _block_one(self, group):
        def _worker():
            changed = 0
            for rule_name in self._selected_rule_names(group):
                if set_rule_ps(rule_name, "Block"):
                    self.blocked_names.add(rule_name)
                    changed += 1
            if changed:
                self._rebuild_groups()
                program_name = group.get("ProgramName", group.get("DisplayName", group.get("Name", "")))
                LOG.action(f"GESPERRT: {program_name} ({changed} Regeln)")
                self.after(0, lambda: (self._refresh_table(), self._update_stats()))
                self.set_status(f"'{program_name}' gesperrt.", C["red"])
        self._run(_worker)

    def _unblock_one(self, group):
        def _worker():
            changed = 0
            for rule_name in self._selected_rule_names(group):
                if set_rule_ps(rule_name, "Allow"):
                    self.blocked_names.discard(rule_name)
                    changed += 1
            if changed:
                self._rebuild_groups()
                program_name = group.get("ProgramName", group.get("DisplayName", group.get("Name", "")))
                LOG.action(f"ENTSPERRT: {program_name} ({changed} Regeln)")
                self.after(0, lambda: (self._refresh_table(), self._update_stats()))
                self.set_status(f"'{program_name}' entsperrt.", C["green"])
        self._run(_worker)

    def switch_view(self, view):
        self.current_view = view
        self.btn_all.configure(fg_color=C["accent_dim"] if view == "all" else C["bg4"])
        self.btn_new.configure(fg_color=C["accent_dim"] if view == "new" else C["bg4"])
        self.btn_blocked.configure(fg_color=C["accent_dim"] if view == "blocked" else C["bg4"])
        groups = self._groups_for_view(view)
        self.table.set_data(groups)
        self.table.set_blocked(self.blocked_names)
        self.table.set_new(self.new_names)
        self._apply_filter()
        LOG.info(f"Ansicht: {view} ({len(groups)} Programmgruppen)")

    def _apply_filter(self):
        count = self.table.filter_data(self.search_var.get())
        self.lbl_count.configure(text=f"{count} / {len(self.all_groups)} Programme")
        self._update_stats()

    def _on_rule_select(self, group):
        self._show_detail(group)

    def _on_rule_rclick(self, event, group):
        self._show_detail(group)
        display_name = group.get("ProgramName", group.get("DisplayName", group.get("Name", "")))
        menu = tk.Menu(self, tearoff=0, bg=C["bg3"], fg=C["text"], activebackground=C["accent"], activeforeground=C["white"], font=("Segoe UI", 10), bd=0, relief="flat")
        menu.add_command(label=f"  {display_name[:42]}", font=("Segoe UI", 9), state="disabled", foreground=C["text3"])
        menu.add_separator()
        menu.add_command(label="Programmgruppe sperren", command=lambda: self._block_one(group))
        menu.add_command(label="Programmgruppe entsperren", command=lambda: self._unblock_one(group))
        menu.add_separator()
        menu.add_command(label="Detail anzeigen", command=lambda: self.nb.set("Detail"))
        menu.add_separator()
        menu.add_command(label="Programmname kopieren", command=lambda: (self.clipboard_clear(), self.clipboard_append(display_name)))
        menu.add_command(label="App-Pfad kopieren", command=lambda: (self.clipboard_clear(), self.clipboard_append(group.get("App", ""))))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def do_export(self, fmt):
        data = self.table._data
        filename = filedialog.asksaveasfilename(defaultextension=f".{fmt}", filetypes=[(fmt.upper(), f"*.{fmt}")], initialfile=f"Software_Gruppen_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}")
        if not filename:
            return
        if fmt == "csv":
            with open(filename, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(["Status", "Programm", "Regeln", "Richtung", "Aktion", "Profil", "Aktiv", "Pfad", "Alle Pfade"])
                for group in data:
                    writer.writerow([
                        self._group_status(group),
                        group.get("ProgramName", ""),
                        group.get("RuleCount", 0),
                        group.get("Direction", ""),
                        group.get("Action", ""),
                        group.get("Profile", ""),
                        f"{group.get('EnabledCount', 0)}/{group.get('RuleCount', 0)}",
                        group.get("App", ""),
                        " | ".join(group.get("Paths", [])),
                    ])
        else:
            with open(filename, "w", encoding="utf-8") as handle:
                handle.write("FIREWALL MONITOR v2  -  Software-Gruppen Report\n")
                handle.write(f"Erstellt: {now_str()}\n")
                handle.write(f"Programme: {len(data)}\n")
                handle.write("=" * 72 + "\n\n")
                for group in data:
                    handle.write(f"[{self._group_status(group):18s}] {group.get('ProgramName', '')}\n")
                    handle.write(f"  Regeln   : {group.get('RuleCount', 0)}\n")
                    handle.write(f"  Richtung : {group.get('Direction', '')}\n")
                    handle.write(f"  Aktion   : {group.get('Action', '')}\n")
                    handle.write(f"  Pfad     : {group.get('App', '-') or '-'}\n\n")
        LOG.success(f"Export: {filename} ({len(data)} Gruppen)")
        self.set_status(f"Exportiert: {filename}", C["green"])
