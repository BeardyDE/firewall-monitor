import tkinter as tk

from .constants import C, FONT_MONO, ROW_H


class VirtualTable(tk.Canvas):
    def __init__(self, master, col_defs, row_h=ROW_H, **kwargs):
        super().__init__(
            master,
            bg=C["bg2"],
            highlightthickness=0,
            relief="flat",
            **kwargs,
        )
        self._col_defs = col_defs
        self._row_h = row_h
        self._data = []
        self._full_data = []
        self._sel_idx = None
        self._blocked = set()
        self._new_names = set()
        self._scroll_y = 0
        self._vis_rows = 30
        self._on_sel = None
        self._on_rc = None

        self.bind("<Configure>", self._on_resize)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Button-3>", self._on_right)

    def set_data(self, rows: list):
        self._full_data = rows
        self._data = rows
        self._sel_idx = None
        self._scroll_y = 0
        self._redraw()

    def filter_data(self, query: str) -> int:
        query_normalized = query.lower().strip()
        self._data = (
            self._full_data
            if not query_normalized
            else [
                row
                for row in self._full_data
                if query_normalized in row.get("SearchText", "")
                or query_normalized in row.get("DisplayName", "").lower()
                or query_normalized in row.get("Name", "").lower()
                or query_normalized in row.get("Action", "").lower()
                or query_normalized in row.get("Direction", "").lower()
                or query_normalized in row.get("Profile", "").lower()
                or query_normalized in row.get("App", "").lower()
            ]
        )
        self._sel_idx = None
        self._scroll_y = 0
        self._redraw()
        return len(self._data)

    def set_blocked(self, names: set):
        self._blocked = names
        self._redraw()

    def set_new(self, names: set):
        self._new_names = names
        self._redraw()

    def on_select(self, callback):
        self._on_sel = callback

    def on_rclick(self, callback):
        self._on_rc = callback

    @property
    def count(self):
        return len(self._data)

    def _on_resize(self, event):
        self._vis_rows = event.height // self._row_h + 2
        self._redraw()

    def _on_wheel(self, event):
        delta = -1 if event.delta > 0 else 1
        max_scroll = max(0, len(self._data) - self._vis_rows + 2)
        self._scroll_y = max(0, min(max_scroll, self._scroll_y + delta))
        self._redraw()

    def _on_click(self, event):
        idx = self._scroll_y + event.y // self._row_h
        if 0 <= idx < len(self._data):
            self._sel_idx = idx
            self._redraw()
            if self._on_sel:
                self._on_sel(self._data[idx])

    def _on_right(self, event):
        idx = self._scroll_y + event.y // self._row_h
        if 0 <= idx < len(self._data):
            self._sel_idx = idx
            self._redraw()
            if self._on_rc:
                self._on_rc(event, self._data[idx])

    def _redraw(self):
        self.delete("all")
        height = self.winfo_height() or 600
        end = min(self._scroll_y + self._vis_rows, len(self._data))

        for visual_index, row_index in enumerate(range(self._scroll_y, end)):
            rule = self._data[row_index]
            y = visual_index * self._row_h
            name = rule.get("Name", "")
            blocked_count = rule.get("BlockedCount")
            new_count = rule.get("NewCount")
            if blocked_count is None:
                is_blocked = name in self._blocked
            else:
                is_blocked = blocked_count > 0
            if new_count is None:
                is_new = name in self._new_names
            else:
                is_new = new_count > 0
            is_selected = row_index == self._sel_idx

            bg_color = C["row_sel"] if is_selected else (C["row_even"] if row_index % 2 == 0 else C["row_odd"])
            self.create_rectangle(0, y, 4000, y + self._row_h, fill=bg_color, outline="")

            if is_blocked:
                self.create_rectangle(0, y, 3, y + self._row_h, fill=C["red"], outline="")
            elif is_new:
                self.create_rectangle(0, y, 3, y + self._row_h, fill=C["amber"], outline="")

            x = 6
            for col_index, (_, col_width, anchor) in enumerate(self._col_defs):
                value, text_color = self._cell(rule, col_index, is_blocked, is_new)
                text_x = x + col_width // 2 if anchor == "center" else x + 4
                self.create_text(
                    text_x,
                    y + self._row_h // 2,
                    text=value,
                    fill=text_color,
                    font=FONT_MONO,
                    anchor="center" if anchor == "center" else "w",
                    width=col_width - 8,
                )
                x += col_width

            self.create_line(0, y + self._row_h - 1, 4000, y + self._row_h - 1, fill=C["border"], width=1)

        total = len(self._data)
        if total > 0 and self._vis_rows < total:
            bar_h = max(20, int(height * self._vis_rows / total))
            bar_y = int((height - bar_h) * self._scroll_y / max(1, total - self._vis_rows))
            width = self.winfo_width() or 800
            self.create_rectangle(width - 5, bar_y, width - 2, bar_y + bar_h, fill=C["border"], outline="")

    def _cell(self, rule, col_index, is_blocked, is_new):
        rule_count = rule.get("RuleCount", 1)
        blocked_count = rule.get("BlockedCount", 1 if is_blocked else 0)
        new_count = rule.get("NewCount", 1 if is_new else 0)

        if col_index == 0:
            if blocked_count >= rule_count and rule_count > 0:
                return "BLOCK", C["red"]
            if blocked_count > 0:
                return "TEIL", C["amber"]
            if new_count > 0:
                return "NEU", C["amber"]
            return "OK", C["text3"]

        if col_index == 1:
            program_name = rule.get("ProgramName", rule.get("DisplayName", rule.get("Name", "")))
            if rule_count > 1:
                name = f"{program_name} ({rule_count})"[:55]
            else:
                name = program_name[:55]
            color = C["red"] if blocked_count >= rule_count and rule_count > 0 else (C["amber"] if new_count > 0 or blocked_count > 0 else C["text"])
            return name, color

        if col_index == 2:
            direction = rule.get("Direction", "")
            if direction == "In":
                return "← Ein", C["cyan"]
            if direction == "Out":
                return "→ Aus", C["purple"]
            return "↔ Beides", C["amber"]

        if col_index == 3:
            action = rule.get("Action", "")
            if action == "Allow":
                return "Erlaubt", C["green"]
            if action == "Block":
                return "Blockiert", C["red"]
            return "Gemischt", C["amber"]

        if col_index == 4:
            return rule.get("Profile", "")[:12], C["text2"]

        if col_index == 5:
            enabled = rule.get("Enabled", True)
            return ("●" if enabled else "○", C["green"] if enabled else C["text3"])

        if col_index == 6:
            if rule_count > 1:
                return "GRP", C["cyan"]
            return "EXE", C["cyan"]

        return "", C["text2"]
