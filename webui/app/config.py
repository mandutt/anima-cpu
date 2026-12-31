"""Where things are, and the settings the user can change (webui/settings.json under ANIMA_HOME)."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STATIC = REPO / "webui" / "static"
sys.path.insert(0, str(REPO / "tools"))  # convert_lora.py is shared with the command line

DEFAULTS = {
    # engine
    "model": "anima-q4.gguf",
    "llm": "",                  # text encoder file name; empty: auto (q6_K, BF16, q4)
    "decoder": "tae",           # tae: the tiny VAE (fast), vae: the full one
    "tiling": False,            # convert in tiles always; otherwise only where memory is short
    "threads": 0,               # 0: sd.cpp chooses (the physical cores)
    "nice": 5,                  # the desktop stays responsive while drawing
    "keep_alive": -1,           # minutes the model stays loaded when idle; -1: by free memory, 0: not at all
    "lowmem": True,
    "ram_mb": 0,
    "bf16": True,
    "trim_text": True,
    "snapref_keep": 5,
    # pictures
    "format": "png",
    "quality": 92,
    "embed": True,              # the settings inside the picture file
    "preview": "proj",          # none, proj (free), tae (sharp, costs time)
    "library_dirs": [],         # more folders to browse, besides outputs/
    "lora_dirs": [],            # more folders with LoRAs, besides loras/
    # monitor
    "monitor": True,
    "monitor_interval": 2,
}
_RANGES = {"threads": (0, 512), "nice": (0, 19), "keep_alive": (-1, 1440), "ram_mb": (0, 1 << 20),
           "quality": (1, 100), "snapref_keep": (1, 100), "monitor_interval": (1, 30)}
_CHOICES = {"decoder": ("tae", "vae"), "format": ("png", "webp", "jpeg"), "preview": ("none", "proj", "tae")}


def version() -> str:
    """The version of anima-cpu, kept in install.sh."""
    try:
        m = re.search(r"^VERSION=(\S+)", (REPO / "install.sh").read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else "?"
    except OSError:
        return "?"


def write_json(path: Path, value) -> None:
    """Replace a JSON file in one step, so that a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def read_json(path: Path, default):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, type(default)) else default
    except (OSError, ValueError):
        return default


class Config:
    def __init__(self, home: Path):
        self.home = home.resolve()
        self.bin = self.home / "bin-lowmem"
        self.outputs = self.home / "outputs"
        self.loras = self.home / "loras"
        self.refs = self.home / "refs"
        self.wildcards = self.home / "wildcards"
        self.data = self.home / "webui"
        self.thumbs = self.data / "thumbs"
        self.trash = self.data / "trash"
        self.inputs = self.data / "inputs"
        for d in (self.outputs, self.loras, self.refs, self.thumbs, self.trash, self.inputs):
            d.mkdir(parents=True, exist_ok=True)
        self.values = dict(DEFAULTS)
        for k, v in read_json(self.data / "settings.json", {}).items():
            try:
                self.values[k] = self._check(k, v)
            except ValueError:
                pass

    def __getitem__(self, key):
        return self.values[key]

    @property
    def release(self) -> str:
        """Which release of sd-cli is installed now, as install.sh notes it: it may change while the WebUI runs."""
        try:
            return (self.bin / ".sd-tag").read_text().strip()
        except OSError:
            return ""

    @staticmethod
    def _check(key, value):
        if key not in DEFAULTS:
            raise ValueError(f"unknown setting: {key}")
        kind = type(DEFAULTS[key])
        if kind is int and isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ValueError(f"{key}: expected {kind.__name__}")
        if key in _RANGES and not _RANGES[key][0] <= value <= _RANGES[key][1]:
            raise ValueError(f"{key}: out of range")
        if key in _CHOICES and value not in _CHOICES[key]:
            raise ValueError(f"{key}: not one of {', '.join(_CHOICES[key])}")
        if kind is list:
            dirs = []
            for item in value:
                if not isinstance(item, str) or not item.strip():
                    raise ValueError("フォルダの場所を 1 行に 1 つ書いてください")
                p = Path(item.strip()).expanduser()
                if not p.is_absolute() or not p.is_dir():
                    raise ValueError(f"フォルダがありません: {item}")
                if str(p) not in dirs:
                    dirs.append(str(p))
            value = dirs
        if key in ("model", "llm") and (os.sep in value or value.startswith(".")):
            raise ValueError(f"{key}: expected a file name")
        return value

    def update(self, changes: dict) -> None:
        checked = {k: self._check(k, v) for k, v in changes.items()}
        self.values.update(checked)
        write_json(self.data / "settings.json", {k: v for k, v in self.values.items() if v != DEFAULTS[k]})

    def models(self) -> list[str]:
        """Diffusion models in ANIMA_HOME: every big GGUF / safetensors that is not one of the other parts."""
        other = re.compile(r"qwen|(^|[_-])vae|taew|taesd|snapref|lora|steppe|lffd", re.I)
        return sorted(p.name for p in self.home.iterdir()
                      if p.suffix in (".gguf", ".safetensors") and not other.search(p.name)
                      and p.stat().st_size > 300_000_000)

    def llms(self) -> list[str]:
        """Text encoders in ANIMA_HOME: Qwen GGUF / safetensors files."""
        return sorted(p.name for p in self.home.iterdir()
                      if p.suffix in (".gguf", ".safetensors") and re.search(r"qwen", p.name, re.I)
                      and p.is_file() and p.stat().st_size > 100_000_000)

    def missing(self) -> list[str]:
        need = ["bin-lowmem/sd-server", "bin-lowmem/sd-cli", "qwen3-q4.gguf", "vae.safetensors", "taew.safetensors"]
        gone = [n for n in need if not (self.home / n).is_file()]
        if not self.models():
            gone.append("anima-q4.gguf")
        return gone

    @property
    def snapref(self) -> Path:
        return self.home / "snapref_v3.safetensors"

    @property
    def steppe(self) -> Path:
        return self.home / "steppe-wan21.safetensors"

    @property
    def fast_available(self) -> bool:
        m = re.fullmatch(r"anima-lowmem-(\d+)", self.release)
        return bool(m and int(m.group(1)) >= 8 and self.steppe.is_file())

    def lora_dirs(self) -> list[Path]:
        dirs = [self.loras, REPO / "loras", *map(Path, self["lora_dirs"])]
        return list(dict.fromkeys(d.resolve() for d in dirs if d.is_dir()))
