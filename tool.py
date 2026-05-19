# Filename: BASE/tools/installed/canvas/tool.py
"""
Canvas Tool
Allows the agent to draw shapes, text, lines, and annotations
onto a persistent GUI canvas panel.

Scene is persisted to canvas_memory.json in the tool directory and
restored on initialize(), so the canvas survives restarts. The file
is deleted only when the agent (or user) issues canvas.clear.
"""
from typing import List, Dict, Any, Optional
import threading
import json as _json
import os
import inspect
from pathlib import Path
from BASE.handlers.base_tool import BaseTool


class CanvasTool(BaseTool):
    """
    Canvas drawing tool.

    Maintains an in-memory list of draw operations (the 'scene').
    The GUI component reads this scene and renders it on a tk.Canvas.

    Thread-safety: all scene mutations acquire _lock.
    Persistence:   _save_scene() / _load_scene() via canvas_memory.json.
    """

    __slots__ = ('_scene', '_lock', '_canvas_width', '_canvas_height', '_listeners', '_scene_file')

    CANVAS_W = 700
    CANVAS_H = 500

    VALID_SHAPES = {'rect', 'circle', 'line', 'arrow', 'dot'}

    @property
    def name(self) -> str:
        return "canvas"

    async def initialize(self) -> bool:
        self._scene: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self._canvas_width = self.CANVAS_W
        self._canvas_height = self.CANVAS_H
        self._listeners: List[Any] = []

        try:
            project_root = Path(self._config.project_root)
        except AttributeError:
            project_root = Path(inspect.getfile(self.__class__)).resolve().parents[4]

        memory_dir = project_root / "personality" / "memory"
        memory_dir.mkdir(parents=True, exist_ok=True)
        self._scene_file: str = str(memory_dir / "canvas_memory.json")

        self._load_scene()

        if self._logger:
            self._logger.success(
                f"[Canvas] Tool initialized ({len(self._scene)} object(s) restored)"
            )
        return True

    async def cleanup(self):
        self._save_scene()
        with self._lock:
            self._listeners.clear()
        if self._logger:
            self._logger.system("[Canvas] Cleaned up")

    def is_available(self) -> bool:
        return hasattr(self, '_scene') and self._lock is not None

    # ------------------------------------------------------------------ #
    #  Persistence
    # ------------------------------------------------------------------ #

    def _save_scene(self):
        try:
            with self._lock:
                data = list(self._scene)
            with open(self._scene_file, 'w', encoding='utf-8') as f:
                _json.dump(data, f, separators=(',', ':'))
        except Exception as e:
            if self._logger:
                self._logger.warning(f"[Canvas] Scene save failed: {e}")

    def _load_scene(self):
        try:
            with open(self._scene_file, 'r', encoding='utf-8') as f:
                data = _json.load(f)
            if isinstance(data, list):
                with self._lock:
                    self._scene = data
        except FileNotFoundError:
            pass
        except Exception as e:
            if self._logger:
                self._logger.warning(f"[Canvas] Scene load failed: {e}")

    # ------------------------------------------------------------------ #
    #  GUI <-> Tool bridge
    # ------------------------------------------------------------------ #

    def register_listener(self, callback):
        """GUI component calls this to receive render notifications."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unregister_listener(self, callback):
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass

    def get_scene(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._scene)

    # ------------------------------------------------------------------ #
    #  execute dispatcher
    # ------------------------------------------------------------------ #

    async def execute(self, command: str, args: List[Any]) -> Dict[str, Any]:
        if self._logger:
            self._logger.tool(f"[Canvas] Command: '{command}', args: {args}")

        dispatch = {
            'draw':   self._cmd_draw,
            'text':   self._cmd_text,
            'line':   self._cmd_line,
            'clear':  self._cmd_clear,
            'get':    self._cmd_get,
            'delete': self._cmd_delete,
            'note':   self._cmd_note,
        }

        handler = dispatch.get(command)
        if handler is None:
            return self._error_result(
                f"Unknown command: {command}",
                guidance="Available: draw, text, line, clear, get, delete, note"
            )

        return handler(args)

    # ------------------------------------------------------------------ #
    #  Command handlers
    # ------------------------------------------------------------------ #

    def _cmd_draw(self, args: List[Any]) -> Dict[str, Any]:
        if len(args) < 3:
            return self._error_result(
                "draw requires: shape, x, y [, options]",
                guidance='Example: canvas.draw ["rect", 100, 100, {"width":80,"height":50,"color":"#4fc3f7","label":"A"}]'
            )

        shape = str(args[0]).lower()
        if shape not in self.VALID_SHAPES:
            return self._error_result(
                f"Unknown shape '{shape}'",
                guidance=f"Valid shapes: {', '.join(sorted(self.VALID_SHAPES))}"
            )

        try:
            x, y = int(args[1]), int(args[2])
        except (ValueError, TypeError):
            return self._error_result("x and y must be integers")

        opts    = args[3] if len(args) > 3 and isinstance(args[3], dict) else {}
        color   = str(opts.get('color', '#4fc3f7'))
        label   = str(opts.get('label', '')) or None
        width   = int(opts.get('width', 80))
        height  = int(opts.get('height', 50))
        radius  = int(opts.get('radius', 30))
        outline = str(opts.get('outline', ''))
        filled  = bool(opts.get('filled', True))

        obj: Dict[str, Any] = {
            'type': 'shape',
            'shape': shape,
            'x': x, 'y': y,
            'color': color,
            'label': label,
            'width': width, 'height': height,
            'radius': radius,
            'outline': outline,
            'filled': filled,
        }
        self._add_object(obj, label)
        self._notify()

        desc = f"Drew {shape} at ({x},{y})"
        if label:
            desc += f" labeled '{label}'"
        if self._logger:
            self._logger.success(f"[Canvas] {desc}")
        return self._success_result(desc, metadata={'object': obj})

    def _cmd_text(self, args: List[Any]) -> Dict[str, Any]:
        if len(args) < 3:
            return self._error_result(
                "text requires: content, x, y [, options]",
                guidance='Example: canvas.text ["Hello", 200, 150, {"color":"#ffffff","size":14}]'
            )

        content = str(args[0])
        try:
            x, y = int(args[1]), int(args[2])
        except (ValueError, TypeError):
            return self._error_result("x and y must be integers")

        opts  = args[3] if len(args) > 3 and isinstance(args[3], dict) else {}
        color = str(opts.get('color', '#ffffff'))
        size  = int(opts.get('size', 12))
        bold  = bool(opts.get('bold', False))
        label = str(opts.get('label', '')) or None

        obj: Dict[str, Any] = {
            'type': 'text',
            'content': content,
            'x': x, 'y': y,
            'color': color,
            'size': size,
            'bold': bold,
            'label': label,
        }
        self._add_object(obj, label)
        self._notify()

        desc = f"Wrote text '{content}' at ({x},{y})"
        if self._logger:
            self._logger.success(f"[Canvas] {desc}")
        return self._success_result(desc, metadata={'object': obj})

    def _cmd_line(self, args: List[Any]) -> Dict[str, Any]:
        if len(args) < 4:
            return self._error_result(
                "line requires: x1, y1, x2, y2 [, options]",
                guidance='Example: canvas.line [50, 50, 200, 200, {"color":"#aaa","width":2,"arrow":true}]'
            )

        try:
            x1, y1, x2, y2 = int(args[0]), int(args[1]), int(args[2]), int(args[3])
        except (ValueError, TypeError):
            return self._error_result("Coordinates must be integers")

        opts  = args[4] if len(args) > 4 and isinstance(args[4], dict) else {}
        color = str(opts.get('color', '#aaaaaa'))
        width = int(opts.get('width', 2))
        arrow = bool(opts.get('arrow', False))
        dash  = bool(opts.get('dash', False))
        label = str(opts.get('label', '')) or None

        obj: Dict[str, Any] = {
            'type': 'line',
            'x1': x1, 'y1': y1,
            'x2': x2, 'y2': y2,
            'color': color,
            'width': width,
            'arrow': arrow,
            'dash': dash,
            'label': label,
        }
        self._add_object(obj, label)
        self._notify()

        desc = f"Drew line ({x1},{y1})->({x2},{y2})"
        if arrow:
            desc += " [arrow]"
        if self._logger:
            self._logger.success(f"[Canvas] {desc}")
        return self._success_result(desc, metadata={'object': obj})

    def _cmd_note(self, args: List[Any]) -> Dict[str, Any]:
        if len(args) < 3:
            return self._error_result(
                "note requires: content, x, y [, options]",
                guidance='Example: canvas.note ["Remember this", 300, 100, {"color":"#ffe082"}]'
            )

        content = str(args[0])
        try:
            x, y = int(args[1]), int(args[2])
        except (ValueError, TypeError):
            return self._error_result("x and y must be integers")

        opts  = args[3] if len(args) > 3 and isinstance(args[3], dict) else {}
        color = str(opts.get('color', '#ffe082'))
        label = str(opts.get('label', '')) or None
        width = int(opts.get('width', 160))

        obj: Dict[str, Any] = {
            'type': 'note',
            'content': content,
            'x': x, 'y': y,
            'color': color,
            'width': width,
            'label': label,
        }
        self._add_object(obj, label)
        self._notify()

        desc = f"Added note '{content}' at ({x},{y})"
        if self._logger:
            self._logger.success(f"[Canvas] {desc}")
        return self._success_result(desc, metadata={'object': obj})

    def _cmd_clear(self, args: List[Any]) -> Dict[str, Any]:
        with self._lock:
            count = len(self._scene)
            self._scene.clear()
        try:
            if os.path.exists(self._scene_file):
                os.remove(self._scene_file)
        except Exception:
            pass
        self._notify()
        desc = f"Canvas cleared ({count} object(s) removed)"
        if self._logger:
            self._logger.success(f"[Canvas] {desc}")
        return self._success_result(desc)

    def _cmd_get(self, args: List[Any]) -> Dict[str, Any]:
        scene = self.get_scene()
        if not scene:
            return self._success_result(
                "Canvas is empty",
                metadata={'object_count': 0, 'objects': []}
            )

        lines = [f"Canvas contains {len(scene)} object(s):"]
        for i, obj in enumerate(scene, 1):
            t     = obj.get('type')
            label = obj.get('label') or '(unlabeled)'

            if t == 'shape':
                lines.append(
                    f"  {i}. {obj['shape']} label={label} "
                    f"pos=({obj['x']},{obj['y']}) "
                    f"color={obj['color']}"
                )
            elif t == 'text':
                lines.append(
                    f"  {i}. text label={label} "
                    f"content='{obj['content']}' "
                    f"pos=({obj['x']},{obj['y']})"
                )
            elif t == 'line':
                lines.append(
                    f"  {i}. line label={label} "
                    f"({obj['x1']},{obj['y1']})->({obj['x2']},{obj['y2']}) "
                    f"arrow={obj['arrow']}"
                )
            elif t == 'note':
                lines.append(
                    f"  {i}. note label={label} "
                    f"content='{obj['content']}' "
                    f"pos=({obj['x']},{obj['y']})"
                )

        summary = "\n".join(lines)
        return self._success_result(
            summary,
            metadata={'object_count': len(scene), 'objects': scene}
        )

    def _cmd_delete(self, args: List[Any]) -> Dict[str, Any]:
        if not args:
            return self._error_result(
                "delete requires a label",
                guidance='Example: canvas.delete ["MyNode"]'
            )

        label   = str(args[0])
        removed = 0

        with self._lock:
            before = len(self._scene)
            self._scene = [o for o in self._scene if o.get('label') != label]
            removed = before - len(self._scene)

        if removed == 0:
            return self._error_result(
                f"No object with label '{label}' found",
                guidance="Use canvas.get to see current labels"
            )

        self._save_scene()
        self._notify()
        desc = f"Deleted {removed} object(s) with label '{label}'"
        if self._logger:
            self._logger.success(f"[Canvas] {desc}")
        return self._success_result(desc, metadata={'label': label, 'removed': removed})

    # ------------------------------------------------------------------ #
    #  Internal helpers
    # ------------------------------------------------------------------ #

    def _add_object(self, obj: Dict[str, Any], label: Optional[str]):
        """
        Add object to scene. If label already exists, replace in-place.
        Saves scene to disk after every mutation.
        """
        with self._lock:
            if label:
                for i, existing in enumerate(self._scene):
                    if existing.get('label') == label:
                        self._scene[i] = obj
                        break
                else:
                    self._scene.append(obj)
            else:
                self._scene.append(obj)
        self._save_scene()