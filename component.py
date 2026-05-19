# Filename: BASE/tools/installed/canvas/component.py
"""
Canvas Tool - GUI Component
Renders the agent's canvas scene using tk.Canvas.
Subscribes to the tool's listener system for live redraws.

User input panel exposes every agent command via per-command tabs:
  Draw | Text | Line | Note | Get | Delete | Clear
A result/output panel below the tabs displays canvas.get output and
command feedback so the user always knows what happened.
"""
import asyncio
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Optional, Any
from BASE.interface.gui_themes import DarkTheme


# ── Named color palette ────────────────────────────────────────────────────────
_NAMED_COLORS = {
    'blue':   '#4fc3f7',
    'green':  '#81c784',
    'red':    '#ef5350',
    'yellow': '#ffe082',
    'purple': '#ce93d8',
    'orange': '#ffb74d',
    'teal':   '#4db6ac',
    'white':  '#ffffff',
    'gray':   '#9e9e9e',
    'dark':   '#37474f',
}

_PALETTE_NAMES = list(_NAMED_COLORS.keys())


def _resolve_color(color: str) -> str:
    return _NAMED_COLORS.get(str(color).lower(), color)


def _mk_label(parent, text, width=None):
    kw = dict(text=text, font=("Segoe UI", 8),
              fg=DarkTheme.FG_MUTED, bg=DarkTheme.BG_DARKER)
    if width:
        kw['width'] = width
    return tk.Label(parent, **kw)


def _mk_entry(parent, var, width=6):
    return ttk.Entry(parent, textvariable=var, width=width)


def _mk_color_combo(parent, var, width=10):
    return ttk.Combobox(parent, textvariable=var, values=_PALETTE_NAMES, width=width)


class CanvasToolComponent:
    """
    GUI component for the Canvas tool.

    Layout:
    ┌──────────────────────────────────────────────────────┐
    │  [status]                       [Clear] [Export PNG] │
    │  ┌────────────────────────────────────────────────┐  │
    │  │                   tk.Canvas                    │  │
    │  └────────────────────────────────────────────────┘  │
    │  ╔ User Input ══════════════════════════════════════╗ │
    │  ║ [Draw][Text][Line][Note][Get][Delete][Clear]     ║ │
    │  ║  <per-tab fields>                    [Execute]   ║ │
    │  ╚══════════════════════════════════════════════════╝ │
    │  ╔ Output ══════════════════════════════════════════╗ │
    │  ║  <result text>                                   ║ │
    │  ╚══════════════════════════════════════════════════╝ │
    │  Objects: N                                (x, y)    │
    └──────────────────────────────────────────────────────┘
    """

    __slots__ = (
        # core
        'parent_gui', 'ai_core', 'logger', 'canvas_tool',
        # tk widgets
        'panel_frame', 'tk_canvas', 'status_label', 'count_label',
        '_output_text',
        # redraw state
        '_redraw_pending', '_update_job',
        # Draw tab
        '_draw_shape', '_draw_x', '_draw_y',
        '_draw_color', '_draw_outline', '_draw_label',
        '_draw_width', '_draw_height', '_draw_radius',
        '_draw_filled',
        # Text tab
        '_text_content', '_text_x', '_text_y',
        '_text_color', '_text_size', '_text_bold', '_text_label',
        # Line tab
        '_line_x1', '_line_y1', '_line_x2', '_line_y2',
        '_line_color', '_line_width', '_line_arrow', '_line_dash', '_line_label',
        # Note tab
        '_note_content', '_note_x', '_note_y',
        '_note_color', '_note_width', '_note_label',
        # Delete tab
        '_delete_label',
    )

    CANVAS_W   = 700
    CANVAS_H   = 500
    BG         = '#1a1a2e'
    GRID_COLOR = '#2a2a3e'

    def __init__(self, parent_gui, ai_core, logger):
        self.parent_gui = parent_gui
        self.ai_core    = ai_core
        self.logger     = logger

        self.canvas_tool  = None
        self.panel_frame  = None
        self.tk_canvas    = None
        self.status_label = None
        self.count_label  = None
        self._output_text = None

        self._redraw_pending = False
        self._update_job     = None

        # Tab vars — set to None until widgets are built
        for slot in self.__slots__:
            if slot.startswith(('_draw_', '_text_', '_line_', '_note_', '_delete_')):
                object.__setattr__(self, slot, None)

    # ------------------------------------------------------------------ #
    #  Panel construction
    # ------------------------------------------------------------------ #

    def create_panel(self, parent_frame):
        self.panel_frame = ttk.LabelFrame(
            parent_frame, text="Canvas", style="Dark.TLabelframe"
        )
        self.panel_frame.pack(fill=tk.BOTH, expand=True, pady=(5, 0))

        self._create_toolbar()
        self._create_canvas_area()
        self._create_user_input()
        self._create_output_panel()
        self._create_footer()

        self._bind_tool()
        self._schedule_poll()
        return self.panel_frame

    # ── Toolbar ────────────────────────────────────────────────────────────

    def _create_toolbar(self):
        bar = ttk.Frame(self.panel_frame)
        bar.pack(fill=tk.X, padx=5, pady=(5, 2))

        self.status_label = tk.Label(
            bar, text="Waiting for agent...",
            font=("Segoe UI", 9),
            foreground=DarkTheme.FG_MUTED,
            background=DarkTheme.BG_DARKER,
            anchor=tk.W
        )
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Button(bar, text="Export PNG",
                   command=self._export_png, width=12).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(bar, text="Clear",
                   command=self._manual_clear, width=8).pack(side=tk.RIGHT, padx=(4, 0))

    # ── Canvas area ────────────────────────────────────────────────────────

    def _create_canvas_area(self):
        container = ttk.Frame(self.panel_frame)
        container.pack(fill=tk.BOTH, expand=True, padx=5, pady=2)

        h_scroll = ttk.Scrollbar(container, orient=tk.HORIZONTAL)
        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        v_scroll = ttk.Scrollbar(container, orient=tk.VERTICAL)
        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.tk_canvas = tk.Canvas(
            container,
            width=self.CANVAS_W, height=self.CANVAS_H,
            bg=self.BG,
            highlightthickness=1,
            highlightbackground=DarkTheme.BG_LIGHTER,
            scrollregion=(0, 0, self.CANVAS_W, self.CANVAS_H),
            xscrollcommand=h_scroll.set,
            yscrollcommand=v_scroll.set,
        )
        self.tk_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        h_scroll.config(command=self.tk_canvas.xview)
        v_scroll.config(command=self.tk_canvas.yview)
        self._draw_grid()

    # ── User input — tabbed notebook ───────────────────────────────────────

    def _create_user_input(self):
        outer = ttk.LabelFrame(
            self.panel_frame, text="User Input", style="Dark.TLabelframe"
        )
        outer.pack(fill=tk.X, padx=5, pady=(0, 2))

        nb = ttk.Notebook(outer)
        nb.pack(fill=tk.X, padx=4, pady=4)

        nb.add(self._build_tab_draw(nb),   text=" Draw ")
        nb.add(self._build_tab_text(nb),   text=" Text ")
        nb.add(self._build_tab_line(nb),   text=" Line ")
        nb.add(self._build_tab_note(nb),   text=" Note ")
        nb.add(self._build_tab_get(nb),    text=" Get ")
        nb.add(self._build_tab_delete(nb), text=" Delete ")
        nb.add(self._build_tab_clear(nb),  text=" Clear ")

    # ── Tab: Draw ──────────────────────────────────────────────────────────

    def _build_tab_draw(self, parent):
        """
        Fields: shape selector | x | y | label
                width/dx | height/dy | radius | filled checkbox
                color | outline | [Draw]

        Width/dx and height/dy are used for rect (and line/arrow shape offset).
        Radius is used for circle and dot.
        Outline defaults to the fill color when left blank.
        """
        f = ttk.Frame(parent)

        r0 = ttk.Frame(f)
        r0.pack(fill=tk.X, padx=4, pady=(4, 2))

        _mk_label(r0, "Shape:").pack(side=tk.LEFT)
        self._draw_shape = tk.StringVar(value="rect")
        ttk.Combobox(r0, textvariable=self._draw_shape,
                     values=["rect", "circle", "dot", "line", "arrow"],
                     width=8, state="readonly").pack(side=tk.LEFT, padx=(2, 10))

        _mk_label(r0, "x:").pack(side=tk.LEFT)
        self._draw_x = tk.StringVar(value="100")
        _mk_entry(r0, self._draw_x).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r0, "y:").pack(side=tk.LEFT)
        self._draw_y = tk.StringVar(value="100")
        _mk_entry(r0, self._draw_y).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r0, "Label:").pack(side=tk.LEFT)
        self._draw_label = tk.StringVar(value="")
        _mk_entry(r0, self._draw_label, width=10).pack(side=tk.LEFT, padx=(2, 0))

        r1 = ttk.Frame(f)
        r1.pack(fill=tk.X, padx=4, pady=(2, 2))

        _mk_label(r1, "Width/dx:").pack(side=tk.LEFT)
        self._draw_width = tk.StringVar(value="80")
        _mk_entry(r1, self._draw_width).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r1, "Height/dy:").pack(side=tk.LEFT)
        self._draw_height = tk.StringVar(value="50")
        _mk_entry(r1, self._draw_height).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r1, "Radius:").pack(side=tk.LEFT)
        self._draw_radius = tk.StringVar(value="30")
        _mk_entry(r1, self._draw_radius).pack(side=tk.LEFT, padx=(2, 6))

        self._draw_filled = tk.BooleanVar(value=True)
        ttk.Checkbutton(r1, text="Filled",
                        variable=self._draw_filled).pack(side=tk.LEFT, padx=(4, 0))

        r2 = ttk.Frame(f)
        r2.pack(fill=tk.X, padx=4, pady=(2, 4))

        _mk_label(r2, "Color:").pack(side=tk.LEFT)
        self._draw_color = tk.StringVar(value="blue")
        _mk_color_combo(r2, self._draw_color).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r2, "Outline:").pack(side=tk.LEFT)
        self._draw_outline = tk.StringVar(value="")
        _mk_color_combo(r2, self._draw_outline).pack(side=tk.LEFT, padx=(2, 6))
        _mk_label(r2, "(blank = same as color)").pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(r2, text="Draw", width=8,
                   command=self._exec_draw).pack(side=tk.RIGHT, padx=(4, 0))
        return f

    # ── Tab: Text ──────────────────────────────────────────────────────────

    def _build_tab_text(self, parent):
        """
        Fields: content | x | y
                color | size | bold checkbox | label | [Add Text]
        """
        f = ttk.Frame(parent)

        r0 = ttk.Frame(f)
        r0.pack(fill=tk.X, padx=4, pady=(4, 2))

        _mk_label(r0, "Content:").pack(side=tk.LEFT)
        self._text_content = tk.StringVar(value="")
        _mk_entry(r0, self._text_content, width=22).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r0, "x:").pack(side=tk.LEFT)
        self._text_x = tk.StringVar(value="100")
        _mk_entry(r0, self._text_x).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r0, "y:").pack(side=tk.LEFT)
        self._text_y = tk.StringVar(value="100")
        _mk_entry(r0, self._text_y).pack(side=tk.LEFT, padx=(2, 0))

        r1 = ttk.Frame(f)
        r1.pack(fill=tk.X, padx=4, pady=(2, 4))

        _mk_label(r1, "Color:").pack(side=tk.LEFT)
        self._text_color = tk.StringVar(value="white")
        _mk_color_combo(r1, self._text_color).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r1, "Size:").pack(side=tk.LEFT)
        self._text_size = tk.StringVar(value="12")
        _mk_entry(r1, self._text_size, width=4).pack(side=tk.LEFT, padx=(2, 6))

        self._text_bold = tk.BooleanVar(value=False)
        ttk.Checkbutton(r1, text="Bold",
                        variable=self._text_bold).pack(side=tk.LEFT, padx=(4, 6))

        _mk_label(r1, "Label:").pack(side=tk.LEFT)
        self._text_label = tk.StringVar(value="")
        _mk_entry(r1, self._text_label, width=10).pack(side=tk.LEFT, padx=(2, 6))

        ttk.Button(r1, text="Add Text", width=10,
                   command=self._exec_text).pack(side=tk.RIGHT, padx=(4, 0))
        return f

    # ── Tab: Line ──────────────────────────────────────────────────────────

    def _build_tab_line(self, parent):
        """
        Fields: x1 | y1 | x2 | y2
                color | width | arrow checkbox | dash checkbox | label | [Draw Line]
        """
        f = ttk.Frame(parent)

        r0 = ttk.Frame(f)
        r0.pack(fill=tk.X, padx=4, pady=(4, 2))

        for attr, lbl_text, default in (
            ('_line_x1', 'x1:', '50'),
            ('_line_y1', 'y1:', '50'),
            ('_line_x2', 'x2:', '250'),
            ('_line_y2', 'y2:', '250'),
        ):
            _mk_label(r0, lbl_text).pack(side=tk.LEFT)
            v = tk.StringVar(value=default)
            setattr(self, attr, v)
            _mk_entry(r0, v).pack(side=tk.LEFT, padx=(2, 6))

        r1 = ttk.Frame(f)
        r1.pack(fill=tk.X, padx=4, pady=(2, 4))

        _mk_label(r1, "Color:").pack(side=tk.LEFT)
        self._line_color = tk.StringVar(value="gray")
        _mk_color_combo(r1, self._line_color).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r1, "Width:").pack(side=tk.LEFT)
        self._line_width = tk.StringVar(value="2")
        _mk_entry(r1, self._line_width, width=4).pack(side=tk.LEFT, padx=(2, 6))

        self._line_arrow = tk.BooleanVar(value=False)
        ttk.Checkbutton(r1, text="Arrow",
                        variable=self._line_arrow).pack(side=tk.LEFT, padx=(4, 4))

        self._line_dash = tk.BooleanVar(value=False)
        ttk.Checkbutton(r1, text="Dash",
                        variable=self._line_dash).pack(side=tk.LEFT, padx=(0, 6))

        _mk_label(r1, "Label:").pack(side=tk.LEFT)
        self._line_label = tk.StringVar(value="")
        _mk_entry(r1, self._line_label, width=10).pack(side=tk.LEFT, padx=(2, 6))

        ttk.Button(r1, text="Draw Line", width=10,
                   command=self._exec_line).pack(side=tk.RIGHT, padx=(4, 0))
        return f

    # ── Tab: Note ──────────────────────────────────────────────────────────

    def _build_tab_note(self, parent):
        """
        Fields: content | x | y
                color | box width | label | [Add Note]
        """
        f = ttk.Frame(parent)

        r0 = ttk.Frame(f)
        r0.pack(fill=tk.X, padx=4, pady=(4, 2))

        _mk_label(r0, "Content:").pack(side=tk.LEFT)
        self._note_content = tk.StringVar(value="")
        _mk_entry(r0, self._note_content, width=24).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r0, "x:").pack(side=tk.LEFT)
        self._note_x = tk.StringVar(value="100")
        _mk_entry(r0, self._note_x).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r0, "y:").pack(side=tk.LEFT)
        self._note_y = tk.StringVar(value="100")
        _mk_entry(r0, self._note_y).pack(side=tk.LEFT, padx=(2, 0))

        r1 = ttk.Frame(f)
        r1.pack(fill=tk.X, padx=4, pady=(2, 4))

        _mk_label(r1, "Color:").pack(side=tk.LEFT)
        self._note_color = tk.StringVar(value="yellow")
        _mk_color_combo(r1, self._note_color).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r1, "Box Width:").pack(side=tk.LEFT)
        self._note_width = tk.StringVar(value="160")
        _mk_entry(r1, self._note_width).pack(side=tk.LEFT, padx=(2, 6))

        _mk_label(r1, "Label:").pack(side=tk.LEFT)
        self._note_label = tk.StringVar(value="")
        _mk_entry(r1, self._note_label, width=10).pack(side=tk.LEFT, padx=(2, 6))

        ttk.Button(r1, text="Add Note", width=10,
                   command=self._exec_note).pack(side=tk.RIGHT, padx=(4, 0))
        return f

    # ── Tab: Get ───────────────────────────────────────────────────────────

    def _build_tab_get(self, parent):
        """Single button. Result is written to the Output panel."""
        f   = ttk.Frame(parent)
        row = ttk.Frame(f)
        row.pack(fill=tk.X, padx=4, pady=8)
        _mk_label(
            row,
            "Fetches all current canvas objects and displays them in the Output panel below."
        ).pack(side=tk.LEFT)
        ttk.Button(row, text="Get Canvas State", width=18,
                   command=self._exec_get).pack(side=tk.RIGHT, padx=(4, 0))
        return f

    # ── Tab: Delete ────────────────────────────────────────────────────────

    def _build_tab_delete(self, parent):
        """Delete an object by label. Result shown in Output panel."""
        f   = ttk.Frame(parent)
        row = ttk.Frame(f)
        row.pack(fill=tk.X, padx=4, pady=8)
        _mk_label(row, "Label to delete:").pack(side=tk.LEFT)
        self._delete_label = tk.StringVar(value="")
        _mk_entry(row, self._delete_label, width=16).pack(side=tk.LEFT, padx=(2, 6))
        ttk.Button(row, text="Delete", width=8,
                   command=self._exec_delete).pack(side=tk.LEFT, padx=(4, 0))
        return f

    # ── Tab: Clear ─────────────────────────────────────────────────────────

    def _build_tab_clear(self, parent):
        """Confirmation-free clear. Result shown in Output panel."""
        f   = ttk.Frame(parent)
        row = ttk.Frame(f)
        row.pack(fill=tk.X, padx=4, pady=8)
        _mk_label(
            row,
            "Removes all objects from the canvas and deletes the memory file."
        ).pack(side=tk.LEFT)
        ttk.Button(row, text="Clear Canvas", width=14,
                   command=self._exec_clear).pack(side=tk.RIGHT, padx=(4, 0))
        return f

    # ── Output panel ───────────────────────────────────────────────────────

    def _create_output_panel(self):
        outer = ttk.LabelFrame(
            self.panel_frame, text="Output", style="Dark.TLabelframe"
        )
        outer.pack(fill=tk.X, padx=5, pady=(0, 2))

        sb = ttk.Scrollbar(outer, orient=tk.VERTICAL)
        sb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 2), pady=4)

        self._output_text = tk.Text(
            outer,
            height=5,
            bg=DarkTheme.BG_DARKER,
            fg=DarkTheme.FG_MUTED,
            font=("Consolas", 8),
            wrap=tk.WORD,
            state=tk.DISABLED,
            relief=tk.FLAT,
            borderwidth=0,
            yscrollcommand=sb.set,
        )
        self._output_text.pack(fill=tk.X, padx=(4, 0), pady=4)
        sb.config(command=self._output_text.yview)

    # ── Footer ─────────────────────────────────────────────────────────────

    def _create_footer(self):
        footer = ttk.Frame(self.panel_frame)
        footer.pack(fill=tk.X, padx=5, pady=(2, 5))

        self.count_label = tk.Label(
            footer, text="Objects: 0",
            font=("Segoe UI", 8),
            foreground=DarkTheme.FG_MUTED,
            background=DarkTheme.BG_DARKER,
            anchor=tk.W
        )
        self.count_label.pack(side=tk.LEFT)

        coords_label = tk.Label(
            footer, text="",
            font=("Segoe UI", 8),
            foreground=DarkTheme.FG_MUTED,
            background=DarkTheme.BG_DARKER,
            anchor=tk.E
        )
        coords_label.pack(side=tk.RIGHT)

        def _on_motion(event):
            coords_label.config(text=f"({event.x}, {event.y})")

        self.tk_canvas.bind("<Motion>", _on_motion)

    # ------------------------------------------------------------------ #
    #  Grid
    # ------------------------------------------------------------------ #

    def _draw_grid(self):
        c    = self.tk_canvas
        step = 50
        for x in range(0, self.CANVAS_W + 1, step):
            c.create_line(x, 0, x, self.CANVAS_H, fill=self.GRID_COLOR, tags='grid')
        for y in range(0, self.CANVAS_H + 1, step):
            c.create_line(0, y, self.CANVAS_W, y, fill=self.GRID_COLOR, tags='grid')
        for x in range(0, self.CANVAS_W + 1, 100):
            c.create_text(x + 2, 4, text=str(x), fill='#3a3a5e',
                          font=("Consolas", 7), anchor=tk.NW, tags='grid')
        for y in range(0, self.CANVAS_H + 1, 100):
            if y > 0:
                c.create_text(2, y + 2, text=str(y), fill='#3a3a5e',
                              font=("Consolas", 7), anchor=tk.NW, tags='grid')

    # ------------------------------------------------------------------ #
    #  Tool binding and polling
    # ------------------------------------------------------------------ #

    def _bind_tool(self):
        tool = self._get_canvas_tool()
        if tool is self.canvas_tool:
            return
        if self.canvas_tool is not None:
            try:
                self.canvas_tool.unregister_listener(self._on_scene_changed)
            except Exception:
                pass
        self.canvas_tool = tool
        if tool is not None:
            tool.register_listener(self._on_scene_changed)
            self._set_status("Ready", DarkTheme.ACCENT_GREEN)
            self._redraw()
        else:
            self._set_status("Tool not enabled (USE_CANVAS)", DarkTheme.FG_MUTED)

    def _schedule_poll(self):
        if self.panel_frame and self.panel_frame.winfo_exists():
            self._bind_tool()
            self._update_job = self.panel_frame.after(2000, self._schedule_poll)

    def _on_scene_changed(self):
        if self._redraw_pending:
            return
        self._redraw_pending = True
        if self.tk_canvas and self.tk_canvas.winfo_exists():
            self.tk_canvas.after(30, self._do_redraw)

    # ------------------------------------------------------------------ #
    #  Rendering
    # ------------------------------------------------------------------ #

    def _redraw(self):
        if self.canvas_tool is None:
            return
        self._do_redraw()

    def _do_redraw(self):
        self._redraw_pending = False
        if not self.tk_canvas or not self.tk_canvas.winfo_exists():
            return
        c = self.tk_canvas
        c.delete('scene')
        if self.canvas_tool is None:
            return
        scene = self.canvas_tool.get_scene()
        for obj in scene:
            try:
                self._render_object(c, obj)
            except Exception as e:
                if self.logger:
                    self.logger.warning(f"[Canvas] Render error: {e}")
        if self.count_label:
            self.count_label.config(text=f"Objects: {len(scene)}")

    def _render_object(self, c: tk.Canvas, obj: dict):
        t   = obj.get('type')
        tag = ('scene',)
        if   t == 'shape': self._render_shape(c, obj, tag)
        elif t == 'text':  self._render_text(c, obj, tag)
        elif t == 'line':  self._render_line(c, obj, tag)
        elif t == 'note':  self._render_note(c, obj, tag)

    def _render_shape(self, c: tk.Canvas, obj: dict, tag):
        shape   = obj['shape']
        x, y    = obj['x'], obj['y']
        color   = _resolve_color(obj.get('color', '#4fc3f7'))
        outline = _resolve_color(obj.get('outline', '')) or color
        filled  = obj.get('filled', True)
        fill_v  = color if filled else ''
        label   = obj.get('label')

        if shape == 'rect':
            w, h = obj.get('width', 80), obj.get('height', 50)
            c.create_rectangle(x, y, x + w, y + h,
                               fill=fill_v, outline=outline, width=2, tags=tag)
            if label:
                c.create_text(x + w // 2, y + h // 2, text=label,
                              fill='#ffffff', font=("Segoe UI", 10, "bold"), tags=tag)
        elif shape == 'circle':
            r = obj.get('radius', 30)
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=fill_v, outline=outline, width=2, tags=tag)
            if label:
                c.create_text(x, y, text=label,
                              fill='#ffffff', font=("Segoe UI", 10, "bold"), tags=tag)
        elif shape == 'dot':
            r = obj.get('radius', 6)
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=color, outline=outline, width=1, tags=tag)
        elif shape in ('line', 'arrow'):
            w2        = obj.get('width', 80)
            h2        = obj.get('height', 0)
            arrow_opt = tk.LAST if shape == 'arrow' else tk.NONE
            c.create_line(x, y, x + w2, y + h2,
                          fill=color, width=2, arrow=arrow_opt, tags=tag)

    def _render_text(self, c: tk.Canvas, obj: dict, tag):
        x, y    = obj['x'], obj['y']
        content = obj.get('content', '')
        color   = _resolve_color(obj.get('color', '#ffffff'))
        size    = int(obj.get('size', 12))
        weight  = 'bold' if obj.get('bold', False) else 'normal'
        c.create_text(x, y, text=content, fill=color,
                      font=("Segoe UI", size, weight), anchor=tk.NW, tags=tag)

    def _render_line(self, c: tk.Canvas, obj: dict, tag):
        x1, y1  = obj['x1'], obj['y1']
        x2, y2  = obj['x2'], obj['y2']
        color   = _resolve_color(obj.get('color', '#aaaaaa'))
        width   = int(obj.get('width', 2))
        arrow   = obj.get('arrow', False)
        dash    = obj.get('dash', False)
        kwargs  = dict(fill=color, width=width,
                       arrow=tk.LAST if arrow else tk.NONE, tags=tag)
        if dash:
            kwargs['dash'] = (6, 4)
        c.create_line(x1, y1, x2, y2, **kwargs)

    def _render_note(self, c: tk.Canvas, obj: dict, tag):
        x, y    = obj['x'], obj['y']
        content = obj.get('content', '')
        bg      = _resolve_color(obj.get('color', '#ffe082'))
        w       = int(obj.get('width', 160))
        lines   = max(1, len(content) // 22 + content.count('\n') + 1)
        h       = 28 + lines * 16
        c.create_rectangle(x + 3, y + 3, x + w + 3, y + h + 3,
                           fill='#111111', outline='', tags=tag)
        c.create_rectangle(x, y, x + w, y + h,
                           fill=bg, outline='#ccaa00', width=1, tags=tag)
        c.create_text(x + 8, y + 8, text=content, fill='#1a1a00',
                      font=("Segoe UI", 10), anchor=tk.NW, width=w - 16, tags=tag)

    # ------------------------------------------------------------------ #
    #  Command executors — one per tab
    # ------------------------------------------------------------------ #

    def _exec_draw(self):
        shape = self._draw_shape.get()
        try:
            x = int(self._draw_x.get() or 0)
            y = int(self._draw_y.get() or 0)
            w = int(self._draw_width.get() or 80)
            h = int(self._draw_height.get() or 50)
            r = int(self._draw_radius.get() or 30)
        except ValueError:
            self._write_output("[Warning] Coordinates and dimensions must be integers.")
            return

        opts = {
            'color':  self._draw_color.get() or 'blue',
            'filled': self._draw_filled.get(),
            'width':  w,
            'height': h,
            'radius': r,
        }
        outline = (self._draw_outline.get() or '').strip()
        if outline:
            opts['outline'] = outline
        label = (self._draw_label.get() or '').strip()
        if label:
            opts['label'] = label

        self._dispatch_with_output('draw', [shape, x, y, opts])

    def _exec_text(self):
        content = (self._text_content.get() or '').strip()
        if not content:
            self._write_output("[Warning] Content field is empty.")
            return
        try:
            x    = int(self._text_x.get() or 0)
            y    = int(self._text_y.get() or 0)
            size = int(self._text_size.get() or 12)
        except ValueError:
            self._write_output("[Warning] x, y, and size must be integers.")
            return

        opts = {
            'color': self._text_color.get() or 'white',
            'size':  size,
            'bold':  self._text_bold.get(),
        }
        label = (self._text_label.get() or '').strip()
        if label:
            opts['label'] = label

        self._dispatch_with_output('text', [content, x, y, opts])

    def _exec_line(self):
        try:
            x1 = int(self._line_x1.get() or 0)
            y1 = int(self._line_y1.get() or 0)
            x2 = int(self._line_x2.get() or 0)
            y2 = int(self._line_y2.get() or 0)
            lw = int(self._line_width.get() or 2)
        except ValueError:
            self._write_output("[Warning] All line fields must be integers.")
            return

        opts = {
            'color': self._line_color.get() or 'gray',
            'width': lw,
            'arrow': self._line_arrow.get(),
            'dash':  self._line_dash.get(),
        }
        label = (self._line_label.get() or '').strip()
        if label:
            opts['label'] = label

        self._dispatch_with_output('line', [x1, y1, x2, y2, opts])

    def _exec_note(self):
        content = (self._note_content.get() or '').strip()
        if not content:
            self._write_output("[Warning] Content field is empty.")
            return
        try:
            x  = int(self._note_x.get() or 0)
            y  = int(self._note_y.get() or 0)
            nw = int(self._note_width.get() or 160)
        except ValueError:
            self._write_output("[Warning] x, y, and box width must be integers.")
            return

        opts = {
            'color': self._note_color.get() or 'yellow',
            'width': nw,
        }
        label = (self._note_label.get() or '').strip()
        if label:
            opts['label'] = label

        self._dispatch_with_output('note', [content, x, y, opts])

    def _exec_get(self):
        self._dispatch_with_output('get', [])

    def _exec_delete(self):
        label = (self._delete_label.get() or '').strip()
        if not label:
            self._write_output("[Warning] Enter a label to delete.")
            return
        self._dispatch_with_output('delete', [label])

    def _exec_clear(self):
        self._dispatch_with_output('clear', [])

    # ------------------------------------------------------------------ #
    #  Toolbar actions
    # ------------------------------------------------------------------ #

    def _manual_clear(self):
        if self._get_canvas_tool() is None:
            self._set_status("[Warning] Tool not available", DarkTheme.ACCENT_RED)
            return
        self._dispatch_with_output('clear', [])

    def _export_png(self):
        if not self.tk_canvas:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG Image", "*.png"), ("All Files", "*.*")],
            title="Export Canvas as PNG"
        )
        if not path:
            return
        try:
            from PIL import ImageGrab
            x = self.tk_canvas.winfo_rootx()
            y = self.tk_canvas.winfo_rooty()
            w = self.tk_canvas.winfo_width()
            h = self.tk_canvas.winfo_height()
            ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(path)
            self._write_output(f"[Confirmed] Exported to {path}")
            if self.logger:
                self.logger.success(f"[Canvas] Exported to {path}")
        except ImportError:
            try:
                ps_path = path.replace('.png', '.ps')
                self.tk_canvas.postscript(file=ps_path, colormode='color')
                self._write_output(f"[Warning] Pillow not installed. Saved as PostScript: {ps_path}")
                messagebox.showinfo("Export",
                                    f"Pillow not installed; saved as PostScript:\n{ps_path}")
            except Exception as e:
                messagebox.showerror("Export Failed", str(e))
        except Exception as e:
            messagebox.showerror("Export Failed", str(e))
            if self.logger:
                self.logger.error(f"[Canvas] Export error: {e}")

    # ------------------------------------------------------------------ #
    #  Dispatch helpers
    # ------------------------------------------------------------------ #

    def _dispatch_with_output(self, command: str, args: list):
        """Dispatch command and write the result content to the Output panel."""
        tool = self._get_canvas_tool()
        if tool is None:
            self._write_output("[Warning] Canvas tool is not available.")
            return

        async def _run():
            result  = await tool.execute(command, args)
            content = result.get('content', '')
            prefix  = '' if result.get('success', True) else '[Error] '
            text    = prefix + content
            if self.panel_frame and self.panel_frame.winfo_exists():
                self.panel_frame.after(0, lambda: self._write_output(text))

        self._run_coro(_run())

    def _run_coro(self, coro):
        if self.ai_core and hasattr(self.ai_core, 'main_loop') and self.ai_core.main_loop:
            asyncio.run_coroutine_threadsafe(coro, self.ai_core.main_loop)
        else:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(coro)
                else:
                    loop.run_until_complete(coro)
            except RuntimeError:
                pass

    # ------------------------------------------------------------------ #
    #  Output panel writer
    # ------------------------------------------------------------------ #

    def _write_output(self, text: str):
        if not self._output_text:
            return
        w = self._output_text
        w.config(state=tk.NORMAL)
        w.delete('1.0', tk.END)
        w.insert(tk.END, text)
        w.config(state=tk.DISABLED)

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #

    def _get_canvas_tool(self) -> Optional[Any]:
        if not hasattr(self.ai_core, 'tool_manager'):
            return None
        return self.ai_core.tool_manager._active_tools.get('canvas')

    def _set_status(self, text: str, color: str):
        if self.status_label:
            self.status_label.config(text=text, foreground=color)

    def cleanup(self):
        if self._update_job and self.panel_frame:
            try:
                self.panel_frame.after_cancel(self._update_job)
            except Exception:
                pass
        if self.canvas_tool:
            try:
                self.canvas_tool.unregister_listener(self._on_scene_changed)
            except Exception:
                pass
        if self.logger:
            self.logger.system("[Canvas] Component cleaned up")


# Factory function for dynamic loading
def create_component(parent_gui, ai_core, logger):
    return CanvasToolComponent(parent_gui, ai_core, logger)