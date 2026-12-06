"""配置档案（Profile）与全局设置的持久化。

目录结构::

    mxmacro/
      profiles/
        default.json         # 每个档案一个文件
        FPS.json
      macros/
        FPS/
          spray.json         # 程序文档（模式 / 源码 / 流程行 / 事件）
          spray.mxm          # 可选的引擎二进制副本
      scripts/
        reload.js            # 兼容旧版的全局脚本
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
    mode: str = "record"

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
        d = d if isinstance(d, dict) else {}
        enabled = d.get("enabled", True)
        if isinstance(enabled, str):
            enabled = enabled.strip().casefold() not in {"", "0", "false", "no", "off"}
        return WindowRule(
            process=str(d.get("process", "") or "").strip(),
            title_kw=str(d.get("title_kw", "") or "").strip(),
            profile=str(d.get("profile", "") or "").strip(),
            enabled=bool(enabled),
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
        """兼容旧接口：把录制 / 时间轴宏保存为一个 program。"""
        return self.save_program(
            profile, name, mode="record", events=events, loop=loop, speed=speed,
            tag=tag, engine=engine,
        )

    def save_program(self, profile: str, name: str, mode="record", events=None,
                     source="", flow_steps=None, loop=1, speed=1.0, tag="",
                     engine=None):
        """保存脚本、录制宏或可视化流程。

        可编辑内容保存在 JSON 中；有事件步骤时同时写引擎使用的 .mxm。
        旧版 JSON 没有 ``mode`` 字段时会被当作录制宏继续读取。
        """
        if mode not in ("script", "record", "flow"):
            raise ValueError(f"未知 program 模式：{mode}")
        events = list(events or [])
        flow_steps = list(flow_steps or [])
        now = time.time()
        js = self.paths.macro_path(profile, name, "json")
        mxm = self.paths.macro_path(profile, name, "mxm")
        payload = {
            "name": name, "mode": mode, "loop": int(loop), "speed": float(speed),
            "tag": tag, "updated": now, "source": str(source or ""),
            "flow_steps": flow_steps,
            "events": [e.to_dict() if hasattr(e, "to_dict") else e for e in events],
        }
        tmp = js + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        os.replace(tmp, js)

        if events and engine is not None:
            engine.macro_set(events)
            engine.macro_save(mxm)
        elif os.path.exists(mxm):
            # 清理同名程序切换到脚本 / 空流程后遗留的二进制副本。
            # JSON 中的 mode 是运行时判断依据，旧副本不会被脚本执行路径读取；
            # 因此清理被占用或只读文件失败时，不应让已写入的脚本 JSON 保存失败。
            try:
                os.remove(mxm)
            except OSError:
                pass

        if mode == "flow":
            duration_us = sum(
                max(0, int(float(step.get("delay_ms", 0) or 0))) * 1000
                for step in flow_steps
            )
        else:
            duration_us = events[-1].t_us if events else 0
        info = MacroInfo(
            name=name, steps=len(events), duration_us=duration_us, updated=now,
            loop=int(loop), speed=float(speed), tag=tag, mode=mode,
        )
        return info

    def load_program(self, profile: str, name: str) -> dict | None:
        """读取一个 program 文档；找不到或 JSON 损坏时返回 None。"""
        js = self.paths.macro_path(profile, name, "json")
        if not os.path.exists(js):
            return None
        try:
            with open(js, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["name"] = data.get("name", name)
            data["mode"] = data.get("mode", "record")
            data["source"] = data.get("source", "")
            data["flow_steps"] = data.get("flow_steps", data.get("flow", [])) or []
            data["events"] = [MxEvent.from_dict(d) for d in data.get("events", [])]
            data["loop"] = int(data.get("loop", 1))
            data["speed"] = float(data.get("speed", 1.0))
            return data
        except Exception as e:
            print(f"⚠️ program {name} 读取失败：{e}")
            return None

    def load_macro_events(self, profile: str, name: str) -> list[MxEvent]:
        program = self.load_program(profile, name)
        if program is None:
            return []
        return list(program.get("events", []))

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
