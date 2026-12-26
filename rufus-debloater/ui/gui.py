"""Native Tkinter desktop interface for Rufus Debloater."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from core.revert import REG_BACKUP_FILE, SVC_BACKUP_FILE, _read_jsonl, restore_all
from core.system import RunContext, SystemActionError, is_admin
from features.catalog import FEATURES, Feature, by_id, get_categories


BG = "#10151d"
SIDEBAR = "#0c1118"
PANEL = "#171f2b"
PANEL_ALT = "#1d2735"
PANEL_HOVER = "#263446"
TEXT = "#e8edf5"
MUTED = "#93a1b5"
ACCENT = "#70d6c3"
WARNING = "#f6c177"
ERROR = "#f38ba8"

CATEGORY_LABELS = {
    "BLOAT": "Apps & bloatware",
    "PRIVACY": "Privacy",
    "SVC": "Services",
    "STARTUP": "Startup",
    "UI": "Windows UI",
    "NET": "Network",
    "PERF": "Performance",
}


def filter_features(features: list[Feature], category: str, query: str) -> list[Feature]:
    needle = query.strip().casefold()
    return [
        feature for feature in features
        if (category == "ALL" or feature.category == category)
        and (not needle or needle in " ".join(
            (feature.name, feature.id, feature.description, feature.category)
        ).casefold())
    ]


class DebloaterApp:
    def __init__(self, root: tk.Tk, ctx: RunContext):
        self.root = root
        self.ctx = ctx
        self.selected: set[str] = set()
        self.current_category = "ALL"
        self.last_results: list[tuple[Feature, bool, str]] = []
        self.query = tk.StringVar()
        self.mode = tk.BooleanVar(value=ctx.dry_run)

        self.root.title("Rufus Debloater")
        self.root.geometry("1280x820")
        self.root.minsize(1020, 680)
        self.root.configure(bg=BG)
        self._configure_style()
        self._build()
        self._toggle_mode()
        self._refresh_catalog()
        self._refresh_selection()
        self._refresh_backups()

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=BG, foreground=TEXT)
        style.configure("TFrame", background=BG)
        style.configure("Sidebar.TFrame", background=SIDEBAR)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Sidebar.TLabel", background=SIDEBAR, foreground=TEXT)
        style.configure("SidebarMuted.TLabel", background=SIDEBAR, foreground=MUTED)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Title.TLabel", background=BG, foreground=TEXT,
                        font=("Segoe UI Semibold", 22))
        style.configure("PageTitle.TLabel", background=BG, foreground=TEXT,
                        font=("Segoe UI Semibold", 19))
        style.configure("Subtitle.TLabel", background=BG, foreground=MUTED,
                        font=("Segoe UI", 10))
        style.configure("CardTitle.TLabel", background=PANEL, foreground=MUTED,
                        font=("Segoe UI Semibold", 9))
        style.configure("Metric.TLabel", background=PANEL, foreground=TEXT,
                        font=("Segoe UI Semibold", 23))
        style.configure("Accent.TLabel", background=BG, foreground=ACCENT,
                        font=("Segoe UI Semibold", 10))
        style.configure("Warning.TLabel", background=BG, foreground=WARNING,
                        font=("Segoe UI Semibold", 10))
        style.configure("TButton", background=PANEL_ALT, foreground=TEXT,
                        padding=(12, 8), borderwidth=0)
        style.map("TButton", background=[("active", "#2a384a")])
        style.configure("Nav.TButton", background=SIDEBAR, foreground=MUTED,
                        anchor="w", padding=(14, 11), borderwidth=0)
        style.map("Nav.TButton", background=[("active", PANEL_ALT)],
                  foreground=[("active", TEXT)])
        style.configure("NavActive.TButton", background="#173b3a", foreground=ACCENT,
                        anchor="w", padding=(14, 11), borderwidth=0,
                        font=("Segoe UI Semibold", 10))
        style.map("NavActive.TButton", background=[("active", "#204b49")])
        style.configure("Accent.TButton", background="#277d72", foreground="#ffffff",
                        font=("Segoe UI Semibold", 10), padding=(16, 9))
        style.map("Accent.TButton", background=[("active", "#319889")])
        style.configure("Danger.TButton", background="#693543", foreground="#ffffff",
                        padding=(12, 8))
        style.map("Danger.TButton", background=[("active", "#824251")])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=TEXT, rowheight=38, borderwidth=0)
        style.configure("Treeview.Heading", background=PANEL_ALT, foreground=MUTED,
                        padding=(8, 8), font=("Segoe UI Semibold", 9))
        style.map("Treeview", background=[("selected", "#274c58")],
                  foreground=[("selected", "#ffffff")])
        style.configure("TCheckbutton", background=BG, foreground=TEXT)
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure("Warning.TCheckbutton", background=BG, foreground=WARNING)
        style.map("Warning.TCheckbutton", background=[("active", BG)])

    def _build(self) -> None:
        shell = ttk.Frame(self.root)
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(1, weight=1)
        shell.rowconfigure(0, weight=1)

        sidebar = ttk.Frame(shell, style="Sidebar.TFrame", padding=(14, 20, 14, 14), width=220)
        sidebar.grid(row=0, column=0, sticky="ns")
        sidebar.grid_propagate(False)
        ttk.Label(sidebar, text="RUFUS", style="Sidebar.TLabel",
                  font=("Segoe UI Semibold", 19)).pack(anchor="w", padx=8)
        ttk.Label(sidebar, text="WINDOWS TOOLKIT", style="SidebarMuted.TLabel",
                  font=("Segoe UI Semibold", 8)).pack(anchor="w", padx=9, pady=(0, 24))
        ttk.Separator(sidebar).pack(fill="x", padx=7, pady=(0, 16))

        self.nav_buttons: dict[str, ttk.Button] = {}
        nav_items = (
            ("Overview", "⌂   Overview"),
            ("Catalog", "▦   Explore tweaks"),
            ("Selection", "✓   Your selection"),
            ("Backups", "◷   Restore points"),
            ("Activity", "≡   Activity log"),
        )
        for page, label in nav_items:
            button = ttk.Button(
                sidebar, text=label, style="Nav.TButton",
                command=lambda selected_page=page: self._show_page(selected_page),
            )
            button.pack(fill="x", pady=2)
            self.nav_buttons[page] = button

        ttk.Frame(sidebar, style="Sidebar.TFrame").pack(fill="both", expand=True)
        ttk.Separator(sidebar).pack(fill="x", padx=7, pady=(8, 12))
        self.sidebar_privilege = ttk.Label(sidebar, style="SidebarMuted.TLabel")
        self.sidebar_privilege.pack(anchor="w", padx=8, pady=(0, 4))
        ttk.Label(sidebar, text="Nothing runs without confirmation.",
                  style="SidebarMuted.TLabel", wraplength=175,
                  font=("Segoe UI", 8)).pack(anchor="w", padx=8)

        content = ttk.Frame(shell, padding=(28, 22, 28, 16))
        content.grid(row=0, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(1, weight=1)

        header = ttk.Frame(content)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        header.columnconfigure(0, weight=1)
        self.page_title = ttk.Label(header, text="Overview", style="PageTitle.TLabel")
        self.page_title.grid(row=0, column=0, sticky="w")
        self.page_subtitle = ttk.Label(header, text="", style="Subtitle.TLabel")
        self.page_subtitle.grid(row=1, column=0, sticky="w", pady=(3, 0))
        self.privilege_label = ttk.Label(header, style="Warning.TLabel")
        self.privilege_label.grid(row=0, column=1, sticky="e", padx=(12, 0))
        self.mode_check = ttk.Checkbutton(
            header, text="", variable=self.mode, command=self._toggle_mode,
        )
        self.mode_check.grid(row=1, column=1, sticky="e", padx=(12, 0), pady=(4, 0))
        self._update_privilege_label()

        self.page_stack = ttk.Frame(content)
        self.page_stack.grid(row=1, column=0, sticky="nsew")
        self.page_stack.columnconfigure(0, weight=1)
        self.page_stack.rowconfigure(0, weight=1)
        self.pages: dict[str, ttk.Frame] = {}
        for name in ("Overview", "Catalog", "Selection", "Backups", "Activity"):
            page = ttk.Frame(self.page_stack)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[name] = page

        self.apply_button = ttk.Button(
            header, text="Review selection", style="Accent.TButton", command=self._confirm_apply,
        )
        self.apply_button.grid(row=0, column=2, rowspan=2, padx=(14, 0))
        self.selected_label = ttk.Label(header, text="", style="Accent.TLabel")
        self.selected_label.grid(row=0, column=3, rowspan=2, padx=(12, 0))

        self._build_overview_page(self.pages["Overview"])
        self._build_catalog_tab()
        self._build_selection_tab()
        self._build_backups_tab()
        self._build_activity_tab()

        self.status_label = ttk.Label(content, text=f"{len(FEATURES)} documented tweaks",
                                      style="Muted.TLabel", anchor="w")
        self.status_label.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self._show_page("Overview")

    def _build_overview_page(self, page: ttk.Frame) -> None:
        for column in range(3):
            page.columnconfigure(column, weight=1, uniform="metric")
        page.rowconfigure(2, weight=1)

        hero = ttk.Frame(page, style="Panel.TFrame", padding=(24, 22))
        hero.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 16))
        hero.columnconfigure(0, weight=1)
        ttk.Label(hero, text="A better Windows starts with your choices.",
                  background=PANEL, foreground=TEXT,
                  font=("Segoe UI Semibold", 17)).grid(row=0, column=0, sticky="w")
        ttk.Label(
            hero,
            text="Explore focused, documented tweaks. Read what they do, queue only what you want, and review before applying.",
            background=PANEL, foreground=MUTED, wraplength=760, justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(7, 16))
        ttk.Button(hero, text="Explore tweaks  →", style="Accent.TButton",
                   command=lambda: self._show_page("Catalog")).grid(row=2, column=0, sticky="w")
        ttk.Label(hero, text="NO HIDDEN CHANGES  ·  BACKUPS FOR SUPPORTED SETTINGS",
                  background=PANEL, foreground=ACCENT,
                  font=("Segoe UI Semibold", 8)).grid(row=0, column=1, rowspan=3, padx=(24, 4))

        self.metric_values: dict[str, ttk.Label] = {}
        for col, (key, title, value) in enumerate((
            ("features", "DOCUMENTED TWEAKS", str(len(FEATURES))),
            ("categories", "CATEGORIES", str(len(get_categories()))),
            ("selected", "IN YOUR QUEUE", "0"),
        )):
            card = ttk.Frame(page, style="Panel.TFrame", padding=(18, 15))
            card.grid(row=1, column=col, sticky="ew", padx=(0 if col == 0 else 8, 0), pady=(0, 16))
            ttk.Label(card, text=title, style="CardTitle.TLabel").pack(anchor="w")
            metric = ttk.Label(card, text=value, style="Metric.TLabel")
            metric.pack(anchor="w", pady=(4, 0))
            self.metric_values[key] = metric

        left = ttk.Frame(page, style="Panel.TFrame", padding=20)
        left.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=(0, 8))
        ttk.Label(left, text="Built for deliberate changes", background=PANEL,
                  foreground=TEXT, font=("Segoe UI Semibold", 13)).pack(anchor="w")
        ttk.Label(
            left,
            text="Every item explains what it changes and whether it can be reversed. Your selection is only a queue—nothing happens until you choose Review selection and confirm.",
            background=PANEL, foreground=MUTED, wraplength=620, justify="left",
        ).pack(anchor="w", pady=(10, 18))
        ttk.Separator(left).pack(fill="x", pady=(0, 14))
        self.overview_mode_label = ttk.Label(left, text="", background=PANEL, foreground=ACCENT,
                                             font=("Segoe UI Semibold", 10))
        self.overview_mode_label.pack(anchor="w")
        ttk.Label(left, text="Use Preview Only to test the flow without applying system changes.",
                  background=PANEL, foreground=MUTED).pack(anchor="w", pady=(5, 0))

        right = ttk.Frame(page, style="Panel.TFrame", padding=20)
        right.grid(row=2, column=2, sticky="nsew", padx=(8, 0))
        ttk.Label(right, text="Your workflow", background=PANEL, foreground=TEXT,
                  font=("Segoe UI Semibold", 13)).pack(anchor="w", pady=(0, 12))
        for number, title, description in (
            ("01", "Explore", "Filter by category and search the catalog."),
            ("02", "Choose", "Inspect details, risk, and reversibility."),
            ("03", "Review", "Confirm the queued changes before they run."),
        ):
            step = ttk.Frame(right, style="Panel.TFrame")
            step.pack(fill="x", pady=6)
            ttk.Label(step, text=number, background=PANEL, foreground=ACCENT,
                      font=("Segoe UI Semibold", 10)).pack(side="left", padx=(0, 12))
            text = ttk.Frame(step, style="Panel.TFrame")
            text.pack(side="left", fill="x", expand=True)
            ttk.Label(text, text=title, background=PANEL, foreground=TEXT,
                      font=("Segoe UI Semibold", 10)).pack(anchor="w")
            ttk.Label(text, text=description, background=PANEL, foreground=MUTED,
                      wraplength=220, justify="left").pack(anchor="w", pady=(2, 0))

    def _build_catalog_tab(self) -> None:
        self.catalog_tab = self.pages["Catalog"]
        self.catalog_tab.columnconfigure(1, weight=1)
        self.catalog_tab.rowconfigure(0, weight=1)

        sidebar = ttk.Frame(self.catalog_tab, style="Panel.TFrame", padding=10)
        sidebar.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        ttk.Label(sidebar, text="BROWSE", background=PANEL, foreground=MUTED,
                  font=("Segoe UI Semibold", 9)).pack(anchor="w", padx=8, pady=(6, 8))
        self.category_list = tk.Listbox(
            sidebar, width=22, height=14, bg=PANEL, fg=TEXT,
            selectbackground="#274c58", selectforeground="#ffffff",
            highlightthickness=0, borderwidth=0, activestyle="none",
            font=("Segoe UI", 10), exportselection=False,
        )
        self.category_list.pack(fill="y", expand=True)
        categories = [("ALL", "All features")] + [
            (cat, CATEGORY_LABELS.get(cat, cat)) for cat in get_categories()
        ]
        self.category_items = categories
        for _, label in categories:
            self.category_list.insert("end", label)
        self.category_list.selection_set(0)
        self.category_list.bind("<<ListboxSelect>>", self._category_changed)

        content = ttk.Frame(self.catalog_tab)
        content.grid(row=0, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(1, weight=1)
        top = ttk.Frame(content)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="SEARCH", style="Muted.TLabel").grid(row=0, column=0, padx=(0, 10))
        search = ttk.Entry(top, textvariable=self.query)
        search.grid(row=0, column=1, sticky="ew")
        self.query.trace_add("write", lambda *_: self._refresh_catalog())
        self.catalog_count = ttk.Label(top, text="", style="Muted.TLabel")
        self.catalog_count.grid(row=0, column=2, padx=(12, 0))

        table_frame = ttk.Frame(content)
        table_frame.grid(row=1, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        self.catalog_tree = ttk.Treeview(
            table_frame, columns=("mark", "name", "risk", "reversible"),
            show="headings", selectmode="browse",
        )
        self.catalog_tree.heading("mark", text="IN")
        self.catalog_tree.heading("name", text="FEATURE")
        self.catalog_tree.heading("risk", text="RISK")
        self.catalog_tree.heading("reversible", text="REVERSIBLE")
        self.catalog_tree.column("mark", width=48, minwidth=48, anchor="center", stretch=False)
        self.catalog_tree.column("name", width=400, minwidth=210)
        self.catalog_tree.column("risk", width=100, anchor="center", stretch=False)
        self.catalog_tree.column("reversible", width=110, anchor="center", stretch=False)
        self.catalog_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.catalog_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.catalog_tree.configure(yscrollcommand=scroll.set)
        self.catalog_tree.bind("<<TreeviewSelect>>", self._show_feature_details)
        self.catalog_tree.bind("<Double-1>", self._toggle_current_feature)
        self.catalog_tree.bind("<space>", self._toggle_current_feature)
        self.catalog_tree.bind("<Return>", self._toggle_current_feature)

        details = ttk.Frame(content, style="Panel.TFrame", padding=14)
        details.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        details.columnconfigure(0, weight=1)
        self.detail_title = tk.Label(details, text="Choose a feature to inspect",
                                     bg=PANEL, fg=TEXT, anchor="w",
                                     font=("Segoe UI Semibold", 12))
        self.detail_title.grid(row=0, column=0, sticky="ew")
        self.detail_description = tk.Label(
            details, text="Read what each tweak does before adding it to your selection.",
            bg=PANEL, fg=MUTED, justify="left", anchor="nw", wraplength=680,
            font=("Segoe UI", 10),
        )
        self.detail_description.grid(row=1, column=0, sticky="ew", pady=(6, 10))
        self.toggle_button = ttk.Button(details, text="Add to selection", command=self._toggle_current_feature)
        self.toggle_button.grid(row=2, column=0, sticky="w")

    def _build_selection_tab(self) -> None:
        self.selection_tab = self.pages["Selection"]
        self.selection_tab.columnconfigure(0, weight=1)
        self.selection_tab.rowconfigure(1, weight=1)
        heading = ttk.Frame(self.selection_tab)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        heading.columnconfigure(0, weight=1)
        ttk.Label(heading, text="Selected features", style="PageTitle.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(heading, text="A reviewable queue. Nothing is applied just by selecting it.",
                  style="Subtitle.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.selection_tree = ttk.Treeview(
            self.selection_tab, columns=("name", "category", "risk"),
            show="headings", selectmode="browse",
        )
        for col, label in (("name", "FEATURE"), ("category", "CATEGORY"), ("risk", "RISK")):
            self.selection_tree.heading(col, text=label)
        self.selection_tree.column("name", width=560)
        self.selection_tree.column("category", width=160, anchor="center")
        self.selection_tree.column("risk", width=110, anchor="center")
        self.selection_tree.grid(row=1, column=0, sticky="nsew")
        self.selection_tree.bind("<Double-1>", self._remove_selected_feature)
        buttons = ttk.Frame(self.selection_tab)
        buttons.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        ttk.Button(buttons, text="Remove highlighted", command=self._remove_selected_feature).pack(side="left")
        ttk.Button(buttons, text="Clear selection", command=self._clear_selection).pack(side="left", padx=8)

    def _build_backups_tab(self) -> None:
        self.backups_tab = self.pages["Backups"]
        self.backups_tab.columnconfigure(0, weight=1, uniform="backup")
        self.backups_tab.columnconfigure(1, weight=1, uniform="backup")
        ttk.Label(self.backups_tab, text="Restore points", style="PageTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            self.backups_tab,
            text="A journal of previous values captured before supported system changes.",
            style="Subtitle.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 18))

        reg_card = ttk.Frame(self.backups_tab, style="Panel.TFrame", padding=20)
        reg_card.grid(row=2, column=0, sticky="ew", padx=(0, 8))
        ttk.Label(reg_card, text="REGISTRY SNAPSHOTS", style="CardTitle.TLabel").pack(anchor="w")
        self.registry_backup_count = ttk.Label(reg_card, text="0", style="Metric.TLabel")
        self.registry_backup_count.pack(anchor="w", pady=(5, 0))

        service_card = ttk.Frame(self.backups_tab, style="Panel.TFrame", padding=20)
        service_card.grid(row=2, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(service_card, text="SERVICE SNAPSHOTS", style="CardTitle.TLabel").pack(anchor="w")
        self.service_backup_count = ttk.Label(service_card, text="0", style="Metric.TLabel")
        self.service_backup_count.pack(anchor="w", pady=(5, 0))

        note = ttk.Frame(self.backups_tab, style="Panel.TFrame", padding=20)
        note.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Label(note, text="Restore with care", background=PANEL, foreground=TEXT,
                  font=("Segoe UI Semibold", 12)).pack(anchor="w")
        ttk.Label(
            note,
            text="Restoring replays all recorded registry and service snapshots. It does not reinstall removed apps.",
            background=PANEL, foreground=MUTED, wraplength=680, justify="left",
        ).pack(anchor="w", pady=(6, 14))
        ttk.Button(
            note, text="Review restore…", style="Danger.TButton", command=self._confirm_restore,
        ).pack(anchor="w")

    def _build_activity_tab(self) -> None:
        self.activity_tab = self.pages["Activity"]
        self.activity_tab.columnconfigure(0, weight=1)
        self.activity_tab.rowconfigure(1, weight=1)
        ttk.Label(self.activity_tab, text="Activity", style="PageTitle.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )
        self.activity_text = tk.Text(
            self.activity_tab, bg=PANEL, fg=TEXT, insertbackground=TEXT,
            selectbackground="#274c58", relief="flat", wrap="word",
            font=("Consolas", 10), padx=12, pady=12, state="disabled",
        )
        self.activity_text.grid(row=1, column=0, sticky="nsew")
        self.activity_text.tag_configure("ok", foreground=ACCENT)
        self.activity_text.tag_configure("warn", foreground=WARNING)
        self.activity_text.tag_configure("error", foreground=ERROR)
        ttk.Label(self.activity_tab, text=f"Log file: {self.ctx.log_path}",
                  style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(10, 0))

    def _show_page(self, page: str) -> None:
        page_titles = {
            "Overview": ("Overview", "Your Windows, your call."),
            "Catalog": ("Explore tweaks", "Search, compare, and inspect each change."),
            "Selection": ("Your selection", "Review the tweaks you have queued."),
            "Backups": ("Restore points", "Inspect saved values and review a restore."),
            "Activity": ("Activity log", "Results from actions in this session."),
        }
        title, subtitle = page_titles[page]
        self.page_title.configure(text=title)
        self.page_subtitle.configure(text=subtitle)
        self.pages[page].tkraise()
        for name, button in self.nav_buttons.items():
            button.configure(style="NavActive.TButton" if name == page else "Nav.TButton")
        self.status_label.configure(text=f"{len(FEATURES)} tweaks  ·  {len(self.selected)} selected")

    def _update_privilege_label(self) -> None:
        elevated = is_admin()
        level = "Administrator" if elevated else "Standard user"
        style = "Accent.TLabel" if elevated else "Warning.TLabel"
        self.privilege_label.configure(
            text=f"●  {level}", style=style
        )
        self.sidebar_privilege.configure(
            text=f"●  {level}", style="Sidebar.TLabel" if elevated else "SidebarMuted.TLabel"
        )

    def _toggle_mode(self) -> None:
        self.ctx.dry_run = bool(self.mode.get())
        preview = self.ctx.dry_run
        self.mode_check.configure(
            text="Preview only  ·  no system changes" if preview
                 else "LIVE mode  ·  real system changes",
            style="TCheckbutton" if preview else "Warning.TCheckbutton",
        )
        if hasattr(self, "overview_mode_label"):
            self.overview_mode_label.configure(
                text=("PREVIEW MODE  ·  No system changes will be made."
                      if preview else "LIVE MODE  ·  Confirm carefully before applying.")
            )

    def _category_changed(self, _event: tk.Event) -> None:
        selected = self.category_list.curselection()
        if selected:
            self.current_category = self.category_items[selected[0]][0]
            self._refresh_catalog()

    def _visible_features(self) -> list[Feature]:
        return filter_features(FEATURES, self.current_category, self.query.get())

    def _refresh_catalog(self) -> None:
        if not hasattr(self, "catalog_tree"):
            return
        previous = self.catalog_tree.selection()
        preferred = previous[0] if previous else None
        for item in self.catalog_tree.get_children():
            self.catalog_tree.delete(item)
        visible = self._visible_features()
        for feature in visible:
            self.catalog_tree.insert(
                "", "end", iid=feature.id,
                values=(
                    "✓" if feature.id in self.selected else "＋",
                    feature.name, feature.risk.title(),
                    "Yes" if feature.reversible else "No",
                ),
            )
        self.catalog_count.configure(text=f"{len(visible)} shown")
        if visible:
            feature_id = preferred if preferred in {feature.id for feature in visible} else visible[0].id
            self.catalog_tree.selection_set(feature_id)
            self.catalog_tree.focus(feature_id)
            self._show_feature_details()
        else:
            self.detail_title.configure(text="No matching features")
            self.detail_description.configure(text="Try another search or category.")
            self.toggle_button.configure(state="disabled", text="Add to selection")

    def _selected_catalog_feature(self) -> Feature | None:
        selection = self.catalog_tree.selection()
        return by_id(selection[0]) if selection else None

    def _show_feature_details(self, _event: tk.Event | None = None) -> None:
        feature = self._selected_catalog_feature()
        if not feature:
            return
        risk = "Low risk" if feature.risk == "safe" else "Use with care"
        reversible = "Reversible" if feature.reversible else "Reinstall required to undo"
        self.detail_title.configure(text=feature.name)
        self.detail_description.configure(
            text=f"{feature.id}  ·  {CATEGORY_LABELS.get(feature.category, feature.category)}"
                 f"  ·  {risk}  ·  {reversible}\n"
                 f"{feature.description}"
        )
        selected = feature.id in self.selected
        self.toggle_button.configure(
            text="Remove from selection" if selected else "Add to selection",
            state="normal",
        )

    def _toggle_current_feature(self, _event: tk.Event | None = None) -> str:
        feature = self._selected_catalog_feature()
        if feature:
            if feature.id in self.selected:
                self.selected.remove(feature.id)
            else:
                self.selected.add(feature.id)
            self._refresh_catalog()
            self._refresh_selection()
            self._update_selection_count()
        return "break"

    def _refresh_selection(self) -> None:
        if not hasattr(self, "selection_tree"):
            return
        for item in self.selection_tree.get_children():
            self.selection_tree.delete(item)
        for feature_id in sorted(self.selected):
            feature = by_id(feature_id)
            if feature:
                self.selection_tree.insert(
                    "", "end", iid=feature.id,
                    values=(feature.name, CATEGORY_LABELS.get(feature.category, feature.category),
                            feature.risk.title()),
                )
        self._update_selection_count()

    def _update_selection_count(self) -> None:
        if hasattr(self, "selected_label"):
            self.selected_label.configure(text=f"{len(self.selected)} selected")
        if hasattr(self, "apply_button"):
            self.apply_button.configure(state="normal" if self.selected else "disabled")
        if hasattr(self, "metric_values"):
            self.metric_values["selected"].configure(text=str(len(self.selected)))
        if hasattr(self, "nav_buttons"):
            self.nav_buttons["Selection"].configure(
                text=f"✓   Your selection  ·  {len(self.selected)}"
            )
        if hasattr(self, "status_label"):
            self.status_label.configure(
                text=f"{len(FEATURES)} tweaks  ·  {len(self.selected)} selected"
            )

    def _remove_selected_feature(self, _event: tk.Event | None = None) -> str:
        selection = self.selection_tree.selection()
        if selection:
            self.selected.discard(selection[0])
            self._refresh_selection()
            self._refresh_catalog()
        return "break"

    def _clear_selection(self) -> None:
        self.selected.clear()
        self._refresh_selection()
        self._refresh_catalog()

    def _confirm_apply(self) -> None:
        if not self.selected:
            return
        count = len(self.selected)
        mode = "preview" if self.ctx.dry_run else "LIVE system changes"
        prompt = (
            f"Continue with {mode} for {count} selected feature(s)?\n\n"
            "Review your selection before continuing."
        )
        if not self.ctx.dry_run:
            prompt = (
                f"This will make {count} real changes to Windows.\n\n"
                "A backup is recorded for supported settings. Continue?"
            )
        if not messagebox.askyesno("Review changes", prompt, parent=self.root,
                                   icon="warning" if not self.ctx.dry_run else "question"):
            return

        results: list[tuple[Feature, bool, str]] = []
        for feature_id in sorted(self.selected):
            feature = by_id(feature_id)
            if not feature:
                continue
            try:
                result = feature.apply(self.ctx)
                results.append((feature, result.ok, result.message))
            except SystemActionError as exc:
                results.append((feature, False, str(exc)))
        self.last_results = results
        self._show_results(results)
        self._show_page("Activity")
        self._refresh_backups()
        failures = sum(not ok for _, ok, _ in results)
        self.status_label.configure(
            text=f"Finished  ·  {len(results) - failures} succeeded  ·  {failures} warning(s)"
        )
        messagebox.showinfo(
            "Run complete",
            f"{len(results) - failures} succeeded, {failures} warning(s) or failure(s).\n\n"
            f"Session log: {self.ctx.log_path}",
            parent=self.root,
        )

    def _show_results(self, results: list[tuple[Feature, bool, str]]) -> None:
        self.activity_text.configure(state="normal")
        self.activity_text.delete("1.0", "end")
        if not results:
            self.activity_text.insert("end", "No actions have run in this session.\n")
        for feature, ok, message in results:
            tag = "ok" if ok else "warn"
            label = "OK" if ok else "WARN"
            self.activity_text.insert("end", f"[{label}] ", tag)
            self.activity_text.insert("end", f"{feature.name}\n  {message}\n\n")
        self.activity_text.configure(state="disabled")

    def _refresh_backups(self) -> None:
        if not hasattr(self, "registry_backup_count"):
            return
        reg_count = len(_read_jsonl(REG_BACKUP_FILE))
        service_count = len(_read_jsonl(SVC_BACKUP_FILE))
        self.registry_backup_count.configure(text=str(reg_count))
        self.service_backup_count.configure(text=str(service_count))

    def _confirm_restore(self) -> None:
        mode = "preview the restore" if self.ctx.dry_run else "restore all recorded settings"
        if not messagebox.askyesno(
            "Confirm restore",
            f"This will {mode} from the backup journals. Continue?",
            parent=self.root, icon="warning",
        ):
            return
        try:
            restore_all(self.ctx)
        except SystemActionError as exc:
            messagebox.showerror("Restore failed", str(exc), parent=self.root)
            return
        self._refresh_backups()
        self.status_label.configure(text="Restore pass complete.")
        messagebox.showinfo(
            "Restore complete", f"Restore pass complete.\n\nSession log: {self.ctx.log_path}",
            parent=self.root,
        )


def run(ctx: RunContext) -> None:
    root = tk.Tk()
    DebloaterApp(root, ctx)
    root.mainloop()
