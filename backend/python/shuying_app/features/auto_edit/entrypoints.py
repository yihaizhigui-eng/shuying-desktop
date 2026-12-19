"""Resolve only the component's current source or protected-bytecode mode."""
from pathlib import Path


def runtime_entry(name):
    path = Path(__file__).with_name(name + Path(__file__).suffix)
    if not path.is_file():
        raise FileNotFoundError(f"剪辑运行文件不存在：{path}")
    return path
