"""Input validation + injection tests (T19, D15/D16)."""

import pytest
from lumadesk import auth, input_ctl, server
from lumadesk.capture import Frame
from lumadesk.db import open_db
from lumadesk.sessions import SessionManager, load_or_create_secret
from starlette.testclient import TestClient

WS_HEADERS = {"origin": "http://testserver"}


@pytest.mark.parametrize("message", [
    {"type": "mouse", "action": "move", "x": 0.5, "y": 0.25},
    {"type": "mouse", "action": "down", "button": "right"},
    {"type": "mouse", "action": "up", "button": "middle"},
    {"type": "wheel", "dx": -120, "dy": 240},
    {"type": "key", "code": "Tab", "action": "down"},
    {"type": "key", "code": "F5", "action": "press"},
    {"type": "key", "key": "a", "action": "press"},
    {"type": "combo", "codes": ["AltLeft", "Tab"]},
])
def test_valid_messages(message):
    assert input_ctl.validate_message(message)


@pytest.mark.parametrize("message", [
    {"type": "mouse", "action": "move", "x": 1.5, "y": 0.5},
    {"type": "mouse", "action": "move", "x": -0.1, "y": 0.5},
    {"type": "mouse", "action": "move", "x": "0.5", "y": 0.5},
    {"type": "mouse", "action": "move", "x": True, "y": 0.5},
    {"type": "mouse", "action": "move_rel", "dx": 2, "dy": 0},
    {"type": "mouse", "action": "move_rel", "dx": 0, "dy": "1"},
    {"type": "mouse", "action": "down", "button": "side"},
    {"type": "mouse", "action": "click"},
    {"type": "wheel", "dx": 99999, "dy": 0},
    {"type": "wheel", "dx": 1.5, "dy": 0},
    {"type": "key", "code": "ControlRightEscape", "action": "press"},
    {"type": "key", "key": "ab", "action": "press"},
    {"type": "key", "key": "\x03", "action": "press"},
    {"type": "combo", "codes": []},
    {"type": "combo", "codes": ["AltLeft", "Delete", "Tab", "Escape", "F1"]},
    {"type": "combo", "codes": ["NotAKey"]},
    {"type": "evil"},
])
def test_rejected_messages(message):
    with pytest.raises(ValueError):
        input_ctl.validate_message(message)


class FakeMouse:
    class Button:
        left = "left"
        right = "right"
        middle = "middle"

    def __init__(self):
        self.events = []
        self.position = None

    def press(self, button):
        self.events.append(("press", button))

    def release(self, button):
        self.events.append(("release", button))

    def scroll(self, dx, dy):
        self.events.append(("scroll", dx, dy))


class FakeKeyboard:
    def __init__(self):
        self.events = []

    def press(self, key):
        self.events.append(("press", key))

    def release(self, key):
        self.events.append(("release", key))


def _controller():
    mouse, keyboard = FakeMouse(), FakeKeyboard()
    return input_ctl.InputController(mouse, keyboard), mouse, keyboard


def test_move_maps_normalised_to_physical_pixels():
    ctl, mouse, _ = _controller()
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "move", "x": 0.5,
                                           "y": 0.25}), (100, 50, 1600, 900))
    assert mouse.position == (900, 275)


def test_click_with_coordinates_warps_then_presses():
    """Regression: a down message carrying x,y must warp BEFORE pressing (no race)."""
    mouse, keyboard = FakeMouse(), FakeKeyboard()
    ctl = input_ctl.InputController(mouse, keyboard)
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "down", "button": "left",
                                           "x": 0.25, "y": 0.75}), (100, 50, 1600, 900))
    assert mouse.position == (500, 725)
    assert mouse.events == [("press", "left")]


def test_move_rel_adds_fraction_of_screen_and_clamps():
    ctl, mouse, _ = _controller()
    mouse.position = (500, 300)
    monitor = (100, 50, 1600, 900)
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "move_rel",
                                           "dx": 0.1, "dy": -0.1}), monitor)
    assert mouse.position == (660, 210)
    mouse.position = (1090, 100)
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "move_rel",
                                           "dx": 0.9, "dy": -0.9}), (100, 50, 1600, 900))
    assert mouse.position == (1699, 50)


def test_move_rel_without_known_position_starts_at_centre():
    ctl, mouse, _ = _controller()
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "move_rel",
                                           "dx": 0.5, "dy": 0.5}), (0, 0, 1000, 1000))
    assert mouse.position == (999, 999)


def test_buttons_and_wheel():
    ctl, mouse, _ = _controller()
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "down",
                                           "button": "right"}), (0, 0, 100, 100))
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "up",
                                           "button": "right"}), (0, 0, 100, 100))
    ctl.inject(input_ctl.validate_message({"type": "wheel", "dx": 0, "dy": 240}),
               (0, 0, 100, 100))
    ctl.inject(input_ctl.validate_message({"type": "wheel", "dx": -120, "dy": 0}),
               (0, 0, 100, 100))
    assert mouse.events == [("press", "right"), ("release", "right"),
                            ("scroll", 0, -2.0), ("scroll", 1.0, 0)]


def test_real_pynput_controller_has_no_button_attribute():
    """Regression: Button is a module attribute, not Controller.Button."""
    from pynput import mouse as real_mouse

    class ModuleButtonMouse:
        def __init__(self):
            self.events = []

        def press(self, button):
            self.events.append(("press", button))

        def release(self, button):
            self.events.append(("release", button))

    fake = ModuleButtonMouse()
    assert not hasattr(real_mouse.Controller, "Button")
    ctl = input_ctl.InputController(fake, FakeKeyboard())
    ctl.inject(input_ctl.validate_message({"type": "mouse", "action": "down",
                                           "button": "left"}), (0, 0, 10, 10))
    assert fake.events == [("press", real_mouse.Button.left)]


def test_printable_char_types():
    ctl, _, keyboard = _controller()
    ctl.inject(input_ctl.validate_message({"type": "key", "key": "h"}), (0, 0, 10, 10))
    assert keyboard.events == [("press", "h"), ("release", "h")]


def test_special_key_down_up_and_tap():
    ctl, _, keyboard = _controller()
    ctl.inject(input_ctl.validate_message({"type": "key", "code": "Tab", "action": "down"}),
               (0, 0, 10, 10))
    ctl.inject(input_ctl.validate_message({"type": "key", "code": "Tab", "action": "up"}),
               (0, 0, 10, 10))
    ctl.inject(input_ctl.validate_message({"type": "key", "code": "F5", "action": "press"}),
               (0, 0, 10, 10))
    from pynput import keyboard as kb

    assert keyboard.events == [("press", kb.Key.tab), ("release", kb.Key.tab),
                               ("press", kb.Key.f5), ("release", kb.Key.f5)]


def test_combo_presses_in_order_and_releases_in_reverse():
    ctl, _, keyboard = _controller()
    ctl.inject(input_ctl.validate_message({"type": "combo", "codes": ["AltLeft", "Tab"]}),
               (0, 0, 10, 10))
    from pynput import keyboard as kb

    assert keyboard.events == [("press", kb.Key.alt_l), ("press", kb.Key.tab),
                               ("release", kb.Key.tab), ("release", kb.Key.alt_l)]


def test_combo_with_character_key_is_allowed_and_injected():
    ctl, _, keyboard = _controller()
    ctl.inject(input_ctl.validate_message(
        {"type": "combo", "codes": ["ControlLeft", "c"]}), (0, 0, 10, 10))
    from pynput import keyboard as kb

    assert keyboard.events == [("press", kb.Key.ctrl_l), ("press", "c"),
                               ("release", "c"), ("release", kb.Key.ctrl_l)]


def test_combo_rejects_unknown_multi_character_code():
    with pytest.raises(ValueError):
        input_ctl.validate_message({"type": "combo", "codes": ["ControlLeft", "KeyC"]})


# --- server-side enforcement ------------------------------------------------
class FakeEngine:
    def __init__(self):
        self.frame = Frame(jpeg=b"\xff\xd8\xff\xd9", width=100, height=50,
                           monitor=(10, 20, 400, 200), cursor=(0, 0), seq=1, ts=1.0)

    def latest(self):
        return self.frame

    def set_viewers(self, count):
        pass


@pytest.fixture()
def ctx(tmp_path):
    db = open_db(tmp_path / "data")
    context = server.AppContext(
        db=db,
        sessions=SessionManager(db, load_or_create_secret(tmp_path / "data")),
        throttle=auth.LoginThrottle(),
        public_port=8765,
        admin_port=8766,
        hub=server.SessionHub(),
        engine=FakeEngine(),
    )
    yield context
    db.close()


def _client(ctx):
    return TestClient(server.create_public_app(ctx), base_url="http://testserver")


def _open(ctx, controller=True):
    token, _ = ctx.sessions.create("alice", approved=True, controller=controller)
    client = _client(ctx)
    return client, token


def _skip(ws, want):
    import json

    for _ in range(50):
        message = ws.receive()
        if "text" not in message:
            continue  # binary frame payload
        data = json.loads(message["text"])
        if data["type"] == want:
            return data
    raise AssertionError(want)


def test_controller_input_reaches_the_injector(ctx):
    ctl, mouse, _ = _controller()
    ctx.input_ctl = ctl
    client, token = _open(ctx)
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        ws.receive_json()
        ws.send_text('{"type":"mouse","action":"move","x":0.5,"y":0.5}')
        _skip(ws, "frame")
    for _ in range(50):
        if mouse.position is not None:
            break
        import time
        time.sleep(0.02)
    assert mouse.position == (210, 120)


def test_view_only_setting_blocks_input(ctx):
    ctl, mouse, _ = _controller()
    ctx.input_ctl = ctl
    ctx.db.set_setting("view_only", True)
    client, token = _open(ctx)
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        ws.receive_json()
        ws.send_text('{"type":"key","key":"a"}')
        msg = _skip(ws, "rejected")
    assert msg["reason"] == "view_only"
    assert mouse.position is None


def test_non_controller_session_is_view_only(ctx):
    ctl, mouse, _ = _controller()
    ctx.input_ctl = ctl
    client, token = _open(ctx, controller=False)
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        ws.receive_json()
        ws.send_text('{"type":"mouse","action":"move","x":0.9,"y":0.9}')
        msg = _skip(ws, "rejected")
    assert msg["reason"] == "view_only"
    assert mouse.position is None


def test_schema_errors_are_reported_not_injected(ctx):
    ctl, mouse, _ = _controller()
    ctx.input_ctl = ctl
    client, token = _open(ctx)
    with client.websocket_connect(
        "/ws", headers={**WS_HEADERS, "cookie": f"rl_session={token}"}
    ) as ws:
        ws.receive_json()
        ws.send_text('{"type":"mouse","action":"move","x":4,"y":0.5}')
        msg = _skip(ws, "rejected")
    assert msg["reason"] == "schema"
    assert mouse.position is None
