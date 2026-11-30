"""Input validation + injection (D15, D16).

Messages carry normalised 0..1 coordinates. Only whitelisted special keys are accepted;
printable characters are sent as single-char keys. Ctrl+Alt+Del is impossible by design.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

BUTTONS = {"left", "right", "middle"}
MAX_WHEEL = 2000
MAX_COMBO = 4

# browser KeyboardEvent.code -> pynput attribute name on keyboard.Key
SPECIAL_KEYS: dict[str, str] = {
    "Escape": "esc",
    "Tab": "tab",
    "Enter": "enter",
    "Backspace": "backspace",
    "Delete": "delete",
    "Insert": "insert",
    "Home": "home",
    "End": "end",
    "PageUp": "page_up",
    "PageDown": "page_down",
    "ArrowUp": "up",
    "ArrowDown": "down",
    "ArrowLeft": "left",
    "ArrowRight": "right",
    "Space": "space",
    "CapsLock": "caps_lock",
    "PrintScreen": "print_screen",
    "ShiftLeft": "shift_l",
    "ShiftRight": "shift_r",
    "ControlLeft": "ctrl_l",
    "ControlRight": "ctrl_r",
    "AltLeft": "alt_l",
    "AltRight": "alt_r",
    "MetaLeft": "cmd",
    "MetaRight": "cmd_r",
    "F1": "f1", "F2": "f2", "F3": "f3", "F4": "f4", "F5": "f5", "F6": "f6",
    "F7": "f7", "F8": "f8", "F9": "f9", "F10": "f10", "F11": "f11", "F12": "f12",
}


@dataclass(frozen=True)
class Action:
    kind: str  # move | move_rel | button | wheel | key | combo
    x: float = 0.0
    y: float = 0.0
    has_xy: bool = False
    button: str = "left"
    dx: int = 0
    dy: int = 0
    rdx: float = 0.0
    rdy: float = 0.0
    code: str = ""
    char: str = ""
    press: bool = True
    tap: bool = False
    codes: tuple[str, ...] = ()


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not (lo <= number <= hi):
        raise ValueError(f"{name} out of range [{lo},{hi}]")
    return number


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not (lo <= value <= hi):
        raise ValueError(f"{name} out of range [{lo},{hi}]")
    return value


def validate_message(message: dict[str, Any]) -> Action:
    """Strict schema check for input messages; raises ValueError when anything is off."""
    kind = message.get("type")
    if kind == "mouse":
        action = message.get("action")
        button = message.get("button", "left")
        if button not in BUTTONS:
            raise ValueError(f"bad button {button!r}")
        if action == "move":
            return Action("move", _num(message.get("x"), "x", 0, 1),
                          _num(message.get("y"), "y", 0, 1), has_xy=True)
        if action == "move_rel":
            # Trackpad mode: a fraction of the whole screen, clamped by the client.
            return Action("move_rel", rdx=_num(message.get("dx", 0), "dx", -1, 1),
                          rdy=_num(message.get("dy", 0), "dy", -1, 1))
        if action in ("down", "up"):
            has_xy = "x" in message or "y" in message
            x = _num(message.get("x", 0), "x", 0, 1) if has_xy else 0.0
            y = _num(message.get("y", 0), "y", 0, 1) if has_xy else 0.0
            return Action("button", x, y, has_xy, button, press=action == "down")
        raise ValueError(f"bad mouse action {action!r}")
    if kind == "wheel":
        return Action(
            "wheel",
            dx=_int(message.get("dx", 0), "dx", -MAX_WHEEL, MAX_WHEEL),
            dy=_int(message.get("dy", 0), "dy", -MAX_WHEEL, MAX_WHEEL),
        )
    if kind == "key":
        action = message.get("action", "press")
        if action not in ("down", "up", "press"):
            raise ValueError(f"bad key action {action!r}")
        code = message.get("code")
        char = message.get("key")
        if code is not None:
            if not isinstance(code, str) or code not in SPECIAL_KEYS:
                raise ValueError(f"key code not allowed: {code!r}")
            return Action("key", code=code, press=action != "up", tap=action == "press")
        if char is None:
            raise ValueError("key needs code or key")
        if not isinstance(char, str) or len(char) != 1 or not char.isprintable():
            raise ValueError("printable key must be a single character")
        if action != "press":
            raise ValueError("printable characters only support press")
        return Action("key", char=char)
    if kind == "combo":
        codes = message.get("codes")
        if not isinstance(codes, list) or not (1 <= len(codes) <= MAX_COMBO):
            raise ValueError("combo needs 1..4 codes")
        for code in codes:
            if not isinstance(code, str):
                raise ValueError(f"combo code not allowed: {code!r}")
            if code in SPECIAL_KEYS:
                continue
            if len(code) == 1 and code.isprintable():
                continue  # a plain character such as c for Ctrl+C
            raise ValueError(f"combo code not allowed: {code!r}")
        return Action("combo", codes=tuple(codes))
    raise ValueError(f"unknown input type {kind!r}")


class InputController:
    """Thin pynput wrapper; the mouse/keyboard objects are injectable for tests."""

    def __init__(self, mouse: Any = None, keyboard: Any = None) -> None:
        self._mouse = mouse
        self._keyboard = keyboard

    def _ensure(self):
        if self._mouse is None or self._keyboard is None:
            from pynput import keyboard as kb
            from pynput import mouse as ms

            self._mouse = self._mouse or ms.Controller()
            self._keyboard = self._keyboard or kb.Controller()
        return self._mouse, self._keyboard

    @staticmethod
    def _key_object(code: str):
        from pynput import keyboard as kb

        if code in SPECIAL_KEYS:
            return getattr(kb.Key, SPECIAL_KEYS[code])
        return code  # a single printable character used inside a combo

    def inject(self, action: Action, monitor: tuple[int, int, int, int]) -> None:
        mouse, keyboard = self._ensure()
        left, top, width, height = monitor
        if action.kind == "move":
            mouse.position = (round(left + action.x * width), round(top + action.y * height))
        elif action.kind == "move_rel":
            current = getattr(mouse, "position", None)
            if not current:
                current = (left + width / 2, top + height / 2)
            nx = min(left + width - 1, max(left, current[0] + action.rdx * width))
            ny = min(top + height - 1, max(top, current[1] + action.rdy * height))
            mouse.position = (round(nx), round(ny))
        elif action.kind == "button":
            if action.has_xy:
                mouse.position = (round(left + action.x * width), round(top + action.y * height))
            button_class = getattr(mouse, "Button", None)
            if button_class is None:  # real pynput: Button lives on the module
                from pynput.mouse import Button as button_class
            handler = mouse.press if action.press else mouse.release
            handler(getattr(button_class, action.button))
        elif action.kind == "wheel":
            if action.dy:
                mouse.scroll(0, -action.dy / 120)
            if action.dx:
                mouse.scroll(-action.dx / 120, 0)
        elif action.kind == "key":
            if action.char:
                keyboard.press(action.char)
                keyboard.release(action.char)
            else:
                key = self._key_object(action.code)
                if action.tap:
                    keyboard.press(key)
                    keyboard.release(key)
                elif action.press:
                    keyboard.press(key)
                else:
                    keyboard.release(key)
        elif action.kind == "combo":
            keys = [self._key_object(code) for code in action.codes]
            for key in keys:
                keyboard.press(key)
            for key in reversed(keys):
                keyboard.release(key)
