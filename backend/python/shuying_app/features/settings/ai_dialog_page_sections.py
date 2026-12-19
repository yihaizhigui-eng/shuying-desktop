# -*- coding: utf-8 -*-
"""AI settings dialog page UI section builders."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.settings import ai_dialog_page_config as config
from shuying_app.ui.components.widgets import OcrPillButton, ProviderChoiceButton, RoundedTextButton, get_icon


class _RoundedWebsiteButton(tk.Canvas):
    """Anti-aliased website button scoped to the settings dialog."""

    def __init__(self, parent, colors, command):
        self.button_width = 126
        self.button_height = 38
        super().__init__(
            parent,
            width=self.button_width,
            height=self.button_height,
            bg=parent.cget("bg"),
            highlightthickness=0,
            cursor="hand2",
            takefocus=1,
        )
        self.colors = colors
        self.command = command
        self.hover = False
        self.pressed = False
        self.focused = False
        self.background_image = None
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", self._activate)
        self.bind("<space>", self._activate)
        self.draw()

    def _on_enter(self, _event=None):
        self.hover = True
        self.draw()

    def _on_leave(self, _event=None):
        self.hover = False
        self.pressed = False
        self.draw()

    def _on_press(self, _event=None):
        self.focus_set()
        self.pressed = True
        self.draw()

    def _on_release(self, event):
        should_activate = self.pressed and 0 <= event.x < self.button_width and 0 <= event.y < self.button_height
        self.pressed = False
        self.draw()
        if should_activate:
            self._activate()

    def _on_focus_in(self, _event=None):
        self.focused = True
        self.draw()

    def _on_focus_out(self, _event=None):
        self.focused = False
        self.pressed = False
        self.draw()

    def _activate(self, _event=None):
        if callable(self.command):
            self.command()
        return "break"

    def draw(self):
        from PIL import Image, ImageDraw, ImageTk

        self.delete("all")
        if self.pressed:
            fill = "#102b3e"
            outline = "#31c7df"
        elif self.hover:
            fill = "#1f4b65"
            outline = "#52e6f8"
        else:
            fill = "#17354a"
            outline = self.colors["cyan"] if self.focused else "#2a637d"

        scale = 4
        image = Image.new("RGBA", (self.button_width * scale, self.button_height * scale), (0, 0, 0, 0))
        painter = ImageDraw.Draw(image)
        painter.rounded_rectangle(
            (scale, scale, (self.button_width - 2) * scale, (self.button_height - 2) * scale),
            radius=10 * scale,
            fill=fill,
            outline=outline,
            width=scale,
        )
        image = image.resize((self.button_width, self.button_height), Image.Resampling.LANCZOS)
        self.background_image = ImageTk.PhotoImage(image)
        offset = 1 if self.pressed else 0
        self.create_image(0, 0, anchor="nw", image=self.background_image)
        self.create_image(24 + offset, 19 + offset, image=get_icon("link", "white", 18))
        self.create_text(
            42 + offset,
            19 + offset,
            text="访问官网",
            anchor="w",
            fill="#ffffff" if self.hover or self.pressed else "#b7f4ff",
            font=("Microsoft YaHei UI", 9, "bold"),
        )


class AISettingsDialogPageSectionsMixin:
    def _build_ai_settings_dialog_header(self, dialog, close_dialog):
        head = tk.Frame(dialog, bg="#101827")
        head.grid(row=0, column=0, sticky="ew", padx=26, pady=(22, 12))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="设置", bg="#101827", fg="#ffffff", font=("Microsoft YaHei UI", 18, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(head, text="AI 聚合接口 API", bg="#101827", fg=self.colors["cyan"], font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=1, column=0, sticky="w", pady=(5, 0)
        )
        OcrPillButton(head, "识别模型", self.identify_ai_models, "#25324a", "#30415e", width=96).grid(
            row=0, column=1, rowspan=2, sticky="e", padx=(0, 10)
        )
        OcrPillButton(head, "测试连接", self.test_ai_api_token, "#2b8cff", "#3a99ff", width=96).grid(
            row=0, column=2, rowspan=2, sticky="e", padx=(0, 10)
        )
        OcrPillButton(head, "保存", lambda: self.save_ai_api_settings_from_dialog(False), "#13af7a", "#18c98c", width=78).grid(
            row=0, column=3, rowspan=2, sticky="e", padx=(0, 10)
        )
        OcrPillButton(head, "关闭", close_dialog, "#26344a", "#32425b", width=74).grid(row=0, column=4, rowspan=2, sticky="e")
        self.ai_settings_status = tk.Label(
            head,
            text="登录账号后令牌会跟账号绑定；本机配置作为兜底。",
            bg="#101827",
            fg="#748399",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.ai_settings_status.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(8, 0))

    def _build_ai_settings_body(self, dialog):
        tk.Frame(dialog, bg="#22304a", height=1).grid(row=1, column=0, sticky="ew")

        body_inner = tk.Frame(dialog, bg="#101827")
        body_inner.grid(row=2, column=0, sticky="nsew")
        body_inner.columnconfigure(0, weight=1)
        return body_inner

    def _initialize_ai_settings_dialog_vars(self):
        active_provider_key = config.normalize_ai_api_settings(self.ai_api_settings).get("active_provider", "shuying_official")
        if active_provider_key not in config.AI_PROVIDER_PRESETS:
            active_provider_key = "shuying_official"
        self.ai_provider_var = tk.StringVar(value=active_provider_key)
        self.ai_last_provider_key = active_provider_key
        self.ai_key_var = tk.StringVar(value=self.get_saved_ai_token(active_provider_key, fallback=False))
        self.ai_base_url_var = tk.StringVar(value=self.get_saved_ai_base_url(active_provider_key, fallback=False))
        self.ai_show_key_var = tk.BooleanVar(value=False)
        return active_provider_key

    def _build_ai_settings_token_card(self, body_inner):
        card = tk.Frame(body_inner, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
        card.grid(row=0, column=0, sticky="ew", padx=26, pady=(16, 12))
        card.columnconfigure(1, weight=1)

        tk.Label(card, text="令牌", bg="#0d1424", fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", padx=(18, 12), pady=(22, 12)
        )
        key_row = tk.Frame(card, bg="#0d1424")
        key_row.grid(row=0, column=1, sticky="ew", padx=(0, 18), pady=(22, 12))
        key_row.columnconfigure(0, weight=1)
        self.ai_api_key_entry = tk.Entry(
            key_row,
            textvariable=self.ai_key_var,
            show="*",
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=self.colors["line"],
            highlightcolor=self.colors["cyan"],
            font=("Consolas", 10),
        )
        self.ai_api_key_entry.grid(row=0, column=0, sticky="ew", ipady=8)
        tk.Checkbutton(
            key_row,
            text="显示",
            variable=self.ai_show_key_var,
            command=self.toggle_ai_key_visibility,
            bg="#0d1424",
            fg=self.colors["muted"],
            selectcolor="#08101d",
            activebackground="#0d1424",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
        ).grid(row=0, column=1, sticky="e", padx=(10, 0))

        self.ai_url_label = tk.Label(card, text="URL（选填）", bg="#0d1424", fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold"))
        self.ai_url_label.grid(row=1, column=0, sticky="w", padx=(18, 12), pady=(0, 12))
        self.ai_url_row = tk.Frame(card, bg="#0d1424")
        self.ai_url_row.grid(row=1, column=1, sticky="ew", padx=(0, 18), pady=(0, 12))
        self.ai_url_row.columnconfigure(0, weight=1)
        self.ai_base_url_entry = tk.Entry(
            self.ai_url_row,
            textvariable=self.ai_base_url_var,
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=self.colors["line"],
            highlightcolor=self.colors["cyan"],
            font=("Consolas", 10),
        )
        self.ai_base_url_entry.grid(row=0, column=0, sticky="ew", ipady=8)

        tk.Label(
            card,
            text="测试连接只用文案生成文本模型发一条极短消息；视觉模型只识别列表能力，不会跑视频识别。",
            bg="#0d1424",
            fg="#748399",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).grid(row=2, column=1, sticky="ew", padx=(0, 18), pady=(0, 20))

    def _build_ai_settings_providers_card(self, body_inner):
        providers_card = tk.Frame(body_inner, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
        providers_card.grid(row=1, column=0, sticky="ew", padx=26, pady=(0, 12))
        providers_card.columnconfigure(0, weight=1)
        providers_card.columnconfigure(1, weight=1)
        tk.Label(
            providers_card,
            text="API 平台",
            bg="#0d1424",
            fg="#ffffff",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(16, 8))

        provider_row = 1
        for group_title, provider_keys in config.AI_PROVIDER_GROUPS:
            tk.Label(
                providers_card,
                text=group_title,
                bg="#0d1424",
                fg=self.colors["cyan"],
                font=("Microsoft YaHei UI", 9, "bold"),
                anchor="w",
            ).grid(row=provider_row, column=0, columnspan=2, sticky="ew", padx=18, pady=(8 if provider_row > 1 else 4, 10))
            provider_row += 1
            column = 0
            for provider_key in provider_keys:
                preset = config.AI_PROVIDER_PRESETS.get(provider_key)
                if not preset:
                    continue
                button = ProviderChoiceButton(
                    providers_card,
                    preset.get("label", provider_key),
                    self.ai_provider_var,
                    provider_key,
                    self.on_ai_provider_selected,
                    width=260,
                )
                button.grid(row=provider_row, column=column, sticky="w", padx=(18 if column == 0 else 8, 8 if column == 0 else 18), pady=(0, 8))
                if provider_key == "shuying_official":
                    website_button = _RoundedWebsiteButton(providers_card, self.colors, self.open_shuying_api_website)
                    website_button.grid(row=provider_row, column=1, sticky="w", padx=(8, 18), pady=(0, 8))
                    column = 0
                    provider_row += 1
                    continue
                column += 1
                if column >= 2:
                    column = 0
                    provider_row += 1
            if column:
                provider_row += 1
            provider_row += 1

    def _build_ai_settings_bucket_proxy_card(self, body_inner):
        card = tk.Frame(body_inner, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
        card.grid(row=2, column=0, sticky="ew", padx=26, pady=(0, 16))
        card.columnconfigure(0, weight=1)

        copy = tk.Frame(card, bg="#0d1424")
        copy.grid(row=0, column=0, sticky="ew", padx=(18, 12), pady=12)
        copy.columnconfigure(0, weight=1)
        tk.Label(
            copy,
            text="长视频识别加速",
            bg="#0d1424",
            fg="#ffffff",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew")
        tk.Label(
            copy,
            text="与视频识别工作台共用同一份桶代理配置，任一入口保存后都会同步生效。",
            bg="#0d1424",
            fg="#748399",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", pady=(3, 0))

        RoundedTextButton(
            card,
            "桶代理设置",
            self.open_bucket_proxy_settings,
            "#123c54",
            width=116,
            height=34,
        ).grid(row=0, column=1, sticky="e", padx=(0, 18), pady=12)
