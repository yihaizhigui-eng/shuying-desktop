# -*- coding: utf-8 -*-
"""Styled dropdown widget."""

from __future__ import annotations

import math
import tkinter as tk

from shuying_app.ui.components.widget_runtime import (
    DIALOGUE_MODEL_PLACEHOLDER,
    blend,
    build_license_display,
    color_asset_name,
    draw_breathing_dot,
    draw_icon,
    get_brand_icon_image,
    get_icon,
    hex_to_rgb,
    make_soft_glow,
    png_chunk,
    rgb_to_hex,
    rounded_gradient_rect,
    rounded_rect,
)


class StyledDropdown(tk.Canvas):
    def __init__(
        self,
        parent,
        variable,
        options,
        width=190,
        fill="#201e31",
        active_fill="#25233a",
        outline="#35334a",
        active_outline="#746cff",
        accent="#746cff",
    ):
        super().__init__(parent, width=width, height=38, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.dropdown_width = width
        self.variable = variable
        self.options = list(options) or [DIALOGUE_MODEL_PLACEHOLDER]
        if self.variable.get() not in self.options:
            self.variable.set(self.options[0])
        self.fill = fill
        self.active_fill = active_fill
        self.outline = outline
        self.active_outline = active_outline
        self.accent = accent
        self.hover = False
        self.opened = False
        self.disabled = False
        self.dropdown = None
        self.close_job = None
        self.bind("<Button-1>", self.open_menu)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Destroy>", self.close_menu)
        self.variable.trace_add("write", lambda *_: self.draw_if_alive())
        self.draw()

    def set_options(self, options, keep_value=True):
        self.options = list(options) or [DIALOGUE_MODEL_PLACEHOLDER]
        current = self.variable.get()
        if not keep_value or current not in self.options:
            self.variable.set(self.options[0])
        self.close_menu()
        self.draw_if_alive()

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == tk.DISABLED
            if self.disabled:
                self.hover = False
                self.close_menu()
            super().configure(cursor="arrow" if self.disabled else "hand2")
        result = super().configure(**kwargs) if kwargs else None
        self.draw_if_alive()
        return result

    config = configure

    def _enter(self, _event=None):
        if self.disabled:
            return
        self.hover = True
        self.cancel_close()
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def draw_if_alive(self):
        try:
            if self.winfo_exists():
                self.draw()
        except tk.TclError:
            pass

    def open_menu(self, _event=None):
        if self.disabled:
            return "break"
        if self.dropdown and self.dropdown.winfo_exists():
            self.close_menu()
            return "break"

        self.opened = True
        self.draw()
        self.update_idletasks()
        row_height = 34
        visible_count = min(len(self.options), 9)
        desired_height = row_height * visible_count + 10
        dropdown_height = desired_height
        width = max(self.winfo_width(), self.dropdown_width)
        host = self.winfo_toplevel()
        host.update_idletasks()
        x = self.winfo_rootx() - host.winfo_rootx()
        y_below = self.winfo_rooty() - host.winfo_rooty() + self.winfo_height() + 6
        y_above = self.winfo_rooty() - host.winfo_rooty() - desired_height - 6
        below_space = host.winfo_height() - y_below - 12
        above_space = self.winfo_rooty() - host.winfo_rooty() - 12
        if below_space < desired_height and above_space > below_space:
            dropdown_height = min(desired_height, max(above_space, row_height + 10))
            y = max(8, self.winfo_rooty() - host.winfo_rooty() - dropdown_height - 6)
        else:
            dropdown_height = min(desired_height, max(below_space, row_height + 10))
            y = y_below
        max_x = max(host.winfo_width() - width - 8, 8)
        x = max(8, min(x, max_x))
        popup = tk.Frame(host, bg="#050912", highlightthickness=0)
        popup.place(x=x, y=y, width=width, height=dropdown_height)
        popup.lift()
        popup.bind("<Escape>", lambda _event: self.close_menu())
        self.dropdown = popup

        panel = tk.Frame(popup, bg="#0d1424", highlightthickness=1, highlightbackground=self.active_outline)
        panel.pack(fill=tk.BOTH, expand=True)
        panel.bind("<Enter>", lambda _event: self.cancel_close())
        panel.bind("<Leave>", lambda _event: self.schedule_close(220))

        list_canvas = tk.Canvas(panel, bg="#0d1424", highlightthickness=0)
        list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0), pady=5)
        list_canvas.bind("<Enter>", lambda _event: self.cancel_close())
        list_canvas.bind("<Leave>", lambda _event: self.schedule_close(220))
        inner = tk.Frame(list_canvas, bg="#0d1424")
        inner.bind("<Enter>", lambda _event: self.cancel_close())
        inner.bind("<Leave>", lambda _event: self.schedule_close(220))
        window = list_canvas.create_window(0, 0, anchor="nw", window=inner)
        scrollbar = None
        if len(self.options) > visible_count:
            scrollbar = tk.Scrollbar(panel, orient=tk.VERTICAL, command=list_canvas.yview, bg="#0d1424")
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 4), pady=5)
            list_canvas.configure(yscrollcommand=scrollbar.set)

        def sync_scrollregion(_event=None):
            list_canvas.configure(scrollregion=list_canvas.bbox("all"))
            list_canvas.itemconfigure(window, width=max(list_canvas.winfo_width(), 1))

        inner.bind("<Configure>", sync_scrollregion)
        list_canvas.bind("<Configure>", sync_scrollregion)

        def on_wheel(event):
            delta = -1 if getattr(event, "delta", 0) > 0 else 1
            list_canvas.yview_scroll(delta * 3, "units")
            return "break"

        list_canvas.bind("<MouseWheel>", on_wheel)
        inner.bind("<MouseWheel>", on_wheel)

        for index, option in enumerate(self.options):
            selected = option == self.variable.get()
            row = tk.Label(
                inner,
                text=option,
                bg=self.active_fill if selected else "#0d1424",
                fg="#ffffff" if selected else "#c9d6e7",
                anchor="w",
                padx=14,
                font=("Microsoft YaHei UI", 9, "bold"),
                cursor="hand2",
            )
            row.pack(fill=tk.X, pady=(0 if index else 0, 0), ipady=6)
            row.bind("<Enter>", lambda _event, label=row: (self.cancel_close(), label.configure(bg=self.active_fill, fg="#ffffff")))
            row.bind("<MouseWheel>", on_wheel)
            row.bind(
                "<Leave>",
                lambda _event, label=row, value=option: (
                    self.schedule_close(220),
                    label.configure(
                        bg=self.active_fill if value == self.variable.get() else "#0d1424",
                        fg="#ffffff" if value == self.variable.get() else "#c9d6e7",
                    ),
                ),
            )
            row.bind("<Button-1>", lambda _event, value=option: self.select_value(value))

        popup.focus_set()
        return "break"

    def select_value(self, value):
        if self.disabled:
            return
        self.variable.set(value)
        self.close_menu()

    def cancel_close(self):
        if self.close_job:
            try:
                self.after_cancel(self.close_job)
            except tk.TclError:
                pass
            self.close_job = None

    def schedule_close(self, delay=140):
        self.cancel_close()
        try:
            self.close_job = self.after(delay, self.close_menu_if_pointer_outside)
        except tk.TclError:
            self.close_job = None

    def pointer_inside_widget(self, widget, pad=0):
        try:
            if not widget or not widget.winfo_exists():
                return False
            x = self.winfo_pointerx()
            y = self.winfo_pointery()
            left = widget.winfo_rootx() - pad
            top = widget.winfo_rooty() - pad
            right = left + widget.winfo_width() + pad * 2
            bottom = top + widget.winfo_height() + pad * 2
            return left <= x <= right and top <= y <= bottom
        except tk.TclError:
            return False

    def close_menu_if_pointer_outside(self):
        self.close_job = None
        if self.pointer_inside_widget(self, pad=2) or self.pointer_inside_widget(self.dropdown, pad=2):
            return
        self.close_menu()

    def close_menu(self, _event=None):
        self.cancel_close()
        if self.dropdown and self.dropdown.winfo_exists():
            self.dropdown.destroy()
        self.dropdown = None
        self.opened = False
        self.draw_if_alive()

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), self.dropdown_width, 80)
        active = self.hover or self.opened
        fill = "#1c2636" if self.disabled else self.active_fill if active else self.fill
        outline = "#263348" if self.disabled else self.active_outline if active else self.outline
        text_color = "#6f7e94" if self.disabled else "#ffffff" if active else "#eaf2fb"
        icon_color = "#56657a" if self.disabled else self.accent if active else "#8fa4bf"
        rounded_rect(self, 1, 2, width - 2, 36, 10, fill, outline, 1)
        dot_fill = "#2f3b4e" if self.disabled else blend(self.accent, "#0d1424", 0.55)
        dot_color = "#56657a" if self.disabled else self.accent
        rounded_rect(self, 9, 11, 23, 27, 5, dot_fill, None)
        self.create_oval(14, 16, 18, 20, fill=dot_color, outline="")
        display = self.variable.get()
        max_chars = max(4, int((width - 64) / 8))
        if len(display) > max_chars:
            display = display[: max_chars - 1] + "..."
        self.create_text(
            32,
            19,
            text=display,
            anchor="w",
            fill=text_color,
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        x = width - 22
        if self.opened:
            self.create_line(x - 6, 22, x, 16, x + 6, 22, fill=icon_color, width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND)
        else:
            self.create_line(x - 6, 16, x, 22, x + 6, 16, fill=icon_color, width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND)
