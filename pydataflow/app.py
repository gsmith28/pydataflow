from __future__ import annotations

import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from pydataflow import export_script, project_io, settings
from pydataflow.canvas_controller import CanvasController
from pydataflow.constants import (
    CANVAS_BG,
    CATEGORIES,
    CONTAINER_DEFAULT_H,
    CONTAINER_DEFAULT_W,
    DARK_BG,
    DIM_FG,
    ENTRY_BG,
    NODE_H,
    NODE_W,
    PANEL_BG,
    SELECT_OUTLINE,
    TEXT_FG,
    TOOL_COLORS,
)
from pydataflow.engine import Edge, Node, execute_flow
from pydataflow.history import History
from pydataflow.nodes import all_tools, get_tool
from pydataflow.properties import PropertiesPanel
from pydataflow.renderer import Renderer, _hidden_ids


class FlowApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("PyDataFlow")
        self.root.geometry(settings.get("window_geometry") or "1400x820")
        self.root.minsize(900, 600)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # ── State ──────────────────────────────────────────────────────────
        self.nodes: list[Node] = []
        self.edges: list[Edge] = []
        self.nodes_by_id: dict[str, Node] = {}

        self.selected_ids: set[str] = set()
        self.selected_edge_ids: set[str] = set()
        self.hover_port: tuple | None = None

        self.zoom: float = 1.0
        self.pan_x: float = 40.0
        self.pan_y: float = 40.0

        # drag
        self.drag_node: Node | None = None
        self.drag_offset_x: float = 0.0
        self.drag_offset_y: float = 0.0
        self.drag_children: list[Node] = []
        self.drag_child_offsets: dict = {}

        # marquee (rubber-band multi-select)
        self.marquee: tuple | None = None
        self.marquee_start: tuple | None = None
        self._marquee_additive: bool = False

        # wire
        self.wire_start_node: Node | None = None
        self.wire_start_port: str | None = None
        self.wire_start_dir: str | None = None
        self.wire_pos: tuple | None = None

        # pan
        self.panning: bool = False
        self.pan_start: tuple = (0, 0)
        self.pan_start_off: tuple = (0.0, 0.0)
        self.space_pan: bool = False  # Space held → left-drag pans the canvas

        # resize
        self.resizing: Node | None = None
        self.resize_start_mouse: tuple = (0, 0)
        self.resize_start_size: tuple = (0, 0)

        # project
        self.project_path: str | None = None
        self._dirty: bool = False

        # palette drag-to-canvas
        self.palette_drag_kind: str | None = None
        self.palette_drag_ghost: tk.Toplevel | None = None

        self.controller = CanvasController(self)

        # Undo/redo: created once the UI (and its Edit menu) exists so the
        # initial baseline reflects the empty canvas. See _reset_history.
        self._history: History | None = None

        self._apply_theme()
        self._build_ui()
        self.renderer = Renderer(self.canvas)
        self._reset_history()
        self.root.after(50, self.redraw)

    # ── Theme ───────────────────────────────────────────────────────────────

    def _apply_theme(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        bg, fg, entry, sel = DARK_BG, TEXT_FG, ENTRY_BG, "#3a3a5a"
        btn, btn_a = "#353548", "#454560"
        style.configure(".", background=bg, foreground=fg, font=("Segoe UI", 9))
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=fg)
        style.configure(
            "TButton", background=btn, foreground=fg, borderwidth=1, relief="flat", padding=(6, 3)
        )
        style.map("TButton", background=[("active", btn_a)])
        style.configure("Accent.TButton", background="#3a6fa8", foreground="#ffffff")
        style.map("Accent.TButton", background=[("active", "#4a8fc8")])
        style.configure("TEntry", fieldbackground=entry, foreground=fg, insertcolor=fg)
        style.configure("TCombobox", fieldbackground=entry, foreground=fg, selectbackground=sel)
        style.map("TCombobox", fieldbackground=[("readonly", entry)])
        style.configure("TCheckbutton", background=bg, foreground=fg)
        style.map("TCheckbutton", background=[("active", bg)])
        style.configure("TScrollbar", background=PANEL_BG, troughcolor=bg, arrowcolor=fg)
        style.configure(
            "Treeview", background=entry, foreground=fg, fieldbackground=entry, rowheight=22
        )
        style.configure("Treeview.Heading", background=PANEL_BG, foreground=fg, relief="flat")
        style.map("Treeview", background=[("selected", sel)])
        style.configure("TNotebook", background=bg)
        style.configure("TNotebook.Tab", background=PANEL_BG, foreground=fg, padding=(8, 4))
        style.map("TNotebook.Tab", background=[("selected", sel)])
        style.configure("TPanedwindow", background="#111120")
        style.configure("TLabelframe", background=bg, foreground=fg)
        style.configure("TLabelframe.Label", background=bg, foreground=fg)
        style.configure("TSeparator", background="#3a3a5a")
        self.root.configure(bg=bg)

    # ── UI construction ─────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_menubar()

        # Toolbar
        tb = tk.Frame(self.root, bg="#15152a", height=40)
        tb.pack(fill="x", side="top")
        tb.pack_propagate(False)
        self._build_toolbar(tb)

        # Status bar pinned to the very bottom — packed before the log notebook
        # so it stacks below it.
        self._build_statusbar()

        # Bottom log / preview — packed before the canvas area so it anchors to bottom
        bottom = ttk.Notebook(self.root)
        self._log_text = self._make_log_tab(bottom)
        self._preview_frame = self._make_preview_tab(bottom)
        bottom.pack(fill="x", side="bottom", ipady=4)
        self._log_notebook = bottom

        # Separator between canvas and log
        sep = tk.Frame(self.root, bg="#3a3a5a", height=2)
        sep.pack(fill="x", side="bottom")

        # Top area (horizontal: palette | canvas | props) fills remaining space
        top = tk.PanedWindow(
            self.root, orient="horizontal", bg="#111120", sashwidth=5, sashrelief="flat"
        )
        top.pack(fill="both", expand=True)
        self._top_pane = top

        # Left palette
        pal_outer = tk.Frame(top, bg=PANEL_BG, width=200)
        self._build_palette(pal_outer)
        top.add(pal_outer, minsize=160, width=200)

        # Canvas
        canvas_frame = tk.Frame(top, bg=CANVAS_BG)
        self.canvas = tk.Canvas(
            canvas_frame, bg=CANVAS_BG, highlightthickness=0, cursor="crosshair"
        )
        self.canvas.pack(fill="both", expand=True)
        top.add(canvas_frame, minsize=400)

        # Right properties
        props_outer = tk.Frame(top, bg=PANEL_BG, width=280)
        self.props_panel = PropertiesPanel(props_outer, self)
        top.add(props_outer, minsize=220, width=280)

        self.controller.bind_canvas()
        self._bind_shortcuts()

        # Set horizontal sash positions once window dimensions are known
        self.root.bind("<Configure>", self._on_first_configure)
        self._sash_set = False

    def _on_first_configure(self, _event=None) -> None:
        if self._sash_set:
            return
        w = self.root.winfo_width()
        if w < 100:
            return
        self._sash_set = True
        self._top_pane.sash_place(0, 200, 0)
        self._top_pane.sash_place(1, w - 285, 0)

    def _build_menubar(self) -> None:
        """Top menu bar mirroring the toolbar actions.

        Accelerator labels are display-only; the real bindings live in
        ``_bind_shortcuts``. Kept in sync with that method by hand.
        """
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open…", accelerator="Ctrl+O", command=self.open_project)
        self._recent_menu = tk.Menu(file_menu, tearoff=0)
        file_menu.add_cascade(label="Open Recent", menu=self._recent_menu)
        self._refresh_recent_menu()
        file_menu.add_separator()
        file_menu.add_command(label="Save", accelerator="Ctrl+S", command=self.save_project)
        file_menu.add_command(
            label="Save As…", accelerator="Ctrl+Shift+S", command=self.save_project_as
        )
        file_menu.add_separator()
        file_menu.add_command(label="Export .py…", accelerator="Ctrl+E", command=self.export_python)
        file_menu.add_separator()
        file_menu.add_command(label="Clear Canvas", command=self.clear_canvas)
        file_menu.add_command(label="Exit", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edit_menu.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edit_menu.add_separator()
        edit_menu.add_command(
            label="Delete Selected", accelerator="Del", command=self._delete_selected
        )
        edit_menu.add_command(label="Deselect", accelerator="Esc", command=self._menu_deselect)
        menubar.add_cascade(label="Edit", menu=edit_menu)
        # Indices of the Undo/Redo items, for enable/disable in _refresh_edit_menu.
        self._edit_menu = edit_menu
        self._undo_index = 0
        self._redo_index = 1

        run_menu = tk.Menu(menubar, tearoff=0)
        run_menu.add_command(label="Run Flow", accelerator="F5", command=self.run_flow)
        menubar.add_cascade(label="Run", menu=run_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(
            label="Fit to Window", accelerator="Ctrl+F", command=self.controller.fit_view
        )
        view_menu.add_command(
            label="Reset Zoom", accelerator="Ctrl+0", command=self.controller.reset_zoom
        )
        view_menu.add_command(
            label="Zoom In", accelerator="Ctrl++", command=self.controller.zoom_in
        )
        view_menu.add_command(
            label="Zoom Out", accelerator="Ctrl+-", command=self.controller.zoom_out
        )
        menubar.add_cascade(label="View", menu=view_menu)

        self.root.config(menu=menubar)
        self._menubar = menubar

    def _menu_deselect(self) -> None:
        self._deselect()
        self.redraw()

    def _refresh_recent_menu(self) -> None:
        """Repopulate the Open Recent submenu from settings (existing files only)."""
        m = self._recent_menu
        m.delete(0, "end")
        paths = [p for p in settings.recent_files() if os.path.exists(p)]
        if not paths:
            m.add_command(label="(no recent files)", state="disabled")
            return
        for p in paths:
            m.add_command(label=self._shorten_path(p), command=lambda q=p: self._open_recent(q))
        m.add_separator()
        m.add_command(label="Clear Recent", command=self._clear_recent)

    @staticmethod
    def _shorten_path(path: str, maxlen: int = 52) -> str:
        return path if len(path) <= maxlen else "…" + path[-(maxlen - 1) :]

    def _clear_recent(self) -> None:
        settings.clear_recent()
        self._refresh_recent_menu()

    def _build_toolbar(self, tb: tk.Frame) -> None:
        def btn(text, cmd, accent=False, pad=2):
            style = "Accent.TButton" if accent else "TButton"
            b = ttk.Button(tb, text=text, command=cmd, style=style)
            b.pack(side="left", padx=pad, pady=4)
            return b

        btn("▶  Run", self.run_flow, accent=True)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=4, pady=6)
        btn("Open", self.open_project)
        btn("Save", self.save_project)
        btn("Save As", self.save_project_as)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=4, pady=6)
        btn("Export .py", self.export_python)
        btn("Clear", self.clear_canvas)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=4, pady=6)
        btn("Fit", self.controller.fit_view)
        btn("1:1", self.controller.reset_zoom)

        self._title_var = tk.StringVar(value="PyDataFlow — untitled")
        tk.Label(
            tb, textvariable=self._title_var, bg="#15152a", fg=DIM_FG, font=("Segoe UI", 9)
        ).pack(side="right", padx=12)

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self.root, bg="#15152a", height=22)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self._status_var = tk.StringVar(value="")
        tk.Label(
            bar,
            textvariable=self._status_var,
            bg="#15152a",
            fg=DIM_FG,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side="left", padx=10)
        self._update_status()

    def _update_status(self) -> None:
        """Refresh the bottom status bar; called from redraw() so it always
        mirrors the live graph, selection, and zoom."""
        n, e = len(self.nodes), len(self.edges)
        parts = [
            f"{n} node{'' if n == 1 else 's'}",
            f"{e} edge{'' if e == 1 else 's'}",
            f"zoom {int(round(self.zoom * 100))}%",
        ]
        if self.selected_ids:
            parts.append(f"{len(self.selected_ids)} selected")
        self._status_var.set("   ·   ".join(parts))

    def _build_palette(self, parent: tk.Frame) -> None:
        header = tk.Label(
            parent,
            text="NODES",
            bg=PANEL_BG,
            fg=DIM_FG,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
            padx=8,
        )
        header.pack(fill="x")

        # Type-to-filter search box
        self._palette_search = tk.StringVar()
        self._palette_search.trace_add("write", lambda *_: self._populate_palette())
        search_row = tk.Frame(parent, bg=PANEL_BG)
        search_row.pack(fill="x", padx=6, pady=(2, 4))
        entry = ttk.Entry(search_row, textvariable=self._palette_search)
        entry.pack(fill="x")
        entry.bind("<Escape>", lambda e: self._palette_search.set(""))

        # Scrollable area
        cv = tk.Canvas(parent, bg=PANEL_BG, highlightthickness=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(fill="both", expand=True)

        inner = tk.Frame(cv, bg=PANEL_BG)
        win = cv.create_window((0, 0), window=inner, anchor="nw")

        def _resize(e=None):
            cv.configure(scrollregion=cv.bbox("all"))
            cv.itemconfigure(win, width=cv.winfo_width())

        inner.bind("<Configure>", _resize)
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=cv.winfo_width()))

        def _wheel(e):
            cv.yview_scroll(int(-1 * (e.delta / 120)), "units")
            return "break"

        # Bound to every palette widget so the wheel scrolls regardless of which
        # child the pointer is over (events don't bubble to the canvas otherwise).
        cv.bind("<MouseWheel>", _wheel)
        inner.bind("<MouseWheel>", _wheel)

        # Stash the pieces _populate_palette() needs to rebuild on filter/toggle.
        self._palette_inner = inner
        self._palette_relayout = _resize
        self._palette_wheel = _wheel
        self._populate_palette()

    def _populate_palette(self) -> None:
        """(Re)build the palette body, honouring the search filter and the
        per-category collapsed state. Called on first build, on every keystroke
        in the search box, and whenever a section is toggled."""
        inner = self._palette_inner
        wheel = self._palette_wheel
        for w in inner.winfo_children():
            w.destroy()

        query = self._palette_search.get().strip().lower()
        filtering = bool(query)
        collapsed = set(settings.get("palette_collapsed") or [])
        tool_map = {t.node_type: t for t in all_tools()}

        any_match = False
        for cat_name, kinds in CATEGORIES:
            visible = []
            for kind in kinds:
                tool = tool_map.get(kind)
                if not tool:
                    continue
                if filtering and query not in tool.display_name.lower() and query not in cat_name.lower():
                    continue
                visible.append((kind, tool))
            if not visible:
                continue
            any_match = True
            # While filtering, force every matching section open.
            is_collapsed = (cat_name in collapsed) and not filtering

            hdr = tk.Frame(inner, bg=PANEL_BG, cursor="hand2")
            hdr.pack(fill="x", pady=(8, 0))
            caret = tk.Label(
                hdr,
                text="▸" if is_collapsed else "▾",
                bg=PANEL_BG,
                fg=DIM_FG,
                font=("Segoe UI", 7),
                padx=4,
            )
            caret.pack(side="left")
            cat_lbl = tk.Label(
                hdr,
                text=cat_name.upper(),
                bg=PANEL_BG,
                fg=DIM_FG,
                font=("Segoe UI", 7, "bold"),
                anchor="w",
                pady=4,
            )
            cat_lbl.pack(side="left", fill="x", expand=True)

            for widget in (hdr, caret, cat_lbl):
                if not filtering:
                    widget.bind(
                        "<Button-1>", lambda e, name=cat_name: self._toggle_palette_section(name)
                    )
                widget.bind("<MouseWheel>", wheel)

            if is_collapsed:
                continue

            body = tk.Frame(inner, bg=PANEL_BG)
            body.pack(fill="x")
            for kind, tool in visible:
                self._palette_row(body, kind, tool, wheel)

        if not any_match:
            tk.Label(
                inner,
                text="No matching tools",
                bg=PANEL_BG,
                fg=DIM_FG,
                font=("Segoe UI", 9),
                pady=8,
            ).pack(fill="x")

        self._palette_relayout()

    def _palette_row(self, body: tk.Frame, kind: str, tool, wheel) -> None:
        color = TOOL_COLORS.get(kind, "#4a4a70")
        row = tk.Frame(body, bg=PANEL_BG, cursor="fleur")
        row.pack(fill="x", padx=4, pady=1)
        indicator = tk.Frame(row, bg=color, width=4)
        indicator.pack(side="left", fill="y")
        lbl = tk.Label(
            row,
            text=tool.display_name,
            bg=PANEL_BG,
            fg=TEXT_FG,
            font=("Segoe UI", 9),
            anchor="w",
            padx=6,
            pady=4,
            cursor="fleur",
        )
        lbl.pack(side="left", fill="x", expand=True)

        # Drag-to-canvas: press starts ghost, release on canvas adds node
        for widget in (row, lbl):
            widget.bind(
                "<ButtonPress-1>",
                lambda e, k=kind, c=color: self._palette_drag_start(e, k, c),
            )
            widget.bind("<B1-Motion>", self._palette_drag_motion)
            widget.bind("<ButtonRelease-1>", self._palette_drag_release)
        for widget in (row, lbl, indicator):
            widget.bind("<MouseWheel>", wheel)

        row.bind("<Enter>", lambda e, r=row: r.configure(bg="#333350"))
        row.bind("<Leave>", lambda e, r=row: r.configure(bg=PANEL_BG))
        lbl.bind("<Enter>", lambda e, r=row: r.configure(bg="#333350"))
        lbl.bind("<Leave>", lambda e, r=row: r.configure(bg=PANEL_BG))

    def _toggle_palette_section(self, name: str) -> None:
        collapsed = set(settings.get("palette_collapsed") or [])
        if name in collapsed:
            collapsed.discard(name)
        else:
            collapsed.add(name)
        settings.set("palette_collapsed", sorted(collapsed))
        self._populate_palette()

    def _make_log_tab(self, nb: ttk.Notebook) -> tk.Text:
        frame = ttk.Frame(nb)
        nb.add(frame, text="  Log  ")
        text = tk.Text(
            frame,
            bg="#0d0d1a",
            fg=TEXT_FG,
            font=("Courier New", 8),
            state="disabled",
            relief="flat",
            height=6,
        )
        sb = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        return text

    def _make_preview_tab(self, nb: ttk.Notebook) -> ttk.Frame:
        frame = ttk.Frame(nb)
        nb.add(frame, text="  Preview  ")
        return frame

    # ── Graph operations ─────────────────────────────────────────────────────

    def add_node(self, kind: str, x: float, y: float) -> Node:
        get_tool(kind)
        node = Node(kind, x, y)
        if kind == "container":
            node.params.setdefault("_w", CONTAINER_DEFAULT_W)
            node.params.setdefault("_h", CONTAINER_DEFAULT_H)
            node.params.setdefault("title", "Group")
            node.params.setdefault("color", "#404060")
            node.params.setdefault("_children", [])
        self.nodes.append(node)
        self.nodes_by_id[node.id] = node
        self._update_node_membership(node)
        self.mark_dirty()
        self._select_node(node)
        self.redraw()
        return node

    def delete_node(self, node: Node) -> None:
        self.edges = [e for e in self.edges if e.src_node != node.id and e.dst_node != node.id]
        for c in self.nodes:
            if c.kind == "container":
                kids = c.params.get("_children")
                if kids and node.id in kids:
                    kids.remove(node.id)
        self.nodes.remove(node)
        self.nodes_by_id.pop(node.id, None)
        self.selected_ids.discard(node.id)
        self.props_panel.clear()
        self.mark_dirty()
        self.redraw()

    def toggle_disabled(self, node: Node) -> None:
        node.disabled = not node.disabled
        self.mark_dirty()
        self.redraw()
        self.props_panel.refresh()

    def _add_edge(self, src: Node, src_port: str, dst: Node, dst_port: str) -> None:
        # Remove any existing edge to this input port
        self.edges = [
            e for e in self.edges if not (e.dst_node == dst.id and e.dst_port == dst_port)
        ]
        self.edges.append(Edge(src.id, src_port, dst.id, dst_port))
        self.mark_dirty()

    def _select_node(self, node: Node) -> None:
        self._history_boundary()
        self.selected_ids = {node.id}
        self.selected_edge_ids = set()
        self.props_panel.show_node(node)
        self._update_preview(node)

    def _deselect(self) -> None:
        self._history_boundary()
        self.selected_ids = set()
        self.selected_edge_ids = set()
        self.props_panel.clear()

    def _toggle_select(self, node: Node) -> None:
        """Ctrl+click: add/remove one node from the current selection."""
        self._history_boundary()
        if node.id in self.selected_ids:
            self.selected_ids.discard(node.id)
        else:
            self.selected_ids.add(node.id)
        self.selected_edge_ids = set()
        self._sync_props_to_selection()

    def _sync_props_to_selection(self) -> None:
        """Show the lone selected node's config, or an empty panel when the
        selection is empty or spans several nodes (the status bar shows the
        count in that case)."""
        if len(self.selected_ids) == 1:
            node = self.nodes_by_id.get(next(iter(self.selected_ids)))
            if node is not None:
                self.props_panel.show_node(node)
                self._update_preview(node)
                return
        self.props_panel.clear()

    def _node_world_box(self, node: Node) -> tuple[float, float, float, float]:
        """World-space (x, y, w, h) footprint used for marquee hit-testing."""
        if node.kind == "container":
            return (
                node.x,
                node.y,
                node.params.get("_w", CONTAINER_DEFAULT_W),
                node.params.get("_h", CONTAINER_DEFAULT_H),
            )
        return (node.x, node.y, NODE_W, NODE_H)

    def _select_in_box(
        self, x0: float, y0: float, x1: float, y1: float, additive: bool
    ) -> None:
        """Select every node whose footprint intersects the world-space rect.

        ``additive`` keeps the existing selection (Ctrl+drag); otherwise the
        rect replaces it. Nodes hidden inside a collapsed container are skipped.
        """
        self._history_boundary()
        lo_x, hi_x = sorted((x0, x1))
        lo_y, hi_y = sorted((y0, y1))
        if not additive:
            self.selected_ids = set()
        self.selected_edge_ids = set()
        hidden = _hidden_ids(self)
        for node in self.nodes:
            if node.id in hidden:
                continue
            bx, by, bw, bh = self._node_world_box(node)
            if bx <= hi_x and bx + bw >= lo_x and by <= hi_y and by + bh >= lo_y:
                self.selected_ids.add(node.id)
        self._sync_props_to_selection()

    def _drag_companions(self, node: Node) -> list[Node]:
        """Nodes that move alongside ``node`` during a drag: the rest of a
        multi-node selection, plus the children of any expanded container in
        the moving set. The primary ``node`` itself is excluded."""
        moving: dict[str, Node] = {}
        if len(self.selected_ids) > 1 and node.id in self.selected_ids:
            for nid in self.selected_ids:
                if nid != node.id and nid in self.nodes_by_id:
                    moving[nid] = self.nodes_by_id[nid]
        for leader in [node, *list(moving.values())]:
            if leader.kind == "container" and not leader.params.get("collapsed"):
                for child in self._container_children(leader):
                    moving.setdefault(child.id, child)
        moving.pop(node.id, None)
        return list(moving.values())

    # ── Keyboard shortcuts ───────────────────────────────────────────────────

    # Widget classes that consume their own key events (typing); bare-key
    # shortcuts defer to these so the user can edit param values freely.
    _TEXT_CLASSES = frozenset(
        {"Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox", "Listbox"}
    )

    def _typing_focus(self) -> bool:
        """True when keyboard focus is inside a text-entry widget."""
        w = self.root.focus_get()
        if w is None:
            return False
        try:
            return w.winfo_class() in self._TEXT_CLASSES
        except Exception:
            return False

    def _bind_shortcuts(self) -> None:
        r = self.root
        # File / run — Ctrl-chords fire even while a field has focus.
        r.bind("<Control-s>", lambda e: self._shortcut(self.save_project))
        r.bind("<Control-S>", lambda e: self._shortcut(self.save_project_as))  # Ctrl+Shift+S
        r.bind("<Control-o>", lambda e: self._shortcut(self.open_project))
        r.bind("<Control-e>", lambda e: self._shortcut(self.export_python))
        r.bind("<F5>", lambda e: self._shortcut(self.run_flow))
        r.bind("<Control-r>", lambda e: self._shortcut(self.run_flow))
        # Undo / redo (Ctrl+Z, Ctrl+Y, and Ctrl+Shift+Z for redo).
        r.bind("<Control-z>", lambda e: self._shortcut(self.undo))
        r.bind("<Control-y>", lambda e: self._shortcut(self.redo))
        r.bind("<Control-Z>", lambda e: self._shortcut(self.redo))
        # View
        r.bind("<Control-f>", lambda e: self._shortcut(self.controller.fit_view))
        r.bind("<Control-0>", lambda e: self._shortcut(self.controller.reset_zoom))
        for seq in ("<Control-equal>", "<Control-plus>", "<Control-KP_Add>"):
            r.bind(seq, lambda e: self._shortcut(self.controller.zoom_in))
        for seq in ("<Control-minus>", "<Control-KP_Subtract>"):
            r.bind(seq, lambda e: self._shortcut(self.controller.zoom_out))
        # Bare keys — guarded so they never hijack text editing.
        r.bind("<Delete>", self._on_delete_key)
        r.bind("<BackSpace>", self._on_delete_key)
        r.bind("<Escape>", self._on_escape_key)
        # Hold Space to pan with a left-drag (released restores normal drag).
        r.bind("<KeyPress-space>", self._on_space_press)
        r.bind("<KeyRelease-space>", self._on_space_release)

    def _shortcut(self, fn) -> str:
        """Run a toolbar action from a key binding and swallow the event."""
        fn()
        return "break"

    def _on_delete_key(self, event):
        if self._typing_focus():
            return None
        self._delete_selected()
        return "break"

    def _on_escape_key(self, event):
        if self._typing_focus():
            return None
        if self.wire_start_node or self.marquee_start is not None:
            self.controller.reset_interaction()
        self._deselect()
        self.redraw()
        return "break"

    def _on_space_press(self, event):
        # Arm Space-pan unless the user is typing in a field (then space is text).
        if self._typing_focus():
            return None
        if not self.space_pan:
            self.space_pan = True
            try:
                self.canvas.config(cursor="fleur")
            except tk.TclError:
                pass
        return None

    def _on_space_release(self, event):
        if self.space_pan:
            self.space_pan = False
            try:
                self.canvas.config(cursor="")
            except tk.TclError:
                pass
        return None

    def _delete_selected(self) -> None:
        """Delete every selected node and edge as a single undo step."""
        nodes = [self.nodes_by_id[i] for i in list(self.selected_ids) if i in self.nodes_by_id]
        if not nodes and not self.selected_edge_ids:
            return
        # Suspend history so the per-node deletes coalesce into one entry.
        if self._history is not None:
            self._history.suspend()
        try:
            for node in nodes:
                self.delete_node(node)
            if self.selected_edge_ids:
                self.edges = [e for e in self.edges if e.id not in self.selected_edge_ids]
                self.selected_edge_ids = set()
        finally:
            if self._history is not None:
                self._history.resume()
        self.mark_dirty()
        self.redraw()

    # ── Container ────────────────────────────────────────────────────────────

    def _container_children(self, container: Node) -> list[Node]:
        ids = container.params.get("_children", [])
        return [self.nodes_by_id[i] for i in ids if i in self.nodes_by_id]

    def _node_in_container(self, node: Node, container: Node) -> bool:
        w = container.params.get("_w", CONTAINER_DEFAULT_W)
        h = container.params.get("_h", CONTAINER_DEFAULT_H)
        return (
            container.x <= node.x <= container.x + w
            and container.y <= node.y <= container.y + h
        )

    def _container_containing(self, node: Node) -> Node | None:
        for c in self.nodes:
            if c.kind == "container" and c.id != node.id and self._node_in_container(node, c):
                return c
        return None

    def _update_node_membership(self, node: Node) -> None:
        """Recompute which container (if any) owns ``node`` based on its position.

        Called only when a node is added or actually dragged — never on container
        resize — so resizing a container never silently adopts a node beneath it.
        """
        if node.kind == "container":
            return
        for c in self.nodes:
            if c.kind == "container":
                kids = c.params.get("_children")
                if kids and node.id in kids:
                    kids.remove(node.id)
        parent = self._container_containing(node)
        if parent is not None:
            parent.params.setdefault("_children", []).append(node.id)
            self._grow_container_to_fit(parent)

    def _grow_container_to_fit(self, container: Node) -> None:
        """Expand the container so it fully encloses its children's footprint.

        Grow-only: a child dragged to or past an edge pushes the boundary out,
        but this never shrinks the container (manual resize handles that).
        """
        min_w, min_h = self._container_min_size(container)
        container.params["_w"] = max(container.params.get("_w", CONTAINER_DEFAULT_W), min_w)
        container.params["_h"] = max(container.params.get("_h", CONTAINER_DEFAULT_H), min_h)

    def _container_min_size(self, container: Node) -> tuple[float, float]:
        """Smallest (w, h) that still encloses every child node's footprint.

        The resize handle is the bottom-right corner, so the container's top-left
        stays put; the minimum is driven by how far each child extends right/down.
        Falls back to the absolute floor (80, 50) when there are no children.
        """
        children = self._container_children(container)
        if not children:
            return 80.0, 50.0
        pad = 12.0
        min_w = max(c.x + NODE_W - container.x for c in children) + pad
        min_h = max(c.y + NODE_H - container.y for c in children) + pad
        return max(80.0, min_w), max(50.0, min_h)

    def _collapse_container(self, container: Node) -> None:
        children = self._container_children(container)
        container.params["_child_offsets"] = {
            c.id: (c.x - container.x, c.y - container.y) for c in children
        }
        container.params["collapsed"] = True
        self.mark_dirty()

    def _expand_container(self, container: Node) -> None:
        offsets = container.params.get("_child_offsets", {})
        for node in self.nodes:
            if node.id in offsets:
                ox, oy = offsets[node.id]
                node.x = container.x + ox
                node.y = container.y + oy
        container.params["collapsed"] = False
        container.params.pop("_child_offsets", None)
        self.mark_dirty()

    # ── Palette drag-to-canvas ───────────────────────────────────────────────

    def _palette_drag_start(self, event, kind: str, color: str) -> None:
        self.palette_drag_kind = kind
        tool = get_tool(kind)
        ghost = tk.Toplevel(self.root)
        ghost.overrideredirect(True)
        try:
            ghost.attributes("-alpha", 0.80)
            ghost.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(
            ghost,
            text=f"  {tool.display_name}  ",
            bg=color,
            fg="#ffffff",
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=6,
            relief="flat",
        ).pack()
        ghost.geometry(f"+{event.x_root + 12}+{event.y_root + 12}")
        self.palette_drag_ghost = ghost

    def _palette_drag_motion(self, event) -> None:
        if self.palette_drag_ghost:
            self.palette_drag_ghost.geometry(f"+{event.x_root + 12}+{event.y_root + 12}")
            # Highlight canvas edge when hovering over it
            cx = self.canvas.winfo_rootx()
            cy = self.canvas.winfo_rooty()
            cw = self.canvas.winfo_width()
            ch = self.canvas.winfo_height()
            over = cx <= event.x_root <= cx + cw and cy <= event.y_root <= cy + ch
            self.canvas.configure(
                highlightthickness=2 if over else 0, highlightbackground=SELECT_OUTLINE
            )

    def _palette_drag_release(self, event) -> None:
        self.canvas.configure(highlightthickness=0)
        if self.palette_drag_ghost:
            self.palette_drag_ghost.destroy()
            self.palette_drag_ghost = None
        kind = self.palette_drag_kind
        self.palette_drag_kind = None
        if not kind:
            return
        cx = self.canvas.winfo_rootx()
        cy = self.canvas.winfo_rooty()
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cx <= event.x_root <= cx + cw and cy <= event.y_root <= cy + ch:
            sx = event.x_root - cx
            sy = event.y_root - cy
            wx, wy = self.controller.s2w(sx, sy)
            self.add_node(kind, wx, wy)

    # ── Redraw ───────────────────────────────────────────────────────────────

    def redraw(self) -> None:
        self.renderer.redraw(self)
        if hasattr(self, "_status_var"):
            self._update_status()

    # ── Execution ────────────────────────────────────────────────────────────

    def run_flow(self) -> None:
        self._log_clear()
        self._log("Running flow…")
        try:
            execute_flow(self.nodes, self.edges, log=self._log)
            failed = sum(1 for n in self.nodes if n.status == "failed")
            skipped = sum(1 for n in self.nodes if n.status == "skipped")
            if failed:
                bits = [f"{failed} failed"]
                if skipped:
                    bits.append(f"{skipped} skipped")
                self._log(f"Done with errors — {', '.join(bits)}.", "error")
            elif skipped:
                self._log(f"Done ✓ ({skipped} skipped).")
            else:
                self._log("Done ✓")
        except Exception as e:
            self._log(f"Flow failed: {e}", "error")
        self.redraw()
        # Refresh properties to show result counts
        self.props_panel.refresh()
        # Show preview for selected node
        for nid in self.selected_ids:
            node = self.nodes_by_id.get(nid)
            if node:
                self._update_preview(node)
                # Auto-open table viewers for show_table nodes
                if node.kind == "show_table" and node.result:
                    df = node.result.get("_show_viewer") or node.result.get("data")
                    if df is not None and hasattr(df, "columns"):
                        _open_table_window(self.root, f"Show Table [{node.id}]", df)

    # ── Preview ──────────────────────────────────────────────────────────────

    def _update_preview(self, node: Node) -> None:
        for w in self._preview_frame.winfo_children():
            w.destroy()
        if not node.result:
            ttk.Label(
                self._preview_frame, text="No data — run the flow first.", foreground=DIM_FG
            ).pack(expand=True)
            return

        # Port buttons if multiple outputs
        ports = [(p, df) for p, df in node.result.items() if hasattr(df, "columns")]
        if not ports:
            ttk.Label(self._preview_frame, text="No tabular output.", foreground=DIM_FG).pack(
                expand=True
            )
            return

        if len(ports) > 1:
            btn_bar = ttk.Frame(self._preview_frame)
            btn_bar.pack(fill="x")
            for pname, pdf in ports:

                def show_port(df=pdf, lbl=pname):
                    self._render_preview_df(df, lbl)

                ttk.Button(btn_bar, text=pname, command=show_port).pack(side="left", padx=2, pady=2)

        self._render_preview_df(ports[0][1], ports[0][0])

    def _render_preview_df(self, df, label: str = "") -> None:
        # Clear existing tree
        for w in self._preview_frame.winfo_children():
            if isinstance(w, (ttk.Frame, tk.Frame)):
                if hasattr(w, "_is_tree_frame"):
                    w.destroy()

        cols = list(df.columns)
        limit = min(200, len(df))
        frame = ttk.Frame(self._preview_frame)
        frame._is_tree_frame = True  # type: ignore
        frame.pack(fill="both", expand=True)

        tree = ttk.Treeview(frame, columns=cols, show="headings", height=5)
        vs = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        hs = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)

        for col in cols:
            tree.heading(col, text=col)
            tree.column(col, width=max(60, min(180, len(str(col)) * 9)), minwidth=40)

        # Summary belongs to the tree frame so it is cleared on the next render.
        ttk.Label(
            frame,
            text=f"{label}  {len(df):,} rows × {len(df.columns)} cols  (showing {limit})",
            foreground=DIM_FG,
            font=("Segoe UI", 8),
        ).pack(side="bottom")
        hs.pack(side="bottom", fill="x")
        vs.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        for _, row in df.head(limit).iterrows():
            tree.insert("", "end", values=[str(v) if v is not None else "" for v in row])

    def show_table_viewer(self, node: Node) -> None:
        if not node.result:
            return
        for port, df in node.result.items():
            if hasattr(df, "columns"):
                tool = get_tool(node.kind)
                title = f"{tool.display_name if tool else node.kind} [{node.id}] — {port}"
                _open_table_window(self.root, title, df)
                break

    # ── Logging ──────────────────────────────────────────────────────────────

    def _log(self, msg: str, level: str = "info") -> None:
        t = self._log_text
        t.configure(state="normal")
        tag_colors = {"error": "#ff6666", "warning": "#ffaa44", "info": TEXT_FG}
        color = tag_colors.get(level, TEXT_FG)
        t.tag_configure(level, foreground=color)
        t.insert("end", msg + "\n", level)
        t.see("end")
        t.configure(state="disabled")

    def _log_clear(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")

    # ── Undo / redo ──────────────────────────────────────────────────────────

    def _snapshot(self) -> str:
        """Serialise the current graph to a JSON string (a frozen deep copy)."""
        return json.dumps(project_io.serialize(self.nodes, self.edges))

    def _restore(self, snap: str) -> None:
        """Replace the live graph with a snapshot and refresh the UI.

        Selection, the properties panel and any in-progress interaction are
        reset because they may reference nodes that no longer exist. Computed
        results (node.result / exec_ms) are runtime-only and not snapshotted,
        so previews and badges clear until the next run — same as on load.
        """
        raw = json.loads(snap)
        self.nodes, self.edges = project_io.deserialize(raw)
        self.nodes_by_id = {n.id: n for n in self.nodes}
        self.controller.reset_interaction()
        self.selected_ids = set()
        self.selected_edge_ids = set()
        self.props_panel.clear()
        self._dirty = True
        self._update_title()
        self.redraw()

    def _reset_history(self) -> None:
        """Start a fresh history with the current graph as the clean baseline."""
        self._history = History(self._snapshot())
        self._refresh_edit_menu()

    def _history_boundary(self) -> None:
        """End the current coalescing run (selection change / gesture end)."""
        if self._history is not None:
            self._history.reset_coalesce()

    def _refresh_edit_menu(self) -> None:
        m = getattr(self, "_edit_menu", None)
        if m is None or self._history is None:
            return
        m.entryconfig(self._undo_index, state="normal" if self._history.can_undo else "disabled")
        m.entryconfig(self._redo_index, state="normal" if self._history.can_redo else "disabled")

    def undo(self) -> None:
        if self._history is None:
            return
        snap = self._history.undo(self._snapshot())
        if snap is None:
            return
        self._restore(snap)
        self._refresh_edit_menu()

    def redo(self) -> None:
        if self._history is None:
            return
        snap = self._history.redo(self._snapshot())
        if snap is None:
            return
        self._restore(snap)
        self._refresh_edit_menu()

    # ── Project operations ───────────────────────────────────────────────────

    def mark_dirty(self, coalesce_key: object | None = None) -> None:
        self._dirty = True
        self._update_title()
        if self._history is not None:
            self._history.commit(self._snapshot(), coalesce_key)
            self._refresh_edit_menu()

    def _update_title(self) -> None:
        name = os.path.basename(self.project_path) if self.project_path else "untitled"
        dirty_star = " *" if self._dirty else ""
        self._title_var.set(f"PyDataFlow — {name}{dirty_star}")

    def save_project(self) -> None:
        if not self.project_path:
            self.save_project_as()
            return
        project_io.save_project(self.project_path, self.nodes, self.edges)
        self._dirty = False
        self._update_title()
        self._log(f"Saved: {self.project_path}")
        settings.add_recent(self.project_path)
        self._refresh_recent_menu()

    def save_project_as(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("PyDataFlow project", "*.json"), ("All", "*.*")],
            title="Save project",
            initialdir=settings.last_dir(),
        )
        if path:
            settings.remember_path(path)
            self.project_path = path
            self.save_project()

    def open_project(self) -> None:
        if self._dirty and not messagebox.askyesno("Unsaved changes", "Discard unsaved changes?"):
            return
        path = filedialog.askopenfilename(
            filetypes=[("PyDataFlow project", "*.json"), ("All", "*.*")],
            title="Open project",
            initialdir=settings.last_dir(),
        )
        if path:
            self._load_project_path(path)

    def _open_recent(self, path: str) -> None:
        if not os.path.exists(path):
            messagebox.showerror("Open recent", f"File not found:\n{path}")
            self._refresh_recent_menu()
            return
        if self._dirty and not messagebox.askyesno("Unsaved changes", "Discard unsaved changes?"):
            return
        self._load_project_path(path)

    def _load_project_path(self, path: str) -> None:
        settings.remember_path(path)
        try:
            nodes, edges = project_io.load_project(path)
        except Exception as e:
            messagebox.showerror("Load error", str(e))
            return
        self.nodes = nodes
        self.edges = edges
        self.nodes_by_id = {n.id: n for n in nodes}
        self.project_path = path
        self._dirty = False
        self._update_title()
        self._deselect()
        self._reset_history()  # a freshly loaded project is the new baseline
        self.controller.fit_view()
        settings.add_recent(path)
        self._refresh_recent_menu()

    def export_python(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".py",
            filetypes=[("Python script", "*.py"), ("All", "*.*")],
            title="Export Python",
            initialdir=settings.last_dir(),
        )
        if path:
            settings.remember_path(path)
            code = export_script.generate_python(self.nodes, self.edges)
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            self._log(f"Exported: {path}")

    def clear_canvas(self) -> None:
        if self._dirty and not messagebox.askyesno("Clear canvas", "Clear all nodes?"):
            return
        if not self.nodes and not self.edges:
            return
        self.nodes.clear()
        self.edges.clear()
        self.nodes_by_id.clear()
        self._deselect()
        self.mark_dirty()  # undoable: history keeps the pre-clear graph
        self.redraw()

    # ── Run ──────────────────────────────────────────────────────────────────

    def _on_close(self) -> None:
        # Guard against losing unsaved work when the window's X button or
        # File ▸ Exit fires. Save / Don't Save / Cancel:
        #   Yes  → save, then close only if the save actually completed
        #   No   → close, discarding changes
        #   Cancel (or dialog dismissed) → stay open
        if self._dirty:
            resp = messagebox.askyesnocancel(
                "Unsaved changes", "Save changes before closing?"
            )
            if resp is None:
                return
            if resp:
                self.save_project()
                if self._dirty:  # Save As was cancelled — abort the close
                    return
        settings.set("window_geometry", self.root.winfo_geometry())
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


# ── Module-level table viewer (also used by main.py) ─────────────────────────


def _open_table_window(root: tk.Tk | tk.Toplevel, title: str, df) -> None:
    win = tk.Toplevel(root)
    win.title(title)
    win.configure(bg=PANEL_BG)
    win.geometry("900x520")

    cols = list(df.columns)
    frame = ttk.Frame(win)
    frame.pack(fill="both", expand=True)

    tree = ttk.Treeview(frame, columns=cols, show="headings")
    vs = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    hs = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)

    for col in cols:
        tree.heading(col, text=str(col))
        tree.column(col, width=max(60, min(180, len(str(col)) * 9)), minwidth=40)

    hs.pack(side="bottom", fill="x")
    vs.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)

    limit = min(500, len(df))
    for _, row in df.head(limit).iterrows():
        tree.insert("", "end", values=[str(v) if v is not None else "" for v in row])

    ttk.Label(
        win,
        text=f"{len(df):,} rows × {len(df.columns)} cols  (showing {limit})",
        background=PANEL_BG,
        foreground=DIM_FG,
    ).pack(pady=4)
