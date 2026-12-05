"""配置档案（Profile）与全局设置的持久化。

目录结构::

    mxmacro/
      profiles/
        default.json         # 每个档案一个文件
        FPS.json
      macros/
        FPS/
          spray.mxm          # 二进制宏（引擎格式，播放零转换开销）
          spray.json         # 同名 JSON（人类可读 / 可 diff）
      scripts/
        reload.js            # 轻量脚本
      settings.json          # 全局设置（当前档案、通道、UI 状态）
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field, asdict

from .engine import MxEvent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ensure(*paths):
    for p in paths:
        os.makedirs(p, exist_ok=True)


class Paths:
    def __init__(self, root: str | None = None):
        self.root = root or ROOT
        self.profiles = os.path.join(self.root, "profiles")
        self.macros = os.path.join(self.root, "macros")
        self.scripts = os.path.join(self.root, "scripts")
        self.settings = os.path.join(self.root, "settings.json")
        _ensure(self.profiles, self.macros, self.scripts)

    def macro_dir(self, profile: str) -> str:
        d = os.path.join(self.macros, _safe(profile))
        os.makedirs(d, exist_ok=True)
        return d

    def macro_path(self, profile: str, name: str, ext="mxm") -> str:
        return os.path.join(self.macro_dir(profile), f"{_safe(name)}.{ext}")

    def profile_path(self, name: str) -> str:
        return os.path.join(self.profiles, f"{_safe(name)}.json")

    def script_path(self, name: str) -> str:
        if not os.path.splitext(name)[1]:
            name += ".js"
        return os.path.join(self.scripts, _safe(name))


def _safe(name: str) -> str:
    bad = '<>:"/\\|?*\0'
    out = "".join("_" if c in bad else c for c in name).strip()
    return out or "untitled"


# ============================== 数据结构 ===================================
@dataclass
class MacroInfo:
    name: str
    steps: int = 0
    duration_us: int = 0
    updated: float = 0.0
    loop: int = 1
    speed: float = 1.0
    tag: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class WindowRule:
    """按前台窗口自动切换档案"""
    process: str = ""          # 进程名（不含路径），如 cs2.exe
    title_kw: str = ""         # 标题关键字（可选）
    profile: str = ""
    enabled: bool = True

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        return WindowRule(
            process=d.get("process", ""), title_kw=d.get("title_kw", ""),
            profile=d.get("profile", ""), enabled=d.get("enabled", True),
        )


@dataclass
class Profile:
    name: str = "default"
    channel: int = 0                # MX_CH_AUTO
    poll_ms: int = 4
    speed_mult_x: float = 1.0
    speed_mult_y: float = 1.0
    random_delay_min_us: int = 0
    random_delay_max_us: int = 0
    bindings: list[dict] = field(default_factory=list)
    macros: dict[str, dict] = field(default_factory=dict)   # name -> MacroInfo dict
    window_rules: list[dict] = field(default_factory=list)
    osd_enabled: bool = True
    note: str = ""

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d) -> "Profile":
        p = Profile()
        for k, v in d.items():
            if hasattr(p, k):
                setattr(p, k, v)
        return p

    def macro_list(self) -> list[MacroInfo]:
        return [MacroInfo(**m) for m in self.macros.values()]


# ============================== 存储 =======================================
class ProfileStore:
    def __init__(self, paths: Paths | None = None):
        self.paths = paths or Paths()

    # ---------- 档案 ----------
    def list_profiles(self) -> list[str]:
        names = []
        for f in sorted(os.listdir(self.paths.profiles)):
            if f.endswith(".json"):
                names.append(f[:-5])
        return names or ["default"]

    def load(self, name: str) -> Profile:
        path = self.paths.profile_path(name)
        if not os.path.exists(path):
            p = Profile(name=name)
            if name != "default":
                p = Profile(name=name)
            return p
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            p = Profile.from_dict(data)
            p.name = name
            return p
        except Exception as e:
            print(f"⚠️ 档案 {name} 读取失败：{e}")
            return Profile(name=name)

    def save(self, profile: Profile):
        profile.macros = dict(profile.macros or {})
        path = self.paths.profile_path(profile.name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(profile.to_dict(), f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    def delete(self, name: str) -> bool:
        if name == "default":
            return False
        path = self.paths.profile_path(name)
        if os.path.exists(path):
            os.remove(path)
        mdir = os.path.join(self.paths.macros, _safe(name))
        if os.path.isdir(mdir):
            shutil.rmtree(mdir, ignore_errors=True)
        return True

    def duplicate(self, src: str, dst: str) -> Profile:
        p = self.load(src)
        p.name = dst
        self.save(p)
        sdir = os.path.join(self.paths.macros, _safe(src))
        ddir = self.paths.macro_dir(dst)
        if os.path.isdir(sdir):
            for f in os.listdir(sdir):
                shutil.copy2(os.path.join(sdir, f), os.path.join(ddir, f))
        return p

    # ---------- 宏 ----------
    def save_macro(self, profile: str, name: str, events: list[MxEvent],
                   loop=1, speed=1.0, tag="", engine=None):
        """同时写 .mxm（引擎用）和 .json（人类可读）"""
        mxm = self.paths.macro_path(profile, name, "mxm")
        if engine is not None:
            engine.macro_set(events)
            engine.macro_save(mxm)
        js = self.paths.macro_path(profile, name, "json")
        payload = {
            "name": name, "loop": loop, "speed": speed, "tag": tag,
            "updated": time.time(),
            "events": [e.to_dict() if hasattr(e, "to_dict") else e for e in events],
        }
        with open(js, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        return MacroInfo(
            name=name, steps=len(events),
            duration_us=(events[-1].t_us if events else 0),
            updated=time.time(), loop=loop, speed=speed, tag=tag,
        )

    def load_macro_events(self, profile: str, name: str) -> list[MxEvent]:
        js = self.paths.macro_path(profile, name, "json")
        if os.path.exists(js):
            try:
                with open(js, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return [MxEvent.from_dict(d) for d in data.get("events", [])]
            except Exception as e:
                print(f"⚠️ 宏 {name} 读取失败：{e}")
        return []

    def list_macros(self, profile: str) -> list[str]:
        d = os.path.join(self.paths.macros, _safe(profile))
        if not os.path.isdir(d):
            return []
        return sorted(os.path.splitext(f)[0] for f in os.listdir(d) if f.endswith(".json"))

    def delete_macro(self, profile: str, name: str):
        for ext in ("mxm", "json"):
            p = self.paths.macro_path(profile, name, ext)
            if os.path.exists(p):
                os.remove(p)

    # ---------- 全局设置 ----------
    def load_settings(self) -> dict:
        if os.path.exists(self.paths.settings):
            try:
                with open(self.paths.settings, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"profile": "default", "channel": 0, "minimize_to_tray": True,
                "osd": True, "run_as_admin_hint": True}

    def save_settings(self, data: dict):
        tmp = self.paths.settings + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.paths.settings)
