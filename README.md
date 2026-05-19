# Canvas Tool

Allows the agent to draw shapes, text, lines, and annotations onto a persistent canvas rendered live in the GUI.

---

## File Structure

```
BASE/tools/installed/canvas/
├── information.json   # Tool metadata, commands, guidance for the instruction builder
├── tool.py            # CanvasTool — agent-facing backend, owns the scene
├── component.py       # CanvasToolComponent — tkinter GUI panel and renderer
└── README.md
```

---

## Setup

1. Drop the `canvas/` folder into `BASE/tools/installed/`
2. Set `USE_CANVAS = True` in your controls
3. The tool and GUI panel will load automatically on next startup

**Dependencies:** None required. PNG export optionally uses `Pillow` (`pip install Pillow`); falls back to PostScript if unavailable.

---

## How It Works

### Architecture

```
Agent response
     │
     ▼
CanvasTool.execute(command, args)
     │  mutates _scene list (thread-safe)
     │  fires listener callbacks
     ▼
CanvasToolComponent._on_scene_changed()
     │  schedules 30ms-debounced redraw on tk main thread
     ▼
tk.Canvas redraws scene objects
```

The tool and GUI component are decoupled. `tool.py` has no tkinter dependency — it only maintains the scene list and notifies registered listeners. `component.py` polls for the tool every 2 seconds, so enable/disable at runtime works without a restart.

### Scene Model

Every draw command appends an object dict to the `_scene` list. Objects are identified by an optional `label`. If a command targets an existing label, the object is **replaced in-place** rather than duplicated — this lets the agent update named elements without accumulating stale objects.

---

## Commands

All commands use the format `{"tool": "canvas.<command>", "args": [...]}`.

The canvas coordinate origin `(0, 0)` is the **top-left corner**. Default canvas size is **700 × 500**.

---

### `canvas.draw`

Draw a shape at a position.

```json
{"tool": "canvas.draw", "args": ["<shape>", <x>, <y>, <options>]}
```

| Shape | Description |
|-------|-------------|
| `rect` | Rectangle |
| `circle` | Circle, positioned by center |
| `dot` | Small filled circle |
| `line` | Line segment (use `width`/`height` as dx/dy offsets) |
| `arrow` | Same as line with an arrowhead |

**Options:**

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `label` | str | — | Unique name for later reference |
| `color` | str | `#4fc3f7` | Fill color (hex or named) |
| `outline` | str | same as color | Outline color |
| `filled` | bool | `true` | Fill the shape |
| `width` | int | `80` | Width (rect) or dx offset (line/arrow) |
| `height` | int | `50` | Height (rect) or dy offset (line/arrow) |
| `radius` | int | `30` | Radius (circle/dot) |

**Examples:**

```json
{"tool": "canvas.draw", "args": ["rect", 100, 80, {"width": 120, "height": 50, "color": "#4fc3f7", "label": "Start"}]}
{"tool": "canvas.draw", "args": ["circle", 300, 200, {"radius": 40, "color": "#81c784", "label": "Process"}]}
{"tool": "canvas.draw", "args": ["dot", 200, 140, {"radius": 5, "color": "#ffffff"}]}
```

---

### `canvas.line`

Draw a line between two absolute coordinates.

```json
{"tool": "canvas.line", "args": [<x1>, <y1>, <x2>, <y2>, <options>]}
```

**Options:**

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `color` | str | `#aaaaaa` | Line color |
| `width` | int | `2` | Line thickness in pixels |
| `arrow` | bool | `false` | Add arrowhead at end point |
| `dash` | bool | `false` | Dashed line style |
| `label` | str | — | Unique name for later reference |

**Examples:**

```json
{"tool": "canvas.line", "args": [160, 105, 260, 200, {"color": "#aaaaaa", "arrow": true}]}
{"tool": "canvas.line", "args": [50, 50, 400, 50, {"color": "#555555", "dash": true}]}
```

---

### `canvas.text`

Write text at a position. Anchored to the top-left of the text.

```json
{"tool": "canvas.text", "args": ["<content>", <x>, <y>, <options>]}
```

**Options:**

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `color` | str | `#ffffff` | Text color |
| `size` | int | `12` | Font size in points |
| `bold` | bool | `false` | Bold weight |
| `label` | str | — | Unique name for later reference |

**Examples:**

```json
{"tool": "canvas.text", "args": ["Step 1", 110, 95, {"color": "#ffffff", "size": 11, "bold": true}]}
{"tool": "canvas.text", "args": ["optional path", 180, 260, {"color": "#9e9e9e", "size": 10}]}
```

---

### `canvas.note`

Place a sticky-note style annotation box with word-wrapped text.

```json
{"tool": "canvas.note", "args": ["<content>", <x>, <y>, <options>]}
```

**Options:**

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `color` | str | `#ffe082` | Background color of the note |
| `width` | int | `160` | Width of the note box in pixels |
| `label` | str | — | Unique name for later reference |

**Example:**

```json
{"tool": "canvas.note", "args": ["Review this section before shipping", 420, 60, {"color": "#ffe082", "label": "ReviewNote"}]}
```

---

### `canvas.get`

Returns a plain-text description of all current canvas objects. Use this before modifying the canvas to understand what's already drawn.

```json
{"tool": "canvas.get", "args": []}
```

**Example response:**
```
Canvas contains 3 object(s):
  1. rect label=Start pos=(100,80) color=#4fc3f7
  2. circle label=Process pos=(300,200) color=#81c784
  3. line label=(unlabeled) (160,105)->(260,200) arrow=True
```

---

### `canvas.delete`

Delete all objects with a given label.

```json
{"tool": "canvas.delete", "args": ["<label>"]}
```

**Example:**

```json
{"tool": "canvas.delete", "args": ["Start"]}
```

Returns an error if no object with that label exists. Use `canvas.get` to check current labels.

---

### `canvas.clear`

Remove all objects from the canvas.

```json
{"tool": "canvas.clear", "args": []}
```

---

## Named Colors

In addition to hex strings, these named colors are accepted in any color field:

| Name | Hex |
|------|-----|
| `blue` | `#4fc3f7` |
| `green` | `#81c784` |
| `red` | `#ef5350` |
| `yellow` | `#ffe082` |
| `purple` | `#ce93d8` |
| `orange` | `#ffb74d` |
| `teal` | `#4db6ac` |
| `white` | `#ffffff` |
| `gray` | `#9e9e9e` |
| `dark` | `#37474f` |

---

## GUI Panel

The GUI panel appears in the tools view when `USE_CANVAS` is enabled.

- **Canvas area** — scrollable, 700×500, with a faint 50px dot-grid and axis labels for reference
- **Mouse coordinates** — displayed in the footer as you hover over the canvas
- **Object count** — shown in the footer, updates on every redraw
- **Clear button** — manually clears the canvas (same as `canvas.clear`)
- **Export PNG** — saves the visible canvas as a PNG via Pillow; falls back to PostScript (`.ps`) if Pillow is not installed

---

## Building a Flowchart (Example)

```json
{"tool": "canvas.draw",  "args": ["rect",   100, 60,  {"width": 120, "height": 45, "color": "blue",   "label": "Start"}]}
{"tool": "canvas.draw",  "args": ["rect",   100, 180, {"width": 120, "height": 45, "color": "teal",   "label": "Process"}]}
{"tool": "canvas.draw",  "args": ["rect",   100, 300, {"width": 120, "height": 45, "color": "green",  "label": "End"}]}
{"tool": "canvas.text",  "args": ["Start",  140, 76,  {"bold": true}]}
{"tool": "canvas.text",  "args": ["Process",128, 196, {"bold": true}]}
{"tool": "canvas.text",  "args": ["End",    145, 316, {"bold": true}]}
{"tool": "canvas.line",  "args": [160, 105, 160, 180, {"arrow": true, "color": "gray"}]}
{"tool": "canvas.line",  "args": [160, 225, 160, 300, {"arrow": true, "color": "gray"}]}
{"tool": "canvas.note",  "args": ["Entry point", 260, 68, {"color": "yellow"}]}
```