import os
import sys

try:
    import yaml
except Exception as e:
    raise ImportError("PyYAML 未安装。请运行: python -m pip install pyyaml") from e

_HERE = os.path.dirname(__file__)
_CONFIG_PATH = os.path.join(_HERE, "config.yml")

def load_config(path: str = None):
    p = path or _CONFIG_PATH
    with open(p, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data or {}

_data = load_config()

DESIGN = _data.get("DESIGN", {})
CONFIG = _data.get("CONFIG", {})
SIZE_MULT = _data.get("SIZE_MULT", 1.6)
TASKBAR_MARGIN = _data.get("TASKBAR_MARGIN", 40)
WINDOW_SCALE = _data.get("WINDOW_SCALE", 0.75)
FRAME_MARGIN = _data.get("FRAME_MARGIN", 20)
UI_MARGIN = _data.get("UI_MARGIN", 20)

def reload(path: str = None):
    global _data, DESIGN, CONFIG, SIZE_MULT, TASKBAR_MARGIN, WINDOW_SCALE, FRAME_MARGIN, UI_MARGIN
    _data = load_config(path)
    DESIGN = _data.get("DESIGN", DESIGN)
    CONFIG = _data.get("CONFIG", CONFIG)
    SIZE_MULT = _data.get("SIZE_MULT", SIZE_MULT)
    TASKBAR_MARGIN = _data.get("TASKBAR_MARGIN", TASKBAR_MARGIN)
    WINDOW_SCALE = _data.get("WINDOW_SCALE", WINDOW_SCALE)
    FRAME_MARGIN = _data.get("FRAME_MARGIN", FRAME_MARGIN)
    UI_MARGIN = _data.get("UI_MARGIN", UI_MARGIN)
