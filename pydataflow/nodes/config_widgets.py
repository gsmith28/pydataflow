"""
tkinter widget-builder helpers for tool configuration panels.

``ConfigWidgets`` is a mixin every concrete tool inherits alongside
``BaseTool``. Splitting these helpers out of ``nodes.base`` keeps the base
class — and therefore the whole execution engine — importable without tkinter
(headless CLI, tests, CI).

To preserve that guarantee this module performs **no tkinter import at module
scope**: each helper imports tkinter locally, so merely importing the mixin (as
every ``nodes`` module does) never pulls in tkinter. The imports only fire when
a helper actually runs, which only happens while building the GUI.

The mixin is always combined with ``BaseTool`` (e.g. ``class Sort(ConfigWidgets,
BaseTool)``); ``add_column_multiselect`` relies on ``BaseTool._normalize_columns``
being present via that pairing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import tkinter as tk


class ConfigWidgets:
    """Reusable tkinter widgets for ``build_config``.

    Every method builds one labelled widget into *parent*, wires it to keep
    *params* in sync, and calls *on_change* after each edit so the canvas
    redraws and the project is marked dirty.
    """

    def _lbl(self, parent: tk.Widget, text: str, row: int) -> None:
        from tkinter import ttk

        ttk.Label(parent, text=text).grid(row=row, column=0, sticky="nw", padx=(4, 2), pady=2)
        parent.columnconfigure(1, weight=1)

    def add_entry(
        self,
        parent: tk.Widget,
        label: str,
        key: str,
        params: dict,
        on_change,
        row: int,
        width: int = 22,
    ) -> tk.StringVar:
        import tkinter as tk
        from tkinter import ttk

        var = tk.StringVar(value=str(params.get(key, "")))

        def _cb(*_):
            params[key] = var.get()
            on_change()

        var.trace_add("write", _cb)
        self._lbl(parent, label, row)
        ttk.Entry(parent, textvariable=var, width=width).grid(
            row=row, column=1, sticky="ew", padx=4, pady=2
        )
        return var

    def add_combobox(
        self,
        parent: tk.Widget,
        label: str,
        key: str,
        values: list[str],
        params: dict,
        on_change,
        row: int,
    ) -> tk.StringVar:
        import tkinter as tk
        from tkinter import ttk

        cur = str(params.get(key, values[0] if values else ""))
        var = tk.StringVar(value=cur)

        def _cb(*_):
            params[key] = var.get()
            on_change()

        var.trace_add("write", _cb)
        self._lbl(parent, label, row)
        ttk.Combobox(parent, textvariable=var, values=values, state="readonly").grid(
            row=row, column=1, sticky="ew", padx=4, pady=2
        )
        return var

    def add_checkbox(
        self, parent: tk.Widget, label: str, key: str, params: dict, on_change, row: int
    ) -> tk.BooleanVar:
        import tkinter as tk
        from tkinter import ttk

        var = tk.BooleanVar(value=bool(params.get(key, False)))

        def _cb(*_):
            params[key] = var.get()
            on_change()

        var.trace_add("write", _cb)
        ttk.Checkbutton(parent, text=label, variable=var).grid(
            row=row, column=0, columnspan=2, sticky="w", padx=4, pady=2
        )
        return var

    def add_file_picker(
        self,
        parent: tk.Widget,
        label: str,
        key: str,
        params: dict,
        on_change,
        row: int,
        filetypes: list | None = None,
        save: bool = False,
        default_ext: str = "",
    ) -> tk.StringVar:
        import tkinter as tk
        from tkinter import filedialog, ttk

        from pydataflow import settings

        var = tk.StringVar(value=str(params.get(key, "")))

        def _cb(*_):
            params[key] = var.get()
            on_change()

        var.trace_add("write", _cb)

        def browse():
            ft = filetypes or [("All files", "*.*")]
            if save:
                p = filedialog.asksaveasfilename(
                    filetypes=ft, defaultextension=default_ext, initialdir=settings.last_dir()
                )
            else:
                p = filedialog.askopenfilename(filetypes=ft, initialdir=settings.last_dir())
            if p:
                settings.remember_path(p)
                var.set(p)

        self._lbl(parent, label, row)
        fr = ttk.Frame(parent)
        fr.grid(row=row, column=1, sticky="ew", padx=4, pady=2)
        fr.columnconfigure(0, weight=1)
        ttk.Entry(fr, textvariable=var).grid(row=0, column=0, sticky="ew")
        ttk.Button(fr, text="…", width=3, command=browse).grid(row=0, column=1, padx=(2, 0))
        return var

    def add_column_dropdown(
        self,
        parent: tk.Widget,
        label: str,
        key: str,
        params: dict,
        on_change,
        row: int,
        columns: list[str],
    ) -> tk.StringVar:
        import tkinter as tk
        from tkinter import ttk

        vals = columns or []
        cur = str(params.get(key, ""))
        var = tk.StringVar(value=cur)

        def _cb(*_):
            params[key] = var.get()
            on_change()

        var.trace_add("write", _cb)
        self._lbl(parent, label, row)
        cb = ttk.Combobox(parent, textvariable=var, values=vals)
        cb.grid(row=row, column=1, sticky="ew", padx=4, pady=2)
        return var

    def add_column_multiselect(
        self,
        parent: tk.Widget,
        label: str,
        key: str,
        params: dict,
        on_change,
        row: int,
        columns: list[str],
    ) -> tk.Listbox:
        import tkinter as tk
        from tkinter import ttk

        cols = columns or []
        current = self._normalize_columns(params.get(key))

        self._lbl(parent, label, row)
        fr = ttk.Frame(parent)
        fr.grid(row=row, column=1, sticky="ew", padx=4, pady=2)
        fr.columnconfigure(0, weight=1)

        lb = tk.Listbox(
            fr,
            selectmode=tk.MULTIPLE,
            height=5,
            bg="#1a1a28",
            fg="#c0c0d8",
            selectbackground="#5588ff",
            exportselection=False,
            font=("Segoe UI", 8),
        )
        sb = ttk.Scrollbar(fr, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.grid(row=0, column=0, sticky="ew")
        sb.grid(row=0, column=1, sticky="ns")

        for col in cols:
            lb.insert(tk.END, col)
        for i, col in enumerate(cols):
            if col in current:
                lb.selection_set(i)

        def on_sel(event=None):
            sel = [cols[i] for i in lb.curselection()]
            params[key] = sel
            on_change()

        lb.bind("<<ListboxSelect>>", on_sel)
        return lb

    def add_textarea(
        self,
        parent: tk.Widget,
        label: str,
        key: str,
        params: dict,
        on_change,
        row: int,
        height: int = 4,
    ) -> tk.Text:
        import tkinter as tk
        from tkinter import ttk

        if label:
            self._lbl(parent, label, row)
            col = 1
        else:
            col = 0

        fr = ttk.Frame(parent)
        fr.grid(row=row, column=col, columnspan=(2 - col), sticky="ew", padx=4, pady=2)
        fr.columnconfigure(0, weight=1)

        ta = tk.Text(
            fr,
            height=height,
            bg="#1a1a28",
            fg="#c0c0d8",
            insertbackground="#ffffff",
            font=("Segoe UI", 8),
            wrap="word",
            relief="flat",
        )
        sb = ttk.Scrollbar(fr, orient="vertical", command=ta.yview)
        ta.configure(yscrollcommand=sb.set)
        ta.grid(row=0, column=0, sticky="ew")
        sb.grid(row=0, column=1, sticky="ns")
        ta.insert("1.0", str(params.get(key, "")))

        def on_key(event=None):
            params[key] = ta.get("1.0", "end-1c")
            on_change()

        ta.bind("<KeyRelease>", on_key)
        return ta

    def add_dynamic_rows(
        self,
        parent: tk.Widget,
        key: str,
        params: dict,
        on_change,
        fields: list[dict],
        default_row: dict | None = None,
        add_label: str = "+ Add row",
    ) -> None:
        """
        fields: list of {"key": str, "label": str, "type": "entry"|"combobox",
                          "values": [...], "width": int}
        """
        import tkinter as tk
        from tkinter import ttk

        rows: list[dict] = params.setdefault(key, [])

        container = ttk.Frame(parent)
        container.grid(
            row=parent.grid_size()[1], column=0, columnspan=2, sticky="ew", padx=4, pady=2
        )
        parent.columnconfigure(0, weight=1)

        def rebuild():
            for w in container.winfo_children():
                w.destroy()
            for ri, rdata in enumerate(rows):
                rf = ttk.Frame(container)
                rf.pack(fill="x", pady=1)
                for _fi, fdef in enumerate(fields):
                    fkey = fdef["key"]
                    ftype = fdef.get("type", "entry")
                    fwidth = fdef.get("width", 10)
                    if ftype == "combobox":
                        fvals = fdef.get("values", [])
                        var = tk.StringVar(value=str(rdata.get(fkey, fvals[0] if fvals else "")))

                        def _cb(*_, r=rdata, k=fkey, v=var):
                            r[k] = v.get()
                            on_change()

                        var.trace_add("write", _cb)
                        ttk.Combobox(
                            rf, textvariable=var, values=fvals, state="readonly", width=fwidth
                        ).pack(side="left", padx=1)
                    else:
                        var = tk.StringVar(value=str(rdata.get(fkey, "")))

                        def _cb(*_, r=rdata, k=fkey, v=var):
                            r[k] = v.get()
                            on_change()

                        var.trace_add("write", _cb)
                        ttk.Entry(rf, textvariable=var, width=fwidth).pack(side="left", padx=1)

                def remove_row(i=ri):
                    rows.pop(i)
                    rebuild()
                    on_change()

                ttk.Button(rf, text="×", width=2, command=remove_row).pack(side="left", padx=1)

            def add_row():
                rows.append(dict(default_row or {f["key"]: "" for f in fields}))
                rebuild()
                on_change()

            ttk.Button(container, text=add_label, command=add_row).pack(anchor="w", pady=(2, 0))

        rebuild()
