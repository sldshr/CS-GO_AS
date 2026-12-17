#!/usr/bin/env python3

from __future__ import annotations

import sys

VERSION = "4.3.0"
AUTHOR_NAME = "solidlink.devs.surf"
AUTHOR_URL = "https://solidlink.devs.surf"
ENV_PROFILE = "universal"

if sys.platform != "linux":
    if "--version" in sys.argv:
        print(f"CS-GO AS {VERSION} [{ENV_PROFILE}] ({AUTHOR_URL})")
        sys.exit(0)
    print(f"[  FAIL   ] CS-GO AS v{VERSION} работает только на Linux (evdev/uinput).")
    print("[  INFO   ] Версии для Windows и macOS не поддерживаются.")
    sys.exit(1)

import argparse
import collections
import fcntl
import grp
import json
import math
import os
import pwd
import re
import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

DEFAULT_PROCESS_NAMES = ["csgo.exe", "csgo_linux64"]

DEFAULT_STOP_MS = 105
DEFAULT_MIN_STOP_MS = 28
DEFAULT_MAX_STOP_MS = 140
MIN_HELD_MS = 15.0

SV_FRICTION = 5.2
SV_ACCEL = 5.5
SV_STOPSPEED = 80.0
WALK_SPEED_MULT = 0.52
CROUCH_SPEED_MULT = 0.34
ACC_SPEED_FRAC = 0.34
REF_MAXSPEED = 225.0
REF_STOP_MS = 121.0
PHYS_SUBSTEP = 1.0 / 128.0

DEFAULT_FPS = 60.0
DEFAULT_FPS_MIN = 32.0
DEFAULT_FPS_FLOOR = 20.0
DEFAULT_JITTER_MS = 5.0
REF_FT_MS = 1000.0 / 60.0
TELEMETRY_STALE_SEC = 2.5

ACCEL_TAU_SEC = 0.165
ACCEL_FULL_SEC = 0.50
ACCEL_NORM = 1.0 - math.exp(-ACCEL_FULL_SEC / ACCEL_TAU_SEC)

DOUBLE_TAP_MAX_FT_MS = 13.0
DOUBLE_TAP_MAX_JITTER_MS = 3.0
DOUBLE_TAP_MIN_TOTAL_MS = 60
DOUBLE_TAP_MIN_GAP_MS = 14
DOUBLE_TAP_MIN_MICRO_MS = 18

WALK_SCALE = 0.48
DIAGONAL_SCALE = 0.85

DEFAULT_SPRAY_Y = 4
DEFAULT_SPRAY_X = 0
DEFAULT_SPRAY_MS = 40
DEFAULT_SPRAY_DELAY = 90

DEFAULT_DEC_KEY = "KEY_F5"
DEFAULT_INC_KEY = "KEY_F6"
DEFAULT_STATUS_KEY = "KEY_F7"
DEFAULT_TOGGLE_KEY = "KEY_F8"
DEFAULT_PROFILE_KEY = "KEY_F9"

TUNE_STEP_MS = 5
CHAT_IDLE_TIMEOUT_SEC = 15.0
AIR_GUARD_SEC = 0.48
TAP_MAX_MS = 140.0
BURST_MAX_MS = 420.0
NOTIFY_REPLACE_ID = 94831

CONFIG_DIR_NAME = "csgo_as"
CONFIG_FILE_NAME = "config.json"

RETRY_DEVICE_SEC = 2.5
RETRY_UINPUT_SEC = 3.0
RETRY_ERROR_SEC = 2.0

VIRTUAL_KBD_NAME = "CS-GO AS Virtual Keyboard"
VIRTUAL_MOUSE_NAME = "CS-GO AS Virtual Mouse"

WRAPPER_EXECUTABLES = {
    "python", "python3", "python3.11", "python3.12", "python3.13", "python3.14",
    "sh", "bash", "zsh", "fish", "dash", "env",
    "proton", "reaper", "steam", "steam-runtime-launcher-service",
    "pressure-vessel-wrap", "pressure-vessel-adverb", "pv-bwrap", "pv-adverb", "bwrap",
    "srt-bwrap", "gamemoderun", "mangohud", "gamescope", "nice", "ionice", "taskset",
    "sudo", "grep", "rg", "pgrep", "pkill", "gdb", "strace",
}

IGNORED_DEVICE_TOKENS = (
    "cs-go as virtual",
    "autostop virtual",
    "power button",
    "sleep button",
    "video bus",
    "pc speaker",
    "ydotoold",
    "ydotool",
    "kde connect",
    "hdmi/dp",
    "hda intel",
    "hda ati",
    "hda nvidia",
    "avrcp",
    "uinput",
    "py-evdev",
    "virtual core",
    "xtest",
    "keyd virtual",
    "kanata",
)

NON_KEYBOARD_PENALTY_TOKENS = (
    "consumer control",
    "system control",
    "mouse",
    "touchpad",
    "trackpad",
    "trackpoint",
    "headset",
    "webcam",
    "camera",
    "audio",
    "rgb",
    "led",
    "control",
    "hotkey",
    "wmi",
    "wireless radio",
)

GAME_WINDOW_TOKENS = ("csgo", "csgo.exe", "steam_app_730", "counter-strike", "gamescope", "hl2_linux")

BANNER_ART = (
    r" ██████╗███████╗       ██████╗  ██████╗      █████╗ ███████╗",
    r"██╔════╝██╔════╝      ██╔════╝ ██╔═══██╗    ██╔══██╗██╔════╝",
    r"██║     ███████╗█████╗██║  ███╗██║   ██║    ███████║███████╗",
    r"██║     ╚════██║╚════╝██║   ██║██║   ██║    ██╔══██║╚════██║",
    r"╚██████╗███████║      ╚██████╗ ╚██████╔╝    ██║  ██║███████║",
    r" ╚═════╝╚══════╝       ╚═════╝  ╚═════╝     ╚═╝  ╚═╝╚══════╝",
)

DEFAULT_THEME = "cyan"
THEMES: Dict[str, Tuple[Tuple[int, ...], int, int, int, str]] = {
    "cyan": ((51, 45, 39, 38, 33, 32), 39, 195, 123, "\033[1;36m"),
    "emerald": ((121, 85, 49, 48, 42, 36), 42, 194, 158, "\033[1;32m"),
    "amber": ((229, 222, 221, 215, 214, 208), 214, 230, 228, "\033[1;33m"),
    "violet": ((213, 177, 171, 141, 135, 99), 141, 225, 219, "\033[1;35m"),
}
SPARK_CHARS = "▁▂▃▄▅▆▇█"

BANNER_GRADIENT: Tuple[str, ...] = tuple(f"\033[1;38;5;{c}m" for c in THEMES[DEFAULT_THEME][0])

BANNER_PAD_X = 3
BANNER_INNER_W = len(BANNER_ART[0]) + BANNER_PAD_X * 2
BANNER_WIDTH = BANNER_INNER_W + 2
BANNER_FRAME_DIM = "\033[38;5;240m"
BANNER_FRAME_ACCENT = "\033[1;38;5;39m"
BANNER_FLASH = "\033[1;38;5;195m"
BANNER_GLOW = "\033[1;38;5;123m"
BANNER_SHADOW = "\033[38;5;237m"
_theme_name = DEFAULT_THEME
_theme_fg = THEMES[DEFAULT_THEME][4]
SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
BOOT_STAGES = (
    (16, "инициализация терминала"),
    (36, "загрузка конфигурации"),
    (58, "подготовка 2D-модуля"),
    (80, "подключение FPS-монитора"),
    (100, "защита от сбоев активна"),
)

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
UNDERLINE = "\033[4m"
FG_RED = "\033[1;31m"
FG_GREEN = "\033[1;32m"
FG_YELLOW = "\033[1;33m"
FG_BLUE = "\033[1;34m"
FG_MAGENTA = "\033[1;35m"
FG_CYAN = "\033[1;36m"
FG_WHITE = "\033[1;37m"

STATUS_COLORS = {
    "OK": FG_GREEN,
    "FAIL": FG_RED,
    "WARN": FG_YELLOW,
    "RUNNING": FG_CYAN,
    "WAIT": FG_BLUE,
    "PAUSED": FG_YELLOW,
    "CONFIG": FG_BLUE,
    "TUNE": FG_CYAN,
    "TIP": FG_GREEN,
    "INFO": FG_WHITE,
    "DEBUG": DIM,
    "STOP": FG_MAGENTA,
}

_use_color = False
_is_tty = False
_last_title = ""
_log_lock = threading.Lock()
_ANSI_STRIP_RE = re.compile(r"\x1b\[[0-9;]*m|\x1b\]8;;.*?\x1b\\")


def strip_ansi(text: str) -> str:
    return _ANSI_STRIP_RE.sub("", text)


def init_colors(force_on: bool = False, force_off: bool = False) -> None:
    global _use_color, _is_tty
    term = os.environ.get("TERM", "")
    _is_tty = bool(sys.stdout.isatty() and term != "dumb")
    if force_off or os.environ.get("NO_COLOR") is not None:
        _use_color = False
    elif force_on:
        _use_color = True
    else:
        _use_color = _is_tty


def apply_theme(name: str) -> None:
    global BANNER_GRADIENT, BANNER_FRAME_ACCENT, BANNER_FLASH, BANNER_GLOW, _theme_name, _theme_fg
    key = (name or DEFAULT_THEME).strip().lower()
    if key not in THEMES:
        key = DEFAULT_THEME
    grad, accent, flash, glow, fg = THEMES[key]
    _theme_name = key
    BANNER_GRADIENT = tuple(f"\033[1;38;5;{c}m" for c in grad)
    BANNER_FRAME_ACCENT = f"\033[1;38;5;{accent}m"
    BANNER_FLASH = f"\033[1;38;5;{flash}m"
    BANNER_GLOW = f"\033[1;38;5;{glow}m"
    _theme_fg = fg
    STATUS_COLORS["RUNNING"] = fg
    STATUS_COLORS["TUNE"] = fg


def _peek_argv_value(flag: str) -> Optional[str]:
    argv = sys.argv[1:]
    for idx, arg in enumerate(argv):
        if arg == flag and idx + 1 < len(argv):
            return argv[idx + 1]
        if arg.startswith(flag + "="):
            return arg.split("=", 1)[1]
    return None


ENV_PROFILES: Dict[str, Dict[str, str]] = {
    "universal": {
        "label": "Universal (авто)",
        "tag": "LINUX",
        "notify_hint": "notify-send (KDE / GNOME / dunst / mako / swaync)",
        "focus_hint": "kdotool / hyprctl / swaymsg / niri / xprop / xdotool",
    },
    "kde": {
        "label": "KDE Plasma (5/6)",
        "tag": "KDE PLASMA",
        "notify_hint": "notify-send (уведомления KDE Plasma)",
        "focus_hint": "Wayland: kdotool · X11: xprop / xdotool",
    },
    "gnome": {
        "label": "GNOME",
        "tag": "GNOME",
        "notify_hint": "notify-send (уведомления GNOME Shell)",
        "focus_hint": "Wayland: недоступно без расширений (используй F8) · X11: xprop / xdotool",
    },
    "wlroots": {
        "label": "Hyprland / Sway / Niri",
        "tag": "HYPR / SWAY",
        "notify_hint": "notify-send (требуется демон: dunst, mako или swaync)",
        "focus_hint": "hyprctl / swaymsg / niri (встроены в композитор)",
    },
    "x11": {
        "label": "X11 (XFCE / i3 / Cinnamon / MATE)",
        "tag": "X11 DESKTOP",
        "notify_hint": "notify-send (xfce4-notifyd / dunst)",
        "focus_hint": "xprop / xdotool",
    },
}

DISTRO_PKGS: Dict[str, Dict[str, str]] = {
    "arch": {
        "evdev": "sudo pacman -S python-evdev",
        "mesa": "sudo pacman -S vulkan-mesa-layers lib32-vulkan-mesa-layers",
        "notify": "sudo pacman -S libnotify",
        "x11_focus": "sudo pacman -S xorg-xprop xdotool",
        "kde_focus": "yay -S kdotool",
    },
    "debian": {
        "evdev": "sudo apt install python3-evdev",
        "mesa": "sudo apt install mesa-vulkan-drivers mesa-vulkan-drivers:i386",
        "notify": "sudo apt install libnotify-bin",
        "x11_focus": "sudo apt install x11-utils xdotool",
        "kde_focus": "cargo install kdotool",
    },
    "fedora": {
        "evdev": "sudo dnf install python3-evdev",
        "mesa": "sudo dnf install mesa-vulkan-drivers.x86_64 mesa-vulkan-drivers.i686",
        "notify": "sudo dnf install libnotify",
        "x11_focus": "sudo dnf install xprop xdotool",
        "kde_focus": "cargo install kdotool",
    },
    "suse": {
        "evdev": "sudo zypper install python3-evdev",
        "mesa": "sudo zypper install Mesa-vulkan-overlay",
        "notify": "sudo zypper install libnotify-tools",
        "x11_focus": "sudo zypper install xprop xdotool",
        "kde_focus": "cargo install kdotool",
    },
    "void": {
        "evdev": "sudo xbps-install -S python3-evdev",
        "mesa": "sudo xbps-install -S mesa-vulkan-overlay-layer",
        "notify": "sudo xbps-install -S libnotify",
        "x11_focus": "sudo xbps-install -S xprop xdotool",
        "kde_focus": "cargo install kdotool",
    },
    "generic": {
        "evdev": "python3 -m pip install --user evdev  (или пакет python3-evdev / python-evdev)",
        "mesa": "установи пакет Mesa Vulkan overlay layer (64-bit и 32-bit)",
        "notify": "установи пакет libnotify (утилита notify-send)",
        "x11_focus": "установи xprop и/или xdotool",
        "kde_focus": "cargo install kdotool",
    },
}

_env_profile = ENV_PROFILE


def apply_env(name: str) -> None:
    global _env_profile
    key = (name or ENV_PROFILE).strip().lower()
    _env_profile = key if key in ENV_PROFILES else ENV_PROFILE


def detect_distro(os_release_path: str = "/etc/os-release") -> Tuple[str, str, str]:
    vals: Dict[str, str] = {}
    try:
        with open(os_release_path, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        return ("LINUX", "Linux", "generic")

    did = vals.get("ID", "").lower()
    dlike = set(vals.get("ID_LIKE", "").lower().split())
    pretty = vals.get("PRETTY_NAME") or vals.get("NAME") or "Linux"
    tokens = {did} | dlike

    if tokens & {"arch", "manjaro", "endeavouros", "cachyos", "garuda", "steamos", "artix"}:
        family = "arch"
    elif tokens & {"debian", "ubuntu", "linuxmint", "pop", "elementary", "kali", "zorin", "neon"}:
        family = "debian"
    elif tokens & {"fedora", "rhel", "centos", "rocky", "almalinux", "nobara", "bazzite"}:
        family = "fedora"
    elif tokens & {"opensuse", "opensuse-tumbleweed", "opensuse-leap", "suse", "sles"}:
        family = "suse"
    elif "void" in tokens:
        family = "void"
    else:
        family = "generic"

    tag_map = {
        "arch": "ARCH",
        "manjaro": "MANJARO",
        "endeavouros": "ENDEAVOUR",
        "cachyos": "CACHYOS",
        "steamos": "STEAMOS",
        "garuda": "GARUDA",
        "ubuntu": "UBUNTU",
        "debian": "DEBIAN",
        "linuxmint": "MINT",
        "pop": "POP!_OS",
        "neon": "KDE NEON",
        "fedora": "FEDORA",
        "nobara": "NOBARA",
        "bazzite": "BAZZITE",
        "opensuse-tumbleweed": "OPENSUSE",
        "opensuse-leap": "OPENSUSE",
        "opensuse": "OPENSUSE",
        "void": "VOID",
        "nixos": "NIXOS",
        "gentoo": "GENTOO",
    }
    short = tag_map.get(did)
    if not short:
        raw_name = (vals.get("NAME") or "LINUX").upper().replace(" LINUX", "").strip()
        short = (raw_name.split()[0] if raw_name else "LINUX")[:12]
    return (short, pretty, family)


def detect_session_type() -> str:
    sess = os.environ.get("XDG_SESSION_TYPE", "").strip().lower()
    if sess in ("wayland", "x11"):
        return sess
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "tty"


def detect_desktop_info() -> Tuple[str, str]:
    desk = f"{os.environ.get('XDG_CURRENT_DESKTOP', '')} {os.environ.get('DESKTOP_SESSION', '')}".lower()
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in desk:
        return ("wlroots", "HYPRLAND")
    if os.environ.get("SWAYSOCK") or "sway" in desk:
        return ("wlroots", "SWAY")
    if os.environ.get("NIRI_SOCKET") or "niri" in desk:
        return ("wlroots", "NIRI")
    if "kde" in desk or "plasma" in desk:
        return ("kde", "KDE PLASMA")
    if "gnome" in desk or "ubuntu" in desk or "pop" in desk or "zorin" in desk or "pantheon" in desk:
        return ("gnome", "GNOME")
    if "xfce" in desk:
        return ("x11", "XFCE")
    if "cinnamon" in desk:
        return ("x11", "CINNAMON")
    if "mate" in desk:
        return ("x11", "MATE")
    if "i3" in desk:
        return ("x11", "I3")
    if "bspwm" in desk:
        return ("x11", "BSPWM")
    if "openbox" in desk:
        return ("x11", "OPENBOX")
    if "cosmic" in desk:
        return ("universal", "COSMIC")
    if "lxqt" in desk:
        return ("x11", "LXQT")
    sess = detect_session_type()
    if sess == "x11":
        return ("x11", "X11")
    if sess == "wayland":
        return ("universal", "WAYLAND")
    return ("universal", "LINUX")


def _banner_env_tags() -> Tuple[str, str]:
    distro_tag, _, _ = detect_distro()
    if _env_profile == "universal":
        _, de_tag = detect_desktop_info()
    else:
        de_tag = ENV_PROFILES[_env_profile]["tag"]
    if distro_tag == de_tag:
        left = f"[ {distro_tag} ]"
    else:
        left = f"[ {distro_tag} // {de_tag} ]"
    if len(left) > 34:
        left = f"[ {de_tag[:28]} ]"
    sess = detect_session_type()
    if sess == "wayland":
        bot_r = "[ EVDEV // WAYLAND ]"
    elif sess == "x11" or _env_profile == "x11":
        bot_r = "[ EVDEV // X11 ]"
    else:
        bot_r = "[ EVDEV // LINUX ]"
    return (left, bot_r)


def set_terminal_title(title: str) -> None:
    global _last_title
    if not _is_tty or title == _last_title:
        return
    clean = title.replace("\x07", "").replace("\x1b", "")
    _last_title = title
    with _log_lock:
        try:
            sys.stdout.write(f"\033]2;{clean}\007")
            sys.stdout.flush()
        except OSError:
            pass


def ring_bell(enabled: bool) -> None:
    if not enabled or not _is_tty:
        return
    with _log_lock:
        try:
            sys.stdout.write("\a")
            sys.stdout.flush()
        except OSError:
            pass


def style(text: str, code: str) -> str:
    if not _use_color or not code:
        return text
    return f"{code}{text}{RESET}"


def hyperlink(label: str, url: str) -> str:
    if not _use_color:
        return url
    return f"\033]8;;{url}\033\\{UNDERLINE}{_theme_fg}{label}{RESET}\033]8;;\033\\"


def badge(status: str) -> str:
    label = status.upper()
    inner = f"{label:^9}"
    if not _use_color:
        return f"[{inner}]"
    color = STATUS_COLORS.get(label, FG_WHITE)
    return f"{DIM}[{RESET}{color}{inner}{RESET}{DIM}]{RESET}"


def log(msg: str, status: str = "INFO") -> None:
    ts = time.strftime("%H:%M:%S")
    prefix = f"{badge(status)} {style(ts, DIM)}"
    with _log_lock:
        print(f"{prefix} {msg}", flush=True)


def _render_art_row_runs(chars: Sequence[str], codes: Sequence[str]) -> str:
    if not chars:
        return ""
    if not _use_color:
        return "".join(chars)
    out: List[str] = []
    cur_code = ""
    buf: List[str] = []
    for ch, code in zip(chars, codes):
        if code != cur_code:
            if buf:
                if cur_code:
                    out.append(f"{cur_code}{''.join(buf)}{RESET}")
                else:
                    out.append("".join(buf))
                buf.clear()
            cur_code = code
        buf.append(ch)
    if buf:
        if cur_code:
            out.append(f"{cur_code}{''.join(buf)}{RESET}")
        else:
            out.append("".join(buf))
    return "".join(out)


def _banner_lines(reveal_col: Optional[int] = None, shimmer_pos: Optional[int] = None, show_sub: bool = True) -> List[str]:
    iw = BANNER_INNER_W
    pad_x = " " * BANNER_PAD_X
    vl = style("│", BANNER_FRAME_DIM)

    left_tag, bot_r_tag = _banner_env_tags()
    right_tag = f"[ v{VERSION} ]"
    top_fill = max(0, iw - 4 - len(left_tag) - len(right_tag))
    top_line = (
        f"  {style('╭──', BANNER_FRAME_ACCENT)}"
        f"{style(left_tag, DIM)}"
        f"{style('─' * top_fill, BANNER_FRAME_DIM)}"
        f"{style(right_tag, _theme_fg)}"
        f"{style('──╮', BANNER_FRAME_ACCENT)}"
    )

    blank_line = f"  {vl}{' ' * iw}{vl}"

    art_lines: List[str] = []
    for r_idx, (raw, base_code) in enumerate(zip(BANNER_ART, BANNER_GRADIENT)):
        if reveal_col is None and shimmer_pos is None:
            rendered = style(raw, base_code)
        else:
            chars: List[str] = []
            codes: List[str] = []
            for c_idx, ch in enumerate(raw):
                if reveal_col is not None:
                    front = reveal_col - r_idx * 2
                    if c_idx > front + 1:
                        chars.append(" ")
                        codes.append("")
                    elif c_idx == front + 1:
                        chars.append("░" if ch != " " else " ")
                        codes.append(BANNER_SHADOW if ch != " " else "")
                    elif c_idx == front:
                        chars.append("▓" if ch != " " else " ")
                        codes.append(BANNER_FLASH if ch != " " else "")
                    elif c_idx >= front - 2:
                        chars.append(ch)
                        codes.append(BANNER_GLOW if ch != " " else "")
                    else:
                        chars.append(ch)
                        codes.append(base_code if ch != " " else "")
                else:
                    assert shimmer_pos is not None
                    dist = abs((c_idx + r_idx * 3) - shimmer_pos)
                    chars.append(ch)
                    if ch == " ":
                        codes.append("")
                    elif dist <= 1:
                        codes.append(BANNER_FLASH)
                    elif dist <= 3:
                        codes.append(BANNER_GLOW)
                    else:
                        codes.append(base_code)
            rendered = _render_art_row_runs(chars, codes)
        art_lines.append(f"  {vl}{pad_x}{rendered}{pad_x}{vl}")

    div_mid = " · · · "
    div_l = (iw - len(div_mid)) // 2
    div_r = iw - len(div_mid) - div_l
    div_line = (
        f"  {style('├' + '─' * div_l, BANNER_FRAME_DIM)}"
        f"{style(div_mid, BANNER_FRAME_ACCENT)}"
        f"{style('─' * div_r + '┤', BANNER_FRAME_DIM)}"
    )

    if show_sub:
        plain_sub = f"by {AUTHOR_NAME if _use_color else AUTHOR_URL}  ·  CS:GO Legacy"
        pl = max(0, (iw - len(plain_sub)) // 2)
        pr = max(0, iw - len(plain_sub) - pl)
        rendered_sub = (
            f"{style('by ', DIM)}{hyperlink(AUTHOR_NAME, AUTHOR_URL)}"
            f"{style('  ·  CS:GO Legacy', DIM)}"
        )
        sub_line = f"  {vl}{' ' * pl}{rendered_sub}{' ' * pr}{vl}"
    else:
        sub_line = blank_line

    bot_l_tag = "[ AUTO-RECOVERY ]"
    bot_fill = max(0, iw - 4 - len(bot_l_tag) - len(bot_r_tag))
    bot_line = (
        f"  {style('╰──', BANNER_FRAME_ACCENT)}"
        f"{style(bot_l_tag, DIM)}"
        f"{style('─' * bot_fill, BANNER_FRAME_DIM)}"
        f"{style(bot_r_tag, DIM)}"
        f"{style('──╯', BANNER_FRAME_ACCENT)}"
    )

    return [top_line, blank_line, *art_lines, blank_line, div_line, sub_line, bot_line]


def print_banner() -> None:
    lines = _banner_lines()
    with _log_lock:
        print()
        for line in lines:
            print(line)
        print()


def animate_banner(force: bool = False) -> None:
    can_anim = force or (_is_tty and os.environ.get("NO_COLOR") is None)
    if not can_anim:
        print_banner()
        return

    art_w = len(BANNER_ART[0])
    max_front = art_w + (len(BANNER_ART) - 1) * 2 + 2
    first = True
    line_count = 0

    def _draw(lines: Sequence[str]) -> None:
        nonlocal first, line_count
        line_count = len(lines)
        prefix = "\n" if first else f"\033[{line_count}A"
        first = False
        sys.stdout.write(prefix + "\n".join(lines) + "\n")
        sys.stdout.flush()

    with _log_lock:
        try:
            sys.stdout.write("\033[?25l")
            sys.stdout.flush()

            steps = list(range(0, max_front + 1, 6))
            if steps[-1] != max_front:
                steps.append(max_front)
            for col in steps:
                _draw(_banner_lines(reveal_col=col, show_sub=col >= max_front - 8))
                time.sleep(0.022)

            if _use_color:
                shimmer_end = art_w + len(BANNER_ART) * 3 + 4
                for pos in range(-2, shimmer_end + 1, 9):
                    _draw(_banner_lines(shimmer_pos=pos, show_sub=True))
                    time.sleep(0.028)

            _draw(_banner_lines(show_sub=True))

            bar_w = 24
            frame_idx = 0
            for pct, label in BOOT_STAGES:
                filled = int(round(bar_w * pct / 100.0))
                bar = style("━" * filled, _theme_fg) + style("─" * (bar_w - filled), BANNER_FRAME_DIM)
                spin = style(SPINNER_FRAMES[frame_idx % len(SPINNER_FRAMES)], _theme_fg)
                frame_idx += 1
                pct_str = style(f"{pct:3d}%", BOLD)
                sys.stdout.write(f"\r\033[2K  {spin} {bar} {pct_str}  {style(label, DIM)}")
                sys.stdout.flush()
                time.sleep(0.055)

            sys.stdout.write("\r\033[2K\n")
            sys.stdout.flush()
        except KeyboardInterrupt:
            sys.stdout.write("\033[0m\033[?25h\n")
            sys.stdout.flush()
            raise
        finally:
            sys.stdout.write(f"{RESET}\033[?25h")
            sys.stdout.flush()


def print_session_box(rows: Sequence[Tuple[str, str]], title: str = "") -> None:
    label_w = max(10, max((len(lbl) for lbl, _ in rows), default=10))
    content_max = max((label_w + 1 + len(strip_ansi(v)) for _, v in rows), default=0)
    title_min = (len(title) + 12) if title else 0
    width = max(BANNER_WIDTH, content_max + 4, title_min)
    inner_w = width - 4
    with _log_lock:
        if title:
            tag = f"[ {title} ]"
            fill = max(0, width - 6 - len(tag))
            print(
                f"  {style('╭──', BANNER_FRAME_ACCENT)}"
                f"{style(tag, _theme_fg)}"
                f"{style('─' * fill, BANNER_FRAME_DIM)}"
                f"{style('──╮', BANNER_FRAME_ACCENT)}"
            )
        else:
            print(f"  {style('╭' + '─' * (width - 2) + '╮', BANNER_FRAME_DIM)}")
        for label, value in rows:
            lbl = f"{label:<{label_w}}"
            line_plain = f"{lbl} {strip_ansi(value)}"
            pad = max(0, inner_w - len(line_plain))
            print(f"  {style('│', BANNER_FRAME_DIM)} {style(lbl, BOLD)} {value}{' ' * pad} {style('│', BANNER_FRAME_DIM)}")
        print(
            f"  {style('╰──', BANNER_FRAME_ACCENT)}"
            f"{style('─' * (width - 6), BANNER_FRAME_DIM)}"
            f"{style('──╯', BANNER_FRAME_ACCENT)}"
        )


def print_launch_options() -> None:
    _, distro_name, family = detect_distro()
    pkgs = DISTRO_PKGS.get(family, DISTRO_PKGS["generic"])
    meta = ENV_PROFILES.get(_env_profile, ENV_PROFILES["universal"])
    log(f"Настройка прав без sudo ({distro_name} / {meta['label']}):", "INFO")
    print(f"  {pkgs['evdev']}")
    print('  sudo usermod -aG input "$USER"')
    print("  echo 'uinput' | sudo tee /etc/modules-load.d/uinput.conf")
    print(
        '  echo \'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"\''
        " | sudo tee /etc/udev/rules.d/99-uinput-input.rules"
    )
    print("  sudo modprobe uinput && sudo udevadm control --reload-rules && sudo udevadm trigger /dev/uinput")
    print("  После этого выйди из сессии и зайди заново (или перезагрузи ПК).")
    print()
    log("Точный live-FPS в Steam (Proton/DXVK или -vulkan):", "INFO")
    print(f"  {pkgs['mesa']}")
    print(
        "  VK_INSTANCE_LAYERS=VK_LAYER_MESA_overlay "
        "VK_LAYER_MESA_OVERLAY_CONFIG=fps=1,frame_timing=0,device=0,format=0,no_display=1,"
        "fps_sampling_period=100,output_file=$HOME/.cache/csgo_fps.txt %command%"
    )
    print("  Не совмещай с MANGOHUD=1 одновременно. Для видимого счётчика: no_display=0.")
    print()
    log("Точный live-FPS в Steam (OpenGL / PROTON_USE_WINED3D=1):", "INFO")
    print("  mkdir -p ~/.cache/csgo_hud")
    print("  GALLIUM_HUD=fps GALLIUM_HUD_PERIOD=0.15 GALLIUM_HUD_DUMP_DIR=$HOME/.cache/csgo_hud %command%")
    print()
    log(f"Автопауза по фокусу окна (--focus-check, опционально) — {meta['label']}:", "INFO")
    if _env_profile == "kde":
        print(f"  Wayland: {pkgs['kde_focus']}   |   X11: {pkgs['x11_focus']}")
    elif _env_profile == "gnome":
        print(f"  Wayland: GNOME ограничивает чтение активного окна без расширений — используй F8.")
        print(f"  X11: {pkgs['x11_focus']}")
    elif _env_profile == "wlroots":
        print("  Wayland: используются встроенные hyprctl / swaymsg / niri (ничего ставить не нужно).")
        print("  Для уведомлений нужен демон (dunst, mako или swaync) и notify-send.")
    elif _env_profile == "x11":
        print(f"  X11: {pkgs['x11_focus']}")
    else:
        print(f"  KDE Wayland: {pkgs['kde_focus']}")
        print("  Hyprland / Sway / Niri: hyprctl / swaymsg / niri (встроены)")
        print("  GNOME Wayland: используйте ручную паузу F8")
        print(f"  X11 (XFCE/i3/Cinnamon/MATE): {pkgs['x11_focus']}")
    print()
    log(f"Уведомления ({meta['notify_hint']}):", "INFO")
    print(f"  {pkgs['notify']}")


init_colors(
    force_on="--color" in sys.argv,
    force_off="--no-color" in sys.argv,
)
apply_theme(_peek_argv_value("--theme") or DEFAULT_THEME)
apply_env(_peek_argv_value("--env") or ENV_PROFILE)

try:
    from evdev import InputDevice, UInput, ecodes, list_devices
    from evdev.uinput import UInputError
except ImportError:
    if "--version" in sys.argv:
        print(f"CS-GO AS {VERSION} [{_env_profile}] ({AUTHOR_URL})")
        sys.exit(0)
    if "--print-launch-options" in sys.argv:
        if "--no-banner" not in sys.argv:
            print_banner()
        print_launch_options()
        sys.exit(0)
    if "--no-banner" not in sys.argv:
        print_banner()
    _, _d_name, _d_fam = detect_distro()
    _ev_cmd = DISTRO_PKGS.get(_d_fam, DISTRO_PKGS["generic"])["evdev"]
    log("Не найден модуль python-evdev.", "FAIL")
    log(f"Установи ({_d_name}): {style(_ev_cmd, FG_CYAN)}", "INFO")
    log(f"Все команды настройки: {style('python3 autostop_csgo.py --print-launch-options', FG_CYAN)}", "INFO")
    sys.exit(1)

KEY_W = ecodes.KEY_W
KEY_A = ecodes.KEY_A
KEY_S = ecodes.KEY_S
KEY_D = ecodes.KEY_D
KEY_LEFTSHIFT = ecodes.KEY_LEFTSHIFT
KEY_RIGHTSHIFT = ecodes.KEY_RIGHTSHIFT
KEY_LEFTCTRL = ecodes.KEY_LEFTCTRL
KEY_RIGHTCTRL = ecodes.KEY_RIGHTCTRL
KEY_LEFTALT = ecodes.KEY_LEFTALT
KEY_RIGHTALT = ecodes.KEY_RIGHTALT
KEY_LEFTMETA = ecodes.KEY_LEFTMETA
KEY_RIGHTMETA = ecodes.KEY_RIGHTMETA
KEY_SPACE = ecodes.KEY_SPACE
KEY_Y = ecodes.KEY_Y
KEY_U = ecodes.KEY_U
KEY_GRAVE = ecodes.KEY_GRAVE
KEY_ENTER = ecodes.KEY_ENTER
KEY_KPENTER = getattr(ecodes, "KEY_KPENTER", 96)
KEY_ESC = ecodes.KEY_ESC

MOVEMENT_CODES = (KEY_W, KEY_A, KEY_S, KEY_D)
CODE_LABEL = {KEY_W: "W", KEY_A: "A", KEY_S: "S", KEY_D: "D"}
OPPOSITE_CODE = {KEY_A: KEY_D, KEY_D: KEY_A, KEY_W: KEY_S, KEY_S: KEY_W}
AXIS_OF_CODE = {KEY_A: "h", KEY_D: "h", KEY_W: "v", KEY_S: "v"}
PERP_CODES = {
    KEY_A: (KEY_W, KEY_S),
    KEY_D: (KEY_W, KEY_S),
    KEY_W: (KEY_A, KEY_D),
    KEY_S: (KEY_A, KEY_D),
}

SHIFT_CODES = (KEY_LEFTSHIFT, KEY_RIGHTSHIFT)
CTRL_CODES = (KEY_LEFTCTRL, KEY_RIGHTCTRL)
SUPPRESS_MOD_CODES = (KEY_LEFTALT, KEY_RIGHTALT, KEY_LEFTMETA, KEY_RIGHTMETA)
CHAT_OPEN_CODES = (KEY_Y, KEY_U)

STANDARD_KBD_KEYS = sorted(
    set(range(1, 89))
    | {
        ecodes.KEY_RIGHTCTRL,
        ecodes.KEY_RIGHTALT,
        ecodes.KEY_HOME,
        ecodes.KEY_UP,
        ecodes.KEY_PAGEUP,
        ecodes.KEY_LEFT,
        ecodes.KEY_RIGHT,
        ecodes.KEY_END,
        ecodes.KEY_DOWN,
        ecodes.KEY_PAGEDOWN,
        ecodes.KEY_INSERT,
        ecodes.KEY_DELETE,
        ecodes.KEY_LEFTMETA,
        ecodes.KEY_RIGHTMETA,
    }
)

STANDARD_MOUSE_BUTTONS = [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE]
STANDARD_MOUSE_REL = [ecodes.REL_X, ecodes.REL_Y]

ALPHA_CODES = [getattr(ecodes, f"KEY_{ch}") for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
CORE_KBD_CODES = [
    ecodes.KEY_ESC,
    ecodes.KEY_SPACE,
    ecodes.KEY_ENTER,
    ecodes.KEY_BACKSPACE,
    ecodes.KEY_TAB,
    ecodes.KEY_LEFTSHIFT,
    ecodes.KEY_LEFTCTRL,
]


def resolve_real_user() -> Tuple[str, int, int, str]:
    sudo_user = os.environ.get("SUDO_USER")
    if os.getuid() == 0 and sudo_user:
        try:
            pw = pwd.getpwnam(sudo_user)
            return pw.pw_name, pw.pw_uid, pw.pw_gid, pw.pw_dir
        except KeyError:
            pass
    try:
        pw = pwd.getpwuid(os.getuid())
        return pw.pw_name, pw.pw_uid, pw.pw_gid, pw.pw_dir
    except KeyError:
        return os.environ.get("USER", "?"), os.getuid(), os.getgid(), os.path.expanduser("~")


def get_active_groups() -> List[str]:
    names: List[str] = []
    seen: Set[int] = set()
    for gid in (os.getgid(), *os.getgroups()):
        if gid in seen:
            continue
        seen.add(gid)
        try:
            names.append(grp.getgrgid(gid).gr_name)
        except KeyError:
            names.append(str(gid))
    return names


def get_configured_groups(username: str) -> List[str]:
    names: List[str] = []
    try:
        pw = pwd.getpwnam(username)
        try:
            names.append(grp.getgrgid(pw.pw_gid).gr_name)
        except KeyError:
            pass
        for g in grp.getgrall():
            if username in g.gr_mem and g.gr_name not in names:
                names.append(g.gr_name)
    except KeyError:
        pass
    return names


def parse_keycode(name: Optional[str]) -> Optional[int]:
    if not name:
        return None
    cleaned = name.strip().upper()
    if cleaned in ("NONE", "OFF", "DISABLED", "-"):
        return None
    if not cleaned.startswith("KEY_"):
        cleaned = f"KEY_{cleaned}"
    code = getattr(ecodes, cleaned, None)
    if not isinstance(code, int):
        raise ValueError(f"Неизвестная клавиша evdev: {name!r}")
    return code


def expand_real_path(path: str) -> str:
    home = resolve_real_user()[3]
    if path == "~":
        return home
    if path.startswith("~/"):
        return os.path.join(home, path[2:])
    return os.path.expanduser(path)


def default_fps_candidates() -> List[str]:
    home = resolve_real_user()[3]
    return [
        os.path.join(home, ".cache", "csgo_fps.txt"),
        "/tmp/csgo_fps.txt",
        os.path.join(home, ".cache", "csgo_hud", "fps"),
        os.path.join(home, ".cache", "csgo_hud", "frametime"),
        os.path.join(home, ".cache", "csgo_hud", "frametime_(ms)"),
    ]


def clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def percentile(sorted_vals: Sequence[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = clamp(p, 0.0, 1.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def format_fps_colored(fps: float) -> str:
    txt = f"{fps:.1f}"
    if fps >= 52.0:
        return style(txt, FG_GREEN)
    if fps >= 36.0:
        return style(txt, FG_YELLOW)
    return style(txt, FG_RED)


def format_pct_colored(pct: float) -> str:
    txt = f"{pct:.0f}%"
    if pct >= 75.0:
        return style(txt, FG_GREEN)
    if pct >= 50.0:
        return style(txt, FG_YELLOW)
    return style(txt, FG_RED)


def get_config_path() -> str:
    _, _, _, real_home = resolve_real_user()
    if os.geteuid() != 0:
        xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if xdg:
            return os.path.join(os.path.expanduser(xdg), CONFIG_DIR_NAME, CONFIG_FILE_NAME)
    return os.path.join(real_home, ".config", CONFIG_DIR_NAME, CONFIG_FILE_NAME)


def _chown_if_root(path: str, uid: int, gid: int) -> None:
    if os.geteuid() == 0 and uid != 0:
        try:
            os.chown(path, uid, gid)
        except OSError:
            pass


def _validate_config(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    int_bounds = {
        "time": (15, 250),
        "min_time": (10, 250),
        "max_time": (10, 250),
    }
    for key, (lo, hi) in int_bounds.items():
        val = raw.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and lo <= val <= hi:
            out[key] = val

    float_bounds = {
        "fps": (10.0, 1000.0),
        "fps_min": (10.0, 1000.0),
        "fps_floor": (5.0, 1000.0),
        "jitter": (0.0, 100.0),
    }
    for key, (lo, hi) in float_bounds.items():
        val = raw.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and lo <= val <= hi:
            out[key] = float(val)

    if raw.get("fps_mode") in ("auto", "telemetry", "load", "fixed"):
        out["fps_mode"] = raw["fps_mode"]

    if raw.get("theme") in THEMES:
        out["theme"] = raw["theme"]

    if "fps_preset" in raw:
        pv = raw["fps_preset"]
        if pv is None:
            out["fps_preset"] = None
        elif isinstance(pv, (int, float)) and not isinstance(pv, bool) and float(pv) in (60.0, 45.0, 30.0):
            out["fps_preset"] = float(pv)

    for key in ("fps_file", "device", "mouse"):
        if key in raw:
            val = raw[key]
            if val is None or (isinstance(val, str) and len(val) <= 512):
                out[key] = val

    bool_keys = (
        "all_keyboards",
        "no_velocity",
        "no_adaptive",
        "no_double_tap",
        "no_frame_snap",
        "no_stance_scale",
        "no_shoot_autostop",
        "no_shoot_repeat",
        "focus_check",
        "no_focus_check",
        "chat_guard",
        "no_chat_guard",
        "no_air_guard",
        "no_notify",
        "no_anim",
        "sound",
    )
    for key in bool_keys:
        if key in raw and isinstance(raw[key], bool):
            out[key] = raw[key]

    return out


def load_config(announce: bool = False) -> Dict[str, Any]:
    path = get_config_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError) as exc:
        log(f"Не удалось прочитать конфиг {path}: {exc} (использую значения по умолчанию)", "WARN")
        return {}
    cleaned = _validate_config(raw)
    if announce and cleaned:
        log(f"Загружен автоконфиг: {style(path, DIM)}", "CONFIG")
    return cleaned


def save_config(updates: Dict[str, Any], replace: bool = False) -> bool:
    _, uid, gid, _ = resolve_real_user()
    path = get_config_path()
    parent = os.path.dirname(path)
    merged: Dict[str, Any] = {} if replace else load_config(announce=False)
    merged.update(_validate_config(updates))
    try:
        if not os.path.isdir(parent):
            os.makedirs(parent, mode=0o755, exist_ok=True)
            _chown_if_root(parent, uid, gid)
            cfg_root = os.path.dirname(parent)
            if os.path.basename(cfg_root) == ".config":
                _chown_if_root(cfg_root, uid, gid)
        fd, tmp_path = tempfile.mkstemp(prefix=".cfg_", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")
            os.chmod(tmp_path, 0o644)
            _chown_if_root(tmp_path, uid, gid)
            os.replace(tmp_path, path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return True
    except OSError as exc:
        log(f"Не удалось сохранить конфиг {path}: {exc}", "WARN")
        return False


def reset_config() -> None:
    path = get_config_path()
    if not os.path.exists(path):
        log(f"Конфиг не найден: {path}", "INFO")
        return
    try:
        os.unlink(path)
        log(f"Автоконфиг сброшен: {path}", "OK")
    except OSError as exc:
        log(f"Не удалось удалить конфиг {path}: {exc}", "FAIL")


def print_config() -> None:
    path = get_config_path()
    if not os.path.isfile(path):
        log(f"Автоконфиг не создан ({path}) — используются значения по умолчанию.", "INFO")
        return
    cfg = load_config(announce=False)
    if not cfg:
        log(f"Автоконфиг пуст ({path}) — используются значения по умолчанию.", "INFO")
        return
    rows: List[Tuple[str, str]] = [("Файл", style(path, DIM))]
    for key in sorted(cfg.keys()):
        val = cfg[key]
        rows.append((key, style(repr(val) if isinstance(val, str) else str(val), _theme_fg)))
    print_session_box(rows, title="КОНФИГ")


class InstanceLock:
    def __init__(self) -> None:
        self._fd: Optional[int] = None
        self.path: str = self._choose_path()
        self.other_pid: Optional[int] = None

    @staticmethod
    def _choose_path() -> str:
        _, uid, _, _ = resolve_real_user()
        runtime_dir = f"/run/user/{uid}"
        if os.path.isdir(runtime_dir) and os.access(runtime_dir, os.W_OK | os.X_OK):
            return os.path.join(runtime_dir, "csgo_as.lock")
        if os.geteuid() != 0:
            xdg_rt = os.environ.get("XDG_RUNTIME_DIR", "").strip()
            if xdg_rt and os.path.isdir(xdg_rt) and os.access(xdg_rt, os.W_OK | os.X_OK):
                return os.path.join(xdg_rt, "csgo_as.lock")
        cfg_dir = os.path.dirname(get_config_path())
        try:
            os.makedirs(cfg_dir, mode=0o755, exist_ok=True)
            _, _, gid, _ = resolve_real_user()
            _chown_if_root(cfg_dir, uid, gid)
            return os.path.join(cfg_dir, ".lock")
        except OSError:
            return os.path.join(tempfile.gettempdir(), f"csgo_as_{uid}.lock")

    def acquire(self) -> bool:
        _, uid, gid, _ = resolve_real_user()
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o660)
        except OSError:
            return True
        if os.geteuid() == 0 and uid != 0:
            try:
                os.fchown(fd, uid, gid)
            except OSError:
                pass
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                raw = os.read(fd, 32).decode("ascii", errors="ignore").strip()
                if raw.isdigit():
                    self.other_pid = int(raw)
            except OSError:
                pass
            os.close(fd)
            return False
        except OSError:
            os.close(fd)
            return True
        try:
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        except OSError:
            pass
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        fd = self._fd
        self._fd = None
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass


class DesktopNotifier:
    def __init__(self, disabled: bool = False) -> None:
        self.enabled = False
        self._bin = shutil.which("notify-send") if not disabled else None
        self._env: Optional[Dict[str, str]] = None
        self._drop_user: Optional[Tuple[int, int]] = None
        self._use_replace = True
        self._failures = 0
        self._cond = threading.Condition()
        self._pending: Optional[Tuple[str, str, str, int]] = None
        self._stopped = False
        self._thread: Optional[threading.Thread] = None

        if not self._bin:
            return

        _, uid, gid, home = resolve_real_user()
        bus_path = f"/run/user/{uid}/bus"
        if os.geteuid() == 0 and uid != 0:
            if not os.path.exists(bus_path):
                return
            self._drop_user = (uid, gid)
            self._env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": home,
                "XDG_RUNTIME_DIR": f"/run/user/{uid}",
                "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus_path}",
            }
        else:
            env = dict(os.environ)
            if not env.get("DBUS_SESSION_BUS_ADDRESS"):
                if not os.path.exists(bus_path):
                    return
                env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_path}"
                env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
            self._env = env

        self.enabled = True
        self._thread = threading.Thread(target=self._worker, name="notifier", daemon=True)
        self._thread.start()

    def send(self, title: str, body: str, icon: str = "input-keyboard", timeout_ms: int = 1500) -> None:
        if not self.enabled:
            return
        with self._cond:
            if self._stopped or not self.enabled:
                return
            self._pending = (title, body, icon, timeout_ms)
            self._cond.notify()

    def _worker(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                item = self._pending
                self._pending = None

            assert item is not None and self._bin is not None
            title, body, icon, timeout_ms = item
            def _build_cmd(with_replace: bool) -> List[str]:
                base = [
                    self._bin or "notify-send",
                    "-a",
                    "CS-GO AS",
                    "-u",
                    "low",
                    "-t",
                    str(timeout_ms),
                ]
                if with_replace:
                    base.extend(["-r", str(NOTIFY_REPLACE_ID)])
                base.extend(["-h", "boolean:transient:true", "-i", icon, title, body])
                return base

            kwargs: Dict[str, Any] = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "env": self._env,
                "timeout": 0.8,
                "check": False,
            }
            if self._drop_user is not None:
                kwargs["user"] = self._drop_user[0]
                kwargs["group"] = self._drop_user[1]
            try:
                proc = subprocess.run(_build_cmd(self._use_replace), **kwargs)
                if proc.returncode != 0 and self._use_replace:
                    self._use_replace = False
                    proc = subprocess.run(_build_cmd(False), **kwargs)
                if proc.returncode == 0:
                    self._failures = 0
                else:
                    self._failures += 1
            except Exception:
                self._failures += 1
            if self._failures >= 3:
                with self._cond:
                    self.enabled = False
                    return

    def close(self) -> None:
        with self._cond:
            self._stopped = True
            self._pending = None
            self._cond.notify_all()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.5)


def _step_source_2d(
    vx: float,
    vy: float,
    ix: int,
    iy: int,
    maxspeed: float,
    dt: float,
) -> Tuple[float, float]:
    speed = math.hypot(vx, vy)
    if speed >= 0.1:
        drop = max(speed, SV_STOPSPEED) * SV_FRICTION * dt
        ns = max(0.0, speed - drop)
        if ns != speed:
            sc = ns / speed
            vx *= sc
            vy *= sc
    elif speed > 0.0:
        vx = 0.0
        vy = 0.0

    if ix != 0 or iy != 0:
        inv = 1.0 / math.hypot(ix, iy)
        wx = ix * inv
        wy = iy * inv
        add = maxspeed - (vx * wx + vy * wy)
        if add > 0.0:
            accel = min(SV_ACCEL * maxspeed * dt, add)
            vx += accel * wx
            vy += accel * wy
    return vx, vy


class VelocityEstimator:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._vx = 0.0
        self._vy = 0.0
        self._last_t = time.monotonic()
        self._phys: Dict[int, bool] = {c: False for c in MOVEMENT_CODES}
        self._virt: Dict[int, bool] = {c: False for c in MOVEMENT_CODES}
        self._walking = False
        self._crouching = False
        self._maxspeed = REF_MAXSPEED

    def _effective_maxspeed_locked(self) -> float:
        ms = self._maxspeed
        if self._crouching:
            return ms * CROUCH_SPEED_MULT
        if self._walking:
            return ms * WALK_SPEED_MULT
        return ms

    def _advance_locked(self, now: float) -> None:
        dt = now - self._last_t
        if dt <= 0.0:
            return
        self._last_t = now
        if dt > 0.6:
            dt = 0.6
        left = self._phys[KEY_A] or self._virt[KEY_A]
        right = self._phys[KEY_D] or self._virt[KEY_D]
        fwd = self._phys[KEY_W] or self._virt[KEY_W]
        back = self._phys[KEY_S] or self._virt[KEY_S]
        ix = (1 if right else 0) - (1 if left else 0)
        iy = (1 if fwd else 0) - (1 if back else 0)
        if ix == 0 and iy == 0 and self._vx == 0.0 and self._vy == 0.0:
            return
        ms = self._effective_maxspeed_locked()
        vx, vy = self._vx, self._vy
        rem = dt
        while rem > 1e-6:
            sdt = PHYS_SUBSTEP if rem > PHYS_SUBSTEP else rem
            vx, vy = _step_source_2d(vx, vy, ix, iy, ms, sdt)
            rem -= sdt
        self._vx, self._vy = vx, vy

    def reset(self, now: Optional[float] = None) -> None:
        with self._lock:
            self._vx = 0.0
            self._vy = 0.0
            self._last_t = time.monotonic() if now is None else now

    def set_stance(self, walking: bool, crouching: bool, now: Optional[float] = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            if walking == self._walking and crouching == self._crouching:
                return
            self._advance_locked(t)
            self._walking = walking
            self._crouching = crouching

    def set_physical(self, code: int, down: bool, now: Optional[float] = None) -> Tuple[float, float]:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._advance_locked(t)
            before = (self._vx, self._vy)
            if code in self._phys:
                self._phys[code] = down
            return before

    def set_virtual(self, code: int, down: bool, now: Optional[float] = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._advance_locked(t)
            if code in self._virt:
                self._virt[code] = down

    def seed_physical(self, state: Dict[int, bool], walking: bool, crouching: bool, now: Optional[float] = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._vx = 0.0
            self._vy = 0.0
            self._last_t = t
            for c in MOVEMENT_CODES:
                self._phys[c] = bool(state.get(c, False))
                self._virt[c] = False
            self._walking = walking
            self._crouching = crouching

    def snapshot(self, now: Optional[float] = None) -> Tuple[float, float, float]:
        t = time.monotonic() if now is None else now
        with self._lock:
            self._advance_locked(t)
            return self._vx, self._vy, math.hypot(self._vx, self._vy)


class ShotStats:
    def __init__(self) -> None:
        self.total = 0
        self.accurate = 0
        self.speed_sum = 0.0
        self.taps = 0
        self.bursts = 0
        self.sprays = 0
        self._lmb_down_t: Optional[float] = None
        self._recent: collections.deque[bool] = collections.deque(maxlen=25)

    def reset(self) -> None:
        self.total = 0
        self.accurate = 0
        self.speed_sum = 0.0
        self.taps = 0
        self.bursts = 0
        self.sprays = 0
        self._lmb_down_t = None
        self._recent.clear()

    def record_down(self, speed: float, now: float) -> Tuple[bool, float]:
        thresh = REF_MAXSPEED * ACC_SPEED_FRAC
        is_acc = speed <= thresh
        self.total += 1
        if is_acc:
            self.accurate += 1
        self.speed_sum += speed
        self._recent.append(is_acc)
        self._lmb_down_t = now
        return is_acc, thresh

    def record_up(self, now: float) -> None:
        if self._lmb_down_t is None:
            return
        dur_ms = max(0.0, (now - self._lmb_down_t) * 1000.0)
        self._lmb_down_t = None
        if dur_ms < TAP_MAX_MS:
            self.taps += 1
        elif dur_ms <= BURST_MAX_MS:
            self.bursts += 1
        else:
            self.sprays += 1

    def cancel_down(self) -> None:
        self._lmb_down_t = None

    def format_summary(self) -> str:
        if self.total <= 0:
            return ""
        pct = 100.0 * self.accurate / self.total
        avg_v = self.speed_sum / self.total
        rec = ""
        if len(self._recent) >= 10:
            rpct = 100.0 * sum(1 for x in self._recent if x) / len(self._recent)
            rec = f", посл.{len(self._recent)}: {format_pct_colored(rpct)}"
        parts = [
            f"в стопе: {self.accurate}/{self.total} ({format_pct_colored(pct)}{rec}) | ср. |v|: {avg_v:.0f} u/s"
        ]
        rhythm_total = self.taps + self.bursts + self.sprays
        if rhythm_total > 0:
            parts.append(f"ритм: {self.taps} тап / {self.bursts} бёрст / {self.sprays} зажим")
        return " | ".join(parts)

    def tip(self) -> Optional[str]:
        if self.total >= 10 and (self.accurate / self.total) < 0.60:
            return "Отпускай A/D на мгновение раньше клика ЛКМ или подстрой стоп клавишами F5/F6."
        return None


class FpsStats:
    def __init__(self) -> None:
        self.count = 0
        self.fps_sum = 0.0
        self.min_fps = 0.0
        self.max_fps = 0.0
        self._window: collections.deque[float] = collections.deque(maxlen=4000)
        self._recent: collections.deque[float] = collections.deque(maxlen=24)

    def reset(self) -> None:
        self.count = 0
        self.fps_sum = 0.0
        self.min_fps = 0.0
        self.max_fps = 0.0
        self._window.clear()
        self._recent.clear()

    def record(self, fps: float) -> None:
        if not math.isfinite(fps) or fps <= 0.0:
            return
        if self.count == 0:
            self.min_fps = fps
            self.max_fps = fps
        else:
            if fps < self.min_fps:
                self.min_fps = fps
            if fps > self.max_fps:
                self.max_fps = fps
        self.count += 1
        self.fps_sum += fps
        self._window.append(fps)
        self._recent.append(fps)

    @property
    def avg_fps(self) -> float:
        return (self.fps_sum / self.count) if self.count > 0 else 0.0

    def low_1pct(self) -> float:
        if not self._window:
            return 0.0
        return percentile(sorted(self._window), 0.01)

    def sparkline(self, width: int = 24, ceiling: float = 65.0) -> str:
        if not self._recent:
            return style("·" * width, DIM)
        vals = list(self._recent)[-width:]
        hi = max(ceiling, max(vals), 30.0)
        lo = min(15.0, min(vals) * 0.85)
        span = max(1.0, hi - lo)
        chars: List[str] = []
        codes: List[str] = []
        pad_n = max(0, width - len(vals))
        for _ in range(pad_n):
            chars.append("·")
            codes.append(DIM)
        for v in vals:
            idx = int(round(clamp((v - lo) / span, 0.0, 1.0) * (len(SPARK_CHARS) - 1)))
            chars.append(SPARK_CHARS[idx])
            if v >= 52.0:
                codes.append(FG_GREEN)
            elif v >= 36.0:
                codes.append(FG_YELLOW)
            else:
                codes.append(FG_RED)
        return _render_art_row_runs(chars, codes)

    def format_summary(self) -> str:
        if self.count <= 0:
            return ""
        return (
            f"ср. {format_fps_colored(self.avg_fps)} · "
            f"мин. {format_fps_colored(self.min_fps)} · "
            f"1%-low {format_fps_colored(self.low_1pct())}"
        )


@dataclass
class DeviceInfo:
    path: str
    name: str
    phys: str
    bustype: int
    wasd_count: int
    alpha_count: int
    core_count: int
    is_mouse: bool
    is_touchpad: bool
    is_ignored: bool
    kbd_score: int
    mouse_score: int
    error: Optional[str] = None
    dev: Optional[InputDevice] = None


def _close_quietly(dev: Optional[InputDevice]) -> None:
    if dev is None:
        return
    try:
        dev.close()
    except Exception:
        pass


def scan_devices(verbose: bool = False) -> List[DeviceInfo]:
    results: List[DeviceInfo] = []
    try:
        paths = sorted(list_devices())
    except OSError:
        paths = []
    if verbose:
        log(f"Найдено устройств ввода: {len(paths)}", "INFO")
        print(style("-" * 78, DIM))

    for path in paths:
        try:
            dev = InputDevice(path)
        except PermissionError:
            results.append(DeviceInfo(path, "?", "", 0, 0, 0, 0, False, False, True, -1, -1, "PermissionError"))
            if verbose:
                print(f"  {path}: {style('НЕТ ДОСТУПА (PermissionError)', FG_RED)}")
            continue
        except OSError as exc:
            results.append(DeviceInfo(path, "?", "", 0, 0, 0, 0, False, False, True, -1, -1, str(exc)))
            if verbose:
                print(f"  {path}: {style(f'ошибка открытия: {exc}', FG_RED)}")
            continue

        try:
            name = dev.name or ""
            phys = getattr(dev, "phys", "") or ""
            bustype = getattr(getattr(dev, "info", None), "bustype", 0) or 0
            lname = name.lower()
            is_ignored = any(tok in lname for tok in IGNORED_DEVICE_TOKENS)

            caps = dev.capabilities(absinfo=False)
            key_caps = set(caps.get(ecodes.EV_KEY, []) or [])
            rel_caps = set(caps.get(ecodes.EV_REL, []) or [])
            abs_caps = set(caps.get(ecodes.EV_ABS, []) or [])

            wasd = sum(1 for c in MOVEMENT_CODES if c in key_caps)
            alpha = sum(1 for c in ALPHA_CODES if c in key_caps)
            core = sum(1 for c in CORE_KBD_CODES if c in key_caps)

            has_rel_xy = ecodes.REL_X in rel_caps and ecodes.REL_Y in rel_caps
            is_touchpad = (
                "touchpad" in lname
                or "trackpad" in lname
                or ecodes.BTN_TOOL_FINGER in key_caps
                or (ecodes.ABS_MT_POSITION_X in abs_caps and not has_rel_xy)
            )
            is_mouse = ecodes.BTN_LEFT in key_caps and has_rel_xy and not is_touchpad

            kbd_score = -1000
            if not is_ignored and wasd == 4 and alpha >= 20:
                kbd_score = alpha * 3 + core * 6 + wasd * 5
                if is_mouse:
                    kbd_score -= 60
                if any(tok in lname for tok in NON_KEYBOARD_PENALTY_TOKENS):
                    kbd_score -= 45
                if "keyboard" in lname or "kbd" in lname:
                    kbd_score += 20
                if bustype in (ecodes.BUS_USB, ecodes.BUS_BLUETOOTH):
                    kbd_score += 10
                if "at translated set 2" in lname:
                    kbd_score += 2

            mouse_score = -1000
            if not is_ignored and is_mouse:
                mouse_score = 100
                if ecodes.BTN_RIGHT in key_caps:
                    mouse_score += 10
                if ecodes.REL_WHEEL in rel_caps:
                    mouse_score += 10
                if "mouse" in lname:
                    mouse_score += 15
                if "keyboard" in lname or alpha >= 20:
                    mouse_score -= 25
                if "consumer" in lname or "system control" in lname:
                    mouse_score -= 40

            info = DeviceInfo(
                path=path,
                name=name,
                phys=phys,
                bustype=bustype,
                wasd_count=wasd,
                alpha_count=alpha,
                core_count=core,
                is_mouse=is_mouse,
                is_touchpad=is_touchpad,
                is_ignored=is_ignored,
                kbd_score=kbd_score,
                mouse_score=mouse_score,
                dev=dev,
            )
            results.append(info)

            if verbose:
                tags: List[str] = []
                if kbd_score > 0:
                    tags.append(style(f"КЛАВИАТУРА({kbd_score})", FG_GREEN))
                if is_mouse and not is_ignored:
                    tags.append(style(f"МЫШЬ({mouse_score})", FG_CYAN))
                if is_touchpad:
                    tags.append(style("ТАЧПАД", DIM))
                if is_ignored:
                    tags.append(style("ПРОПУСК", DIM))
                print(f"  {path}: {name}  {style(f'[WASD:{wasd}/4 A-Z:{alpha}/26]', DIM)} {' '.join(tags)}")
        except OSError as exc:
            _close_quietly(dev)
            results.append(DeviceInfo(path, "?", "", 0, 0, 0, 0, False, False, True, -1, -1, str(exc)))
            if verbose:
                print(f"  {path}: {style(f'ошибка чтения возможностей: {exc}', FG_RED)}")

    if verbose:
        print(style("-" * 78, DIM))
    return results


def find_keyboards(forced_path: Optional[str] = None, all_keyboards: bool = False) -> List[InputDevice]:
    if forced_path:
        try:
            dev = InputDevice(forced_path)
            log(f"Клавиатура задана вручную: {dev.name} ({forced_path})", "OK")
            return [dev]
        except PermissionError:
            log(f"Нет доступа к {forced_path}. Проверь группу input или запусти с sudo.", "FAIL")
            return []
        except OSError as exc:
            log(f"Не удалось открыть {forced_path}: {exc}", "FAIL")
            return []

    results = scan_devices(verbose=False)
    candidates = [r for r in results if r.error is None and r.dev is not None and r.kbd_score > 0]
    candidates.sort(key=lambda r: (-r.kbd_score, r.path))

    if not candidates:
        candidates = [
            r for r in results
            if r.error is None and r.dev is not None and not r.is_ignored and r.wasd_count >= 3
        ]
        candidates.sort(key=lambda r: (-r.wasd_count, -r.alpha_count, r.path))

    chosen_infos = candidates if all_keyboards else candidates[:1]
    chosen_paths = {r.path for r in chosen_infos}

    for r in results:
        if r.path not in chosen_paths:
            _close_quietly(r.dev)

    if not chosen_infos:
        return []

    for r in chosen_infos:
        log(f"Клавиатура найдена: {style(r.name, BOLD)} {style(f'({r.path})', DIM)}", "OK")
    if not all_keyboards and len(candidates) > 1:
        others = ", ".join(f"{r.name} ({r.path})" for r in candidates[1:4])
        log(f"Другие клавиатуры: {others} (--device или --all-keyboards)", "INFO")

    return [r.dev for r in chosen_infos if r.dev is not None]


def find_mouse(forced_path: Optional[str] = None) -> Optional[InputDevice]:
    if forced_path:
        try:
            dev = InputDevice(forced_path)
            log(f"Мышь задана вручную: {dev.name} ({forced_path})", "OK")
            return dev
        except (PermissionError, OSError) as exc:
            log(f"Не удалось открыть мышь {forced_path}: {exc}", "WARN")
            return None

    results = scan_devices(verbose=False)
    candidates = [r for r in results if r.error is None and r.dev is not None and r.mouse_score > 0]
    candidates.sort(key=lambda r: (-r.mouse_score, r.path))

    chosen = candidates[0] if candidates else None
    for r in results:
        if r is not chosen:
            _close_quietly(r.dev)

    if chosen is None or chosen.dev is None:
        log("Мышь не найдена — ЛКМ-автостоп, учёт выстрелов и спрей отключены", "WARN")
        return None

    log(f"Мышь найдена: {style(chosen.name, BOLD)} {style(f'({chosen.path})', DIM)}", "OK")
    return chosen.dev


def find_initial_devices(
    forced_kbd: Optional[str],
    forced_mouse: Optional[str],
    all_keyboards: bool,
) -> Tuple[List[InputDevice], Optional[InputDevice]]:
    if forced_kbd or forced_mouse:
        kbds = find_keyboards(forced_kbd, all_keyboards=all_keyboards)
        if not kbds:
            return [], None
        return kbds, find_mouse(forced_mouse)

    results = scan_devices(verbose=False)
    kbd_cands = [r for r in results if r.error is None and r.dev is not None and r.kbd_score > 0]
    kbd_cands.sort(key=lambda r: (-r.kbd_score, r.path))
    if not kbd_cands:
        kbd_cands = [
            r for r in results
            if r.error is None and r.dev is not None and not r.is_ignored and r.wasd_count >= 3
        ]
        kbd_cands.sort(key=lambda r: (-r.wasd_count, -r.alpha_count, r.path))
    chosen_kbds = kbd_cands if all_keyboards else kbd_cands[:1]

    mouse_cands = [r for r in results if r.error is None and r.dev is not None and r.mouse_score > 0]
    mouse_cands.sort(key=lambda r: (-r.mouse_score, r.path))
    chosen_mouse = mouse_cands[0] if mouse_cands else None

    keep_ids = {id(r.dev) for r in chosen_kbds if r.dev is not None}
    if chosen_mouse is not None and chosen_mouse.dev is not None:
        keep_ids.add(id(chosen_mouse.dev))

    for r in results:
        if r.dev is not None and id(r.dev) not in keep_ids:
            _close_quietly(r.dev)

    if not chosen_kbds:
        if chosen_mouse is not None:
            _close_quietly(chosen_mouse.dev)
        return [], None

    for r in chosen_kbds:
        log(f"Клавиатура найдена: {style(r.name, BOLD)} {style(f'({r.path})', DIM)}", "OK")
    if not all_keyboards and len(kbd_cands) > 1:
        others = ", ".join(f"{r.name} ({r.path})" for r in kbd_cands[1:4])
        log(f"Другие клавиатуры: {others} (--device или --all-keyboards)", "INFO")

    if chosen_mouse is None or chosen_mouse.dev is None:
        log("Мышь не найдена — ЛКМ-автостоп, учёт выстрелов и спрей отключены", "WARN")
        return [r.dev for r in chosen_kbds if r.dev is not None], None

    log(f"Мышь найдена: {style(chosen_mouse.name, BOLD)} {style(f'({chosen_mouse.path})', DIM)}", "OK")
    return [r.dev for r in chosen_kbds if r.dev is not None], chosen_mouse.dev


def _elf_bits(path: str) -> Optional[int]:
    try:
        with open(path, "rb") as f:
            hdr = f.read(5)
        if len(hdr) == 5 and hdr[:4] == b"\x7fELF":
            if hdr[4] == 2:
                return 64
            if hdr[4] == 1:
                return 32
    except OSError:
        return None
    return None


def check_mesa_overlay_installed() -> Tuple[bool, bool]:
    json_paths = (
        "/usr/share/vulkan/explicit_layer.d/VkLayer_MESA_overlay.json",
        "/usr/local/share/vulkan/explicit_layer.d/VkLayer_MESA_overlay.json",
    )
    has_json = any(os.path.exists(p) for p in json_paths)
    so_candidates = (
        "/usr/lib/libVkLayer_MESA_overlay.so",
        "/usr/lib64/libVkLayer_MESA_overlay.so",
        "/usr/lib32/libVkLayer_MESA_overlay.so",
        "/usr/lib/x86_64-linux-gnu/libVkLayer_MESA_overlay.so",
        "/usr/lib/i386-linux-gnu/libVkLayer_MESA_overlay.so",
    )
    has_64 = False
    has_32 = False
    for path in so_candidates:
        bits = _elf_bits(path)
        if bits == 64:
            has_64 = True
        elif bits == 32:
            has_32 = True
    return (has_json and has_64), has_32


def print_diagnostics() -> None:
    real_user, real_uid, _, real_home = resolve_real_user()
    active_groups = get_active_groups()
    configured_groups = get_configured_groups(real_user)
    session_type = detect_session_type()
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "неизвестно")
    _, distro_name, family = detect_distro()
    pkgs = DISTRO_PKGS.get(family, DISTRO_PKGS["generic"])
    meta = ENV_PROFILES.get(_env_profile, ENV_PROFILES["universal"])

    log(f"Диагностика системы — {distro_name} | профиль: {meta['label']}", "INFO")
    log(f"Пользователь: {real_user} (uid={real_uid}, euid={os.geteuid()}) | сессия: {desktop} / {session_type}", "INFO")
    if os.geteuid() == 0 or "input" in active_groups:
        log(f"Активные группы: {active_groups}", "OK")
    elif "input" in configured_groups:
        log("Группа 'input' есть в /etc/group, но ещё не активна — перезайди в сессию.", "WARN")
    else:
        log("Нет группы 'input': sudo usermod -aG input $USER и перезайди.", "FAIL")

    uinput_exists = os.path.exists("/dev/uinput")
    uinput_rw = os.access("/dev/uinput", os.R_OK | os.W_OK) if uinput_exists else False
    if uinput_exists and uinput_rw:
        log("/dev/uinput доступен для чтения и записи", "OK")
    elif not uinput_exists:
        log("/dev/uinput не найден — загрузи модуль: sudo modprobe uinput", "FAIL")
    else:
        log("Нет прав на /dev/uinput — настрой udev (--print-launch-options) или запусти с sudo", "FAIL")

    has_64, has_32 = check_mesa_overlay_installed()
    if has_64 and has_32:
        log("VK_LAYER_MESA_overlay установлен (64-bit и 32-bit)", "OK")
    else:
        log(
            f"VK_LAYER_MESA_overlay: 64-bit={has_64}, 32-bit={has_32} "
            f"(опционально: {pkgs['mesa']})",
            "WARN",
        )

    cfg_file = get_config_path()
    if os.path.isfile(cfg_file):
        log(f"Автоконфиг найден: {cfg_file}", "OK")
    else:
        log(f"Автоконфиг ещё не создан (создастся автоматически в {cfg_file})", "INFO")

    log(f"PSI (/proc/pressure/cpu): {os.path.exists('/proc/pressure/cpu')}", "INFO")
    log(
        f"Фокус окна: kdotool={shutil.which('kdotool') or 'нет'} | "
        f"hyprctl={shutil.which('hyprctl') or 'нет'} | swaymsg={shutil.which('swaymsg') or 'нет'} | "
        f"niri={shutil.which('niri') or 'нет'} | "
        f"xprop={shutil.which('xprop') or 'нет'} | xdotool={shutil.which('xdotool') or 'нет'}",
        "INFO",
    )
    log(f"Рекомендация для фокуса: {meta['focus_hint']}", "INFO")
    notify_bin = shutil.which("notify-send")
    notify_msg = notify_bin if notify_bin else f"нет ({pkgs['notify']})"
    log(f"Уведомления (notify-send): {notify_msg}", "INFO")
    log(f"Путь live-FPS по умолчанию: {os.path.join(real_home, '.cache', 'csgo_fps.txt')}", "INFO")
    print()

    results = scan_devices(verbose=True)
    kbds = [r for r in results if r.error is None and r.kbd_score > 0]
    mice = [r for r in results if r.error is None and r.mouse_score > 0]
    for r in results:
        _close_quietly(r.dev)

    print()
    log(f"Подходящих клавиатур: {len(kbds)}", "OK" if kbds else "FAIL")
    log(f"Подходящих мышей: {len(mice)}", "OK" if mice else "WARN")

    pid = find_game_process(DEFAULT_PROCESS_NAMES)
    if pid is not None:
        log(f"Игра уже запущена (PID: {pid})", "OK")
    else:
        log(f"Игра ({', '.join(DEFAULT_PROCESS_NAMES)}) сейчас не запущена", "INFO")


def _read_proc_stat_info(pid: int) -> Optional[Tuple[str, int]]:
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="ignore") as f:
            raw = f.read()
        rparen = raw.rfind(")")
        if rparen == -1:
            return None
        fields = raw[rparen + 2:].split()
        if len(fields) < 20:
            return None
        return fields[0], int(fields[19])
    except (OSError, ValueError):
        return None


def _basename_any(path: str) -> str:
    if not path:
        return ""
    return re.split(r"[/\\]", path)[-1].strip().lower()


def find_game_process(target_names: Sequence[str]) -> Optional[int]:
    targets = {n.strip().lower() for n in target_names if n.strip()}
    if not targets:
        return None

    self_pid = os.getpid()
    parent_pid = os.getppid()
    exact_matches: List[int] = []
    argv0_matches: List[int] = []
    fallback_matches: List[int] = []

    try:
        entries = os.listdir("/proc")
    except OSError:
        return None

    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid in (self_pid, parent_pid):
            continue

        stat_info = _read_proc_stat_info(pid)
        if stat_info is None or stat_info[0] in ("Z", "X"):
            continue

        try:
            with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="ignore") as f:
                comm = f.read().strip().lower()
        except OSError:
            continue

        if comm in targets:
            exact_matches.append(pid)
            continue

        if comm in WRAPPER_EXECUTABLES:
            continue

        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                raw_cmd = f.read()
        except OSError:
            continue

        if not raw_cmd:
            continue

        parts = [p.decode("utf-8", errors="ignore") for p in raw_cmd.split(b"\x00") if p]
        if not parts:
            continue

        exe0 = _basename_any(parts[0])
        if exe0 in targets:
            argv0_matches.append(pid)
            continue

        if exe0 in WRAPPER_EXECUTABLES:
            continue

        if any(_basename_any(arg) in targets for arg in parts[1:4]):
            fallback_matches.append(pid)

    for bucket in (exact_matches, argv0_matches, fallback_matches):
        if bucket:
            return min(bucket)
    return None


def process_alive(pid: int, expected_starttime: Optional[int] = None) -> bool:
    info = _read_proc_stat_info(pid)
    if info is None:
        return False
    state, starttime = info
    if state in ("Z", "X"):
        return False
    if expected_starttime is not None and starttime != expected_starttime:
        return False
    return True


def wait_for_game(target_names: Sequence[str]) -> Tuple[int, Optional[int]]:
    label = " / ".join(target_names)
    log(f"Жду запуска {style(label, BOLD)} ...", "WAIT")
    while True:
        try:
            pid = find_game_process(target_names)
        except OSError:
            pid = None
        if pid is not None:
            info = _read_proc_stat_info(pid)
            st = info[1] if info else None
            log(f"Игра найдена (PID: {style(str(pid), FG_GREEN)})", "OK")
            return pid, st
        time.sleep(1.0)


def _sway_find_focused(node: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(node, dict):
        return None
    if node.get("focused") is True and node.get("type") in ("con", "floating_con"):
        return node
    for key in ("nodes", "floating_nodes"):
        children = node.get(key)
        if isinstance(children, list):
            for child in children:
                found = _sway_find_focused(child)
                if found is not None:
                    return found
    return None


class FocusChecker:
    def __init__(self, mode: str = "auto", interval_sec: float = 0.8, env_profile: Optional[str] = None) -> None:
        self.mode = mode
        self.enabled = False
        self.interval_sec = interval_sec
        self._last_check = 0.0
        self._focused = True
        self._failures = 0
        self.backend: Optional[str] = None

        if mode == "off":
            return

        explicit = mode == "on"
        req_profile = (env_profile or _env_profile or "universal").lower()
        detected_profile, _ = detect_desktop_info()
        eff_profile = detected_profile if req_profile == "universal" else req_profile
        sess = detect_session_type()
        is_wayland = sess == "wayland"
        has_display = bool(os.environ.get("DISPLAY"))
        _, _, family = detect_distro()
        pkgs = DISTRO_PKGS.get(family, DISTRO_PKGS["generic"])

        def _pick_x11() -> None:
            if shutil.which("xprop"):
                self.backend = "xprop"
                self.enabled = True
            elif shutil.which("xdotool"):
                self.backend = "xdotool"
                self.enabled = True
            elif explicit:
                log(f"--focus-check: на X11 нужен xprop или xdotool ({pkgs['x11_focus']}), отключено.", "WARN")

        def _pick_wlroots(warn: bool = True) -> None:
            desk = f"{os.environ.get('XDG_CURRENT_DESKTOP', '')} {os.environ.get('DESKTOP_SESSION', '')}".lower()
            candidates: List[Tuple[bool, str]] = [
                (bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")) or "hyprland" in desk, "hyprctl"),
                (bool(os.environ.get("SWAYSOCK")) or "sway" in desk, "swaymsg"),
                (bool(os.environ.get("NIRI_SOCKET")) or "niri" in desk, "niri"),
            ]
            for active, tool in candidates:
                if active and shutil.which(tool):
                    self.backend = tool
                    self.enabled = True
                    return
            for _, tool in candidates:
                if shutil.which(tool):
                    self.backend = tool
                    self.enabled = True
                    return
            if explicit and warn:
                log("--focus-check: не найдены hyprctl / swaymsg / niri, проверка фокуса отключена.", "WARN")

        if is_wayland:
            if os.geteuid() == 0 and not explicit:
                return
            if eff_profile == "kde":
                if shutil.which("kdotool"):
                    self.backend = "kdotool"
                    self.enabled = True
                elif explicit:
                    log(f"--focus-check: на KDE Wayland нужен kdotool ({pkgs['kde_focus']}), отключено.", "WARN")
            elif eff_profile == "wlroots":
                _pick_wlroots(warn=True)
            elif eff_profile == "gnome":
                if explicit:
                    log(
                        "--focus-check: GNOME Wayland запрещает чтение активного окна без расширений — используй паузу F8.",
                        "WARN",
                    )
            else:
                if shutil.which("kdotool"):
                    self.backend = "kdotool"
                    self.enabled = True
                else:
                    _pick_wlroots(warn=False)
                if not self.enabled and explicit:
                    log("--focus-check: на этом Wayland-окружении не найден инструмент фокуса — используй F8.", "WARN")
        elif has_display or eff_profile == "x11" or explicit:
            _pick_x11()

        if self.enabled and self.backend in ("kdotool", "hyprctl", "swaymsg", "niri") and os.geteuid() == 0:
            log(f"--focus-check: под sudo {self.backend} может не достучаться до сессии композитора.", "WARN")
        elif self.enabled:
            tag = "вручную" if explicit else "авто"
            log(f"Автопауза по фокусу окна активна ({tag}, backend: {self.backend})", "OK")

    def _run_cmd(self, cmd: List[str]) -> Optional[str]:
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=0.35,
                check=False,
            )
            if proc.returncode != 0:
                return None
            return proc.stdout.strip()
        except Exception:
            return None

    def _query_backend(self) -> Optional[str]:
        if self.backend == "kdotool":
            out = self._run_cmd(["kdotool", "getactivewindow", "getwindowclassname", "getwindowname"])
            if out is None:
                out = self._run_cmd(["kdotool", "getactivewindow", "getwindowclassname"])
            return out
        if self.backend == "hyprctl":
            raw = self._run_cmd(["hyprctl", "activewindow", "-j"])
            if raw is None:
                return None
            try:
                data = json.loads(raw)
            except Exception:
                return None
            if not isinstance(data, dict):
                return ""
            return " ".join(str(data.get(k, "")) for k in ("class", "initialClass", "title", "initialTitle"))
        if self.backend == "swaymsg":
            raw = self._run_cmd(["swaymsg", "-t", "get_tree"])
            if raw is None:
                return None
            try:
                data = json.loads(raw)
            except Exception:
                return None
            focused = _sway_find_focused(data)
            if not focused:
                return ""
            wp = focused.get("window_properties")
            wp_cls = f"{wp.get('class', '')} {wp.get('instance', '')}" if isinstance(wp, dict) else ""
            return f"{focused.get('app_id', '')} {focused.get('name', '')} {wp_cls}"
        if self.backend == "niri":
            raw = self._run_cmd(["niri", "msg", "-j", "focused-window"])
            if raw is None:
                return None
            try:
                data = json.loads(raw)
            except Exception:
                return None
            if not isinstance(data, dict):
                return ""
            return f"{data.get('app_id', '')} {data.get('title', '')}"
        if self.backend == "xprop":
            root = self._run_cmd(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
            if root and "#" in root:
                wid = root.split("#", 1)[1].strip().split(",")[0].strip()
                if wid and wid != "0x0":
                    return self._run_cmd(["xprop", "-id", wid, "WM_CLASS", "WM_NAME"])
                return ""
            return root
        if self.backend == "xdotool":
            return self._run_cmd(["xdotool", "getactivewindow", "getwindowclassname"])
        return None

    def is_game_focused(self, now: float) -> bool:
        if not self.enabled or self.backend is None:
            return True
        if now - self._last_check < self.interval_sec:
            return self._focused
        self._last_check = now

        out = self._query_backend()
        if out is None:
            self._failures += 1
            if self._failures >= 4:
                log("Проверка фокуса не отвечает — отключаю, используй F8.", "WARN")
                self.enabled = False
                self._focused = True
            return self._focused

        self._failures = 0
        low = out.lower()
        self._focused = any(tok in low for tok in GAME_WINDOW_TOKENS)
        return self._focused


@dataclass(frozen=True)
class FpsSnapshot:
    source: str
    detail: str
    fps_instant: float
    fps_eff: float
    ft_eff_ms: float
    jitter_ms: float
    load_pressure: float = 0.0
    telemetry_age_s: Optional[float] = None


class FpsFileTailer:
    def __init__(self) -> None:
        self.path: Optional[str] = None
        self._inode: Optional[int] = None
        self._pos: int = 0
        self._fps_col: Optional[int] = None
        self._fps_is_frametime: bool = False
        self._ft_is_us: bool = False
        self._cols_expected: int = 0
        self._has_header: bool = False
        self._partial: str = ""
        self.last_sample_mono: float = 0.0

    def reset(self) -> None:
        self.path = None
        self._inode = None
        self._pos = 0
        self._fps_col = None
        self._fps_is_frametime = False
        self._ft_is_us = False
        self._cols_expected = 0
        self._has_header = False
        self._partial = ""

    def _parse_header(self, line: str) -> bool:
        stripped = line.strip()
        if not stripped or not any(ch.isalpha() for ch in stripped):
            return False
        headers = [h.strip().lower() for h in stripped.split(",") if h.strip()]
        if not headers:
            return False
        self._cols_expected = len(headers)
        for idx, h in enumerate(headers):
            if h == "fps" or h.startswith("fps(") or h.startswith("fps "):
                self._fps_col = idx
                self._fps_is_frametime = False
                self._has_header = True
                return True
        for idx, h in enumerate(headers):
            if "frametime" in h or "frame_timing" in h or "frame time" in h:
                self._fps_col = idx
                self._fps_is_frametime = True
                self._ft_is_us = "(us)" in h or "usec" in h
                self._has_header = True
                return True
        return False

    def _parse_line_to_fps(self, line: str, path: str) -> Optional[float]:
        stripped = line.strip()
        if not stripped:
            return None
        if not self._has_header and self._parse_header(stripped):
            return None
        if any(ch.isalpha() for ch in stripped) and "," not in stripped:
            m = re.search(r"fps\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)", stripped, re.IGNORECASE)
            if not m:
                return None
            val = float(m.group(1))
            return val if 5.0 <= val <= 1000.0 else None

        parts = [p.strip() for p in stripped.split(",")]
        while parts and parts[0] == "":
            parts.pop(0)
        while parts and parts[-1] == "":
            parts.pop()
        if not parts:
            return None

        raw_val: Optional[float] = None
        if self._fps_col is not None:
            idx = self._fps_col
            if len(parts) > self._cols_expected > 0:
                idx = len(parts) - 1 - (self._cols_expected - 1 - self._fps_col)
            if 0 <= idx < len(parts):
                try:
                    raw_val = float(parts[idx])
                except ValueError:
                    return None
        else:
            for tok in re.split(r"[\s,]+", stripped):
                try:
                    raw_val = float(tok)
                    break
                except ValueError:
                    continue

        if raw_val is None or not math.isfinite(raw_val) or raw_val <= 0.0:
            return None

        is_ft = self._fps_is_frametime or (
            not self._has_header and "frametime" in os.path.basename(path).lower()
        )
        if is_ft:
            ms = raw_val / 1000.0 if (self._ft_is_us or raw_val > 500.0) else raw_val
            if ms <= 0.0:
                return None
            fps = 1000.0 / ms
        else:
            fps = raw_val

        return fps if 5.0 <= fps <= 1000.0 else None

    def _open_and_init(self, path: str, st: os.stat_result) -> None:
        self.reset()
        self.path = path
        self._inode = st.st_ino
        try:
            with open(path, "rb") as f:
                raw_first = f.readline(512)
                first_line = raw_first.decode("utf-8", errors="ignore")
                self._parse_header(first_line)
                if st.st_size > 2048:
                    f.seek(st.st_size - 2048)
                    f.readline()
                    self._pos = f.tell()
                else:
                    self._pos = len(raw_first) if self._has_header else 0
        except OSError:
            self.reset()

    def poll(self, candidates: Sequence[str], now_mono: float, now_wall: float) -> List[float]:
        chosen_path: Optional[str] = None
        chosen_st: Optional[os.stat_result] = None

        if self.path:
            try:
                st = os.stat(self.path)
                if now_wall - st.st_mtime <= TELEMETRY_STALE_SEC:
                    chosen_path, chosen_st = self.path, st
            except OSError:
                self.reset()

        if chosen_path is None:
            best_mtime = -1.0
            for cand in candidates:
                try:
                    st = os.stat(cand)
                except OSError:
                    continue
                if now_wall - st.st_mtime <= TELEMETRY_STALE_SEC and st.st_mtime > best_mtime:
                    best_mtime = st.st_mtime
                    chosen_path, chosen_st = cand, st

        if chosen_path is None or chosen_st is None:
            return []

        if chosen_path != self.path or chosen_st.st_ino != self._inode or chosen_st.st_size < self._pos:
            self._open_and_init(chosen_path, chosen_st)
            if self.path is None:
                return []

        samples: List[float] = []
        try:
            with open(self.path, "rb") as f:
                f.seek(self._pos)
                chunk = f.read(65536)
                self._pos = f.tell()
        except OSError:
            return []

        if not chunk:
            return []

        text = self._partial + chunk.decode("utf-8", errors="ignore")
        lines = text.splitlines(keepends=True)
        self._partial = ""
        for ln in lines:
            if not ln.endswith(("\n", "\r")):
                self._partial = ln
                continue
            fps = self._parse_line_to_fps(ln, self.path)
            if fps is not None:
                samples.append(fps)

        if samples:
            self.last_sample_mono = now_mono
        return samples


class SystemLoadEstimator:
    def __init__(self) -> None:
        self.pid: Optional[int] = None
        self._prev_mono: float = 0.0
        self._prev_cpu: Optional[Tuple[int, int]] = None
        self._prev_psi_us: Optional[int] = None
        self._prev_sched_delay_ns: Optional[int] = None
        self._prev_proc_ticks: Optional[int] = None
        self._clk_tck: float = float(os.sysconf(os.sysconf_names["SC_CLK_TCK"]))
        self._gpu_paths: List[str] = self._discover_gpu_busy_paths()

    @staticmethod
    def _discover_gpu_busy_paths() -> List[str]:
        paths: List[str] = []
        drm_dir = "/sys/class/drm"
        try:
            for entry in sorted(os.listdir(drm_dir)):
                if not re.fullmatch(r"card\d+", entry):
                    continue
                p = os.path.join(drm_dir, entry, "device", "gpu_busy_percent")
                if os.path.isfile(p):
                    paths.append(p)
        except OSError:
            pass
        return paths

    def reset(self, pid: Optional[int]) -> None:
        self.pid = pid
        self._prev_mono = 0.0
        self._prev_cpu = None
        self._prev_psi_us = None
        self._prev_sched_delay_ns = None
        self._prev_proc_ticks = None

    @staticmethod
    def _read_total_cpu() -> Optional[Tuple[int, int]]:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as f:
                parts = f.readline().split()
            if len(parts) < 5 or parts[0] != "cpu":
                return None
            vals = [int(x) for x in parts[1:]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            return idle, sum(vals)
        except (OSError, ValueError):
            return None

    @staticmethod
    def _read_psi_cpu_us() -> Optional[int]:
        try:
            with open("/proc/pressure/cpu", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("some "):
                        m = re.search(r"total=(\d+)", line)
                        if m:
                            return int(m.group(1))
        except (OSError, ValueError):
            return None
        return None

    def _read_sched_delay_ns(self) -> Optional[int]:
        if self.pid is None:
            return None
        try:
            with open(f"/proc/{self.pid}/schedstat", "r", encoding="utf-8") as f:
                parts = f.read().split()
            if len(parts) >= 2:
                return int(parts[1])
        except (OSError, ValueError):
            return None
        return None

    def _read_proc_cpu_ticks(self) -> Optional[int]:
        if self.pid is None:
            return None
        try:
            with open(f"/proc/{self.pid}/stat", "r", encoding="utf-8") as f:
                raw = f.read()
            rparen = raw.rfind(")")
            if rparen == -1:
                return None
            fields = raw[rparen + 2:].split()
            if len(fields) < 13:
                return None
            return int(fields[11]) + int(fields[12])
        except (OSError, ValueError):
            return None

    def _read_gpu_busy(self) -> Optional[float]:
        best: Optional[float] = None
        for p in self._gpu_paths:
            try:
                with open(p, "r", encoding="utf-8") as f:
                    val = float(f.read().strip())
                if 0.0 <= val <= 100.0:
                    best = val if best is None else max(best, val)
            except (OSError, ValueError):
                continue
        return best

    def sample(self, now_mono: float, sleep_drift_ms: float = 0.0) -> Tuple[float, float]:
        dt = now_mono - self._prev_mono if self._prev_mono > 0 else 0.0
        self._prev_mono = now_mono

        cpu_now = self._read_total_cpu()
        psi_now = self._read_psi_cpu_us()
        sched_now = self._read_sched_delay_ns()
        proc_now = self._read_proc_cpu_ticks()
        gpu_busy = self._read_gpu_busy()

        signals: List[float] = []

        if dt >= 0.05:
            if cpu_now and self._prev_cpu:
                d_idle = max(0, cpu_now[0] - self._prev_cpu[0])
                d_tot = max(1, cpu_now[1] - self._prev_cpu[1])
                busy = 1.0 - (d_idle / d_tot)
                signals.append(clamp((busy - 0.65) / 0.33, 0.0, 1.0))

            if psi_now is not None and self._prev_psi_us is not None:
                stall_ratio = max(0, psi_now - self._prev_psi_us) / (dt * 1_000_000.0)
                signals.append(clamp(stall_ratio / 0.12, 0.0, 1.0))

            if sched_now is not None and self._prev_sched_delay_ns is not None:
                delay_ratio = max(0, sched_now - self._prev_sched_delay_ns) / (dt * 1_000_000_000.0)
                if delay_ratio > 0.0:
                    signals.append(clamp(delay_ratio / 0.15, 0.0, 1.0))

            if proc_now is not None and self._prev_proc_ticks is not None:
                proc_cores = max(0, proc_now - self._prev_proc_ticks) / (self._clk_tck * dt)
                signals.append(clamp((proc_cores - 1.1) / 1.5, 0.0, 0.65))

        if gpu_busy is not None:
            signals.append(clamp((gpu_busy - 84.0) / 15.0, 0.0, 1.0))

        self._prev_cpu = cpu_now
        self._prev_psi_us = psi_now
        self._prev_sched_delay_ns = sched_now
        self._prev_proc_ticks = proc_now

        drift_pressure = clamp((sleep_drift_ms - 4.0) / 20.0, 0.0, 1.0)
        if drift_pressure > 0.0:
            signals.append(drift_pressure)

        if not signals:
            return 0.0, 0.0

        peak = max(signals)
        avg = sum(signals) / len(signals)
        pressure = clamp(0.65 * peak + 0.35 * avg, 0.0, 1.0)
        extra_jitter = pressure * 7.5 + clamp(sleep_drift_ms - 2.0, 0.0, 12.0) * 0.6
        return pressure, extra_jitter


class FpsTracker:
    PRESETS: Tuple[Optional[float], ...] = (None, 60.0, 45.0, 30.0)

    def __init__(
        self,
        mode: str = "auto",
        nominal_fps: float = DEFAULT_FPS,
        fps_min: float = DEFAULT_FPS_MIN,
        fps_floor: float = DEFAULT_FPS_FLOOR,
        base_jitter_ms: float = DEFAULT_JITTER_MS,
        fps_file: Optional[str] = None,
    ) -> None:
        self.mode = mode
        self.nominal_fps = max(10.0, float(nominal_fps))
        self.fps_min = clamp(float(fps_min), 10.0, self.nominal_fps)
        self.fps_floor = clamp(float(fps_floor), 10.0, self.fps_min)
        self.base_jitter_ms = max(0.0, float(base_jitter_ms))
        self.explicit_file = expand_real_path(fps_file) if fps_file else None
        self.candidates = [self.explicit_file] if self.explicit_file else default_fps_candidates()

        self._tailer = FpsFileTailer()
        self._load = SystemLoadEstimator()
        self._ft_history: collections.deque[float] = collections.deque(maxlen=25)
        self._ft_ewma = 1000.0 / self.nominal_fps
        self._preset_idx = 0

        self._lock = threading.Lock()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_announced_source: Optional[str] = None
        self._last_load_sample = 0.0

        self._snapshot = FpsSnapshot(
            source="fixed" if mode == "fixed" else "load",
            detail="init",
            fps_instant=self.nominal_fps,
            fps_eff=self.nominal_fps,
            ft_eff_ms=1000.0 / self.nominal_fps,
            jitter_ms=self.base_jitter_ms,
        )

    def start(self, pid: Optional[int]) -> None:
        self.stop()
        with self._lock:
            self._stop_ev.clear()
            self._tailer.reset()
            self._load.reset(pid)
            self._ft_history.clear()
            self._ft_ewma = 1000.0 / self.nominal_fps
            self._last_announced_source = None
            self._last_load_sample = 0.0
        self._thread = threading.Thread(target=self._loop, name="fps-tracker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_ev.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def preset_value(self) -> Optional[float]:
        with self._lock:
            return self.PRESETS[self._preset_idx]

    def set_preset_value(self, val: Optional[float]) -> None:
        with self._lock:
            if val is None or val not in self.PRESETS:
                self._preset_idx = 0
                self._last_announced_source = None
                return
            self._preset_idx = self.PRESETS.index(val)
            ft = 1000.0 / val
            self._ft_ewma = ft
            self._ft_history.clear()
            self._snapshot = FpsSnapshot(
                source="preset",
                detail=f"{val:.0f}fps",
                fps_instant=val,
                fps_eff=val,
                ft_eff_ms=ft,
                jitter_ms=self.base_jitter_ms,
            )

    def cycle_preset(self) -> str:
        with self._lock:
            self._preset_idx = (self._preset_idx + 1) % len(self.PRESETS)
            val = self.PRESETS[self._preset_idx]
            if val is None:
                self._last_announced_source = None
                return f"AUTO ({self.mode})"
            ft = 1000.0 / val
            self._ft_ewma = ft
            self._ft_history.clear()
            self._snapshot = FpsSnapshot(
                source="preset",
                detail=f"{val:.0f}fps",
                fps_instant=val,
                fps_eff=val,
                ft_eff_ms=ft,
                jitter_ms=self.base_jitter_ms,
            )
            return f"ПРЕСЕТ {val:.0f} FPS"

    def snapshot(self) -> FpsSnapshot:
        with self._lock:
            return self._snapshot

    def _update_ewma(self, ft_ms: float) -> float:
        alpha = 0.55 if ft_ms > self._ft_ewma else 0.14
        self._ft_ewma = alpha * ft_ms + (1.0 - alpha) * self._ft_ewma
        return self._ft_ewma

    def _announce_if_changed(self, key: str, msg: str, status: str) -> None:
        if key != self._last_announced_source:
            self._last_announced_source = key
            log(msg, status)

    def _loop(self) -> None:
        tick = 0.10
        expected = time.monotonic() + tick
        while not self._stop_ev.is_set():
            now_mono = time.monotonic()
            now_wall = time.time()
            sleep_drift_ms = max(0.0, (now_mono - expected) * 1000.0)
            self.step(now_mono, now_wall, sleep_drift_ms)
            expected = time.monotonic() + tick
            self._stop_ev.wait(tick)

    def step(self, now_mono: float, now_wall: float, sleep_drift_ms: float = 0.0) -> FpsSnapshot:
        with self._lock:
            if self.PRESETS[self._preset_idx] is not None:
                return self._snapshot

        if self.mode in ("auto", "telemetry"):
            samples = self._tailer.poll(self.candidates, now_mono, now_wall)
            if samples:
                announce_msg = ""
                announce_key = ""
                with self._lock:
                    for fps in samples[-15:]:
                        ft = 1000.0 / max(self.fps_floor, fps)
                        self._ft_history.append(ft)
                        self._update_ewma(ft)
                    sorted_ft = sorted(self._ft_history)
                    p50 = percentile(sorted_ft, 0.50)
                    p85 = percentile(sorted_ft, 0.85)
                    jitter = max(0.0, p85 - p50)
                    ft_eff = max(self._ft_ewma, 0.70 * p50 + 0.30 * p85)
                    last_fps = samples[-1]
                    src_path = self._tailer.path or ""
                    self._snapshot = FpsSnapshot(
                        source="telemetry",
                        detail=os.path.basename(src_path),
                        fps_instant=last_fps,
                        fps_eff=1000.0 / ft_eff,
                        ft_eff_ms=ft_eff,
                        jitter_ms=jitter,
                        telemetry_age_s=0.0,
                    )
                    announce_key = f"tel:{src_path}"
                    announce_msg = f"FPS-телеметрия активна: {style(src_path, FG_CYAN)} ({format_fps_colored(last_fps)} FPS)"
                    snap = self._snapshot
                self._announce_if_changed(announce_key, announce_msg, "OK")
                return snap

            if self._tailer.last_sample_mono > 0:
                age = now_mono - self._tailer.last_sample_mono
                if age <= TELEMETRY_STALE_SEC:
                    with self._lock:
                        s = self._snapshot
                        if s.source == "telemetry":
                            self._snapshot = FpsSnapshot(
                                source=s.source,
                                detail=s.detail,
                                fps_instant=s.fps_instant,
                                fps_eff=s.fps_eff,
                                ft_eff_ms=s.ft_eff_ms,
                                jitter_ms=s.jitter_ms,
                                telemetry_age_s=age,
                            )
                            return self._snapshot

        if self.mode == "fixed":
            with self._lock:
                ft = 1000.0 / max(self.fps_floor, self.nominal_fps)
                self._snapshot = FpsSnapshot(
                    source="fixed",
                    detail=f"{self.nominal_fps:.0f}fps",
                    fps_instant=self.nominal_fps,
                    fps_eff=1000.0 / ft,
                    ft_eff_ms=ft,
                    jitter_ms=self.base_jitter_ms,
                )
                snap = self._snapshot
            self._announce_if_changed(
                "fixed",
                f"Режим FPS: фиксированный {self.nominal_fps:.0f} FPS (джиттер {self.base_jitter_ms:.1f} мс)",
                "INFO",
            )
            return snap

        if self.mode in ("auto", "load", "telemetry"):
            if now_mono - self._last_load_sample >= 0.18 or self._last_load_sample == 0.0:
                self._last_load_sample = now_mono
                pressure, extra_jitter = self._load.sample(now_mono, sleep_drift_ms)
                est_fps = max(self.fps_floor, self.nominal_fps - pressure * (self.nominal_fps - self.fps_min))
                ft_raw = 1000.0 / est_fps
                with self._lock:
                    ft_eff = self._update_ewma(ft_raw)
                    jitter = self.base_jitter_ms + extra_jitter
                    self._snapshot = FpsSnapshot(
                        source="load",
                        detail=f"cpu/gpu {int(round(pressure * 100))}%",
                        fps_instant=est_fps,
                        fps_eff=1000.0 / ft_eff,
                        ft_eff_ms=ft_eff,
                        jitter_ms=jitter,
                        load_pressure=pressure,
                    )
                    snap = self._snapshot
                if self.mode == "telemetry":
                    self._announce_if_changed(
                        "tel-wait",
                        "Файл FPS-телеметрии не обновляется — временно работает оценка по нагрузке.",
                        "WAIT",
                    )
                else:
                    self._announce_if_changed(
                        "load",
                        f"Режим FPS: оценка по нагрузке ({self.fps_min:.0f}..{self.nominal_fps:.0f} FPS). "
                        "Для точного FPS: --print-launch-options.",
                        "INFO",
                    )
                return snap

        return self.snapshot()


@dataclass(frozen=True)
class TapPlan:
    total_ms: int
    segments: Tuple[Tuple[int, int], ...]
    double_tap: bool


def _integrate_brake_ms(
    v_dir: float,
    v_perp: float,
    maxspeed: float,
    target_frac: float = 0.0,
    perp_dir: int = 0,
) -> float:
    vx = float(v_dir)
    vy = float(v_perp)
    target = maxspeed * target_frac
    if vx <= target:
        return 0.0
    t_ms = 0
    while vx > target and t_ms < 220:
        vx, vy = _step_source_2d(vx, vy, -1, perp_dir, maxspeed, 0.001)
        t_ms += 1
    return float(t_ms)


class StopPlanner:
    def __init__(
        self,
        base_ms: int = DEFAULT_STOP_MS,
        min_ms: int = DEFAULT_MIN_STOP_MS,
        max_ms: int = DEFAULT_MAX_STOP_MS,
        adaptive: bool = True,
        use_velocity: bool = True,
        double_tap: bool = True,
        frame_snap: bool = True,
        stance_scale: bool = True,
    ) -> None:
        self.base_ms = int(base_ms)
        self.min_ms = int(min_ms)
        self.max_ms = max(self.min_ms, int(max_ms))
        self.adaptive = adaptive
        self.use_velocity = use_velocity
        self.double_tap = double_tap
        self.frame_snap = frame_snap
        self.stance_scale = stance_scale

    def adjust_base_ms(self, delta: int) -> Tuple[int, int, int]:
        new_base = int(clamp(self.base_ms + delta, 15, 250))
        self.base_ms = new_base
        if new_base > self.max_ms:
            self.max_ms = new_base
        if new_base < self.min_ms:
            self.min_ms = max(10, new_base)
        return self.base_ms, self.min_ms, self.max_ms

    def _finalize(self, target: float, raw_target: float, snap: FpsSnapshot) -> TapPlan:
        ft = max(2.0, snap.ft_eff_ms)
        jitter = max(0.0, snap.jitter_ms)

        if ft > REF_FT_MS:
            target += 0.30 * (ft - REF_FT_MS)
        target += 0.25 * min(jitter, 20.0)

        floor_ms = max(self.min_ms, math.ceil(ft * 1.12 + 4.0))

        if self.frame_snap and ft >= 16.0:
            k = max(1, round(target / ft))
            snapped = k * ft + 3.0
            if abs(snapped - target) <= 0.60 * ft:
                target = snapped
            if target < raw_target * 0.80 and (k + 1) * ft + 3.0 <= self.max_ms:
                target = (k + 1) * ft + 3.0

        total_ms = int(round(clamp(target, floor_ms, max(floor_ms, self.max_ms))))
        total_ms = min(total_ms, self.max_ms)
        if total_ms < self.min_ms:
            total_ms = self.min_ms

        use_dt = (
            self.double_tap
            and ft <= DOUBLE_TAP_MAX_FT_MS
            and jitter <= DOUBLE_TAP_MAX_JITTER_MS
            and total_ms >= DOUBLE_TAP_MIN_TOTAL_MS
        )
        if use_dt:
            main_ms = max(self.min_ms, int(round(total_ms * 0.72)))
            micro_ms = max(DOUBLE_TAP_MIN_MICRO_MS, total_ms - main_ms)
            gap_ms = max(DOUBLE_TAP_MIN_GAP_MS, math.ceil(ft * 1.15))
            return TapPlan(total_ms=total_ms, segments=((main_ms, gap_ms), (micro_ms, 0)), double_tap=True)

        return TapPlan(total_ms=total_ms, segments=((total_ms, 0),), double_tap=False)

    def plan_from_velocity(
        self,
        v_dir: float,
        v_perp: float,
        snap: FpsSnapshot,
        *,
        perp_dir: int = 0,
        crouching: bool = False,
        walking: bool = False,
    ) -> Optional[TapPlan]:
        if self.stance_scale and crouching:
            return None

        eff_max = REF_MAXSPEED * (WALK_SPEED_MULT if (self.stance_scale and walking) else 1.0)
        min_speed = max(24.0, 0.14 * REF_MAXSPEED)
        if snap.ft_eff_ms >= 30.0:
            min_speed = max(min_speed, 36.0)

        if v_dir <= min_speed:
            return None

        if not self.adaptive:
            raw = float(self.base_ms)
            return self._finalize(raw, raw, snap)

        ideal_ms = _integrate_brake_ms(v_dir, v_perp, eff_max, target_frac=0.0, perp_dir=perp_dir)
        if ideal_ms < 8.0:
            return None

        cal = self.base_ms / REF_STOP_MS
        raw = ideal_ms * cal
        return self._finalize(raw, raw, snap)

    def plan(
        self,
        held_sec: float,
        snap: FpsSnapshot,
        *,
        walking: bool = False,
        crouching: bool = False,
        diagonal: bool = False,
        already_braked_sec: float = 0.0,
    ) -> Optional[TapPlan]:
        if self.stance_scale and crouching:
            return None

        held_ms = max(0.0, held_sec * 1000.0)
        if held_ms < MIN_HELD_MS:
            return None

        ft = max(2.0, snap.ft_eff_ms)
        if ft >= 28.0 and held_ms < min(26.0, ft * 0.60):
            return None

        if already_braked_sec >= 0.12:
            return None

        if self.adaptive:
            frac = clamp((1.0 - math.exp(-held_sec / ACCEL_TAU_SEC)) / ACCEL_NORM, 0.18, 1.0)
        else:
            frac = 1.0

        if diagonal:
            frac *= DIAGONAL_SCALE
        if self.stance_scale and walking:
            frac *= WALK_SCALE
        if already_braked_sec > 0.0:
            frac *= clamp(1.0 - already_braked_sec / 0.12, 0.25, 1.0)

        raw = self.base_ms * frac
        return self._finalize(raw, raw, snap)


def _explain_uinput_error(exc: Exception) -> None:
    log(f"Не удалось создать виртуальное устройство uinput: {exc}", "FAIL")
    if not os.path.exists("/dev/uinput"):
        log("Модуль uinput не загружен: sudo modprobe uinput", "INFO")
    else:
        log("Нет прав на /dev/uinput. Для постоянной настройки выполни --print-launch-options", "INFO")
        log("Или временно: sudo chmod 660 /dev/uinput && sudo chgrp input /dev/uinput", "INFO")


class VirtualKeyboard:
    def __init__(self, on_change: Optional[Callable[[int, bool, float], None]] = None) -> None:
        caps = {ecodes.EV_KEY: STANDARD_KBD_KEYS}
        try:
            self._ui = UInput(caps, name=VIRTUAL_KBD_NAME, bustype=ecodes.BUS_USB)
        except (PermissionError, OSError, UInputError) as exc:
            _explain_uinput_error(exc)
            raise
        self._lock = threading.Lock()
        self._owners: Dict[int, Set[str]] = {}
        self._closed = False
        self._fd_closed = False
        self._on_change = on_change

    @property
    def is_alive(self) -> bool:
        return not self._closed

    def _emit_locked(self, events: Sequence[Tuple[int, int]]) -> None:
        if self._closed or not events:
            return
        now = time.monotonic()
        try:
            for code, val in events:
                self._ui.write(ecodes.EV_KEY, code, val)
            self._ui.syn()
        except OSError:
            self._closed = True
            return
        if self._on_change is not None:
            for code, val in events:
                self._on_change(code, val == 1, now)

    def acquire(self, code: int, owner: str) -> bool:
        with self._lock:
            if self._closed:
                return False
            holders = self._owners.setdefault(code, set())
            was_empty = len(holders) == 0
            holders.add(owner)
            if was_empty:
                self._emit_locked([(code, 1)])
            return True

    def release(self, code: int, owner: str) -> None:
        with self._lock:
            holders = self._owners.get(code)
            if not holders or owner not in holders:
                return
            holders.discard(owner)
            if not holders:
                del self._owners[code]
                self._emit_locked([(code, 0)])

    def release_owner(self, owner: str) -> None:
        with self._lock:
            events: List[Tuple[int, int]] = []
            empty_codes: List[int] = []
            for code, holders in self._owners.items():
                if owner in holders:
                    holders.discard(owner)
                    if not holders:
                        empty_codes.append(code)
                        events.append((code, 0))
            for code in empty_codes:
                del self._owners[code]
            self._emit_locked(events)

    def set_owner_keys(self, owner: str, target_codes: Iterable[int]) -> None:
        desired = set(target_codes)
        with self._lock:
            if self._closed:
                return
            events: List[Tuple[int, int]] = []
            empty_codes: List[int] = []
            for code, holders in self._owners.items():
                if owner in holders and code not in desired:
                    holders.discard(owner)
                    if not holders:
                        empty_codes.append(code)
                        events.append((code, 0))
            for code in empty_codes:
                del self._owners[code]
            for code in desired:
                holders = self._owners.setdefault(code, set())
                was_empty = len(holders) == 0
                holders.add(owner)
                if was_empty:
                    events.append((code, 1))
            self._emit_locked(events)

    def release_all(self) -> None:
        with self._lock:
            if not self._owners:
                return
            events = [(code, 0) for code in list(self._owners.keys())]
            self._owners.clear()
            self._emit_locked(events)

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                events = [(code, 0) for code in list(self._owners.keys())]
                self._owners.clear()
                self._emit_locked(events)
                self._closed = True
            else:
                self._owners.clear()
            if not self._fd_closed:
                self._fd_closed = True
                try:
                    self._ui.close()
                except Exception:
                    pass


class VirtualMouse:
    def __init__(self) -> None:
        caps = {
            ecodes.EV_KEY: STANDARD_MOUSE_BUTTONS,
            ecodes.EV_REL: STANDARD_MOUSE_REL,
        }
        try:
            self._ui = UInput(caps, name=VIRTUAL_MOUSE_NAME, bustype=ecodes.BUS_USB)
        except (PermissionError, OSError, UInputError) as exc:
            _explain_uinput_error(exc)
            raise
        self._lock = threading.Lock()
        self._closed = False
        self._fd_closed = False

    @property
    def is_alive(self) -> bool:
        return not self._closed

    def move_rel(self, dx: int, dy: int) -> None:
        if dx == 0 and dy == 0:
            return
        with self._lock:
            if self._closed:
                return
            try:
                if dx != 0:
                    self._ui.write(ecodes.EV_REL, ecodes.REL_X, dx)
                if dy != 0:
                    self._ui.write(ecodes.EV_REL, ecodes.REL_Y, dy)
                self._ui.syn()
            except OSError:
                self._closed = True

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if not self._fd_closed:
                self._fd_closed = True
                try:
                    self._ui.close()
                except Exception:
                    pass


class AxisWorker:
    def __init__(self, axis: str, vkbd: VirtualKeyboard, debug: bool = False) -> None:
        self.axis = axis
        self._vkbd = vkbd
        self.debug = debug
        self._cond = threading.Condition()
        self._gen = 0
        self._stopped = False
        self._active_owner: Optional[str] = None
        self._pending: Optional[Tuple[int, int, Tuple[Tuple[int, int], ...], str]] = None
        self._thread = threading.Thread(target=self._run, name=f"axis-{axis}", daemon=True)
        self._thread.start()

    def schedule(self, code: int, plan: TapPlan, debug_msg: str = "") -> None:
        with self._cond:
            if self._stopped:
                return
            self._gen += 1
            if self._active_owner is not None:
                self._vkbd.release_owner(self._active_owner)
                self._active_owner = None
            self._pending = (self._gen, code, plan.segments, debug_msg)
            self._cond.notify()

    def cancel(self) -> None:
        with self._cond:
            self._gen += 1
            self._pending = None
            if self._active_owner is not None:
                self._vkbd.release_owner(self._active_owner)
                self._active_owner = None
            self._cond.notify()

    def stop(self) -> None:
        with self._cond:
            self._stopped = True
            self._gen += 1
            self._pending = None
            if self._active_owner is not None:
                self._vkbd.release_owner(self._active_owner)
                self._active_owner = None
            self._cond.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                job = self._pending
                self._pending = None

            assert job is not None
            gen, code, segments, debug_msg = job
            owner = f"axis:{self.axis}:{gen}"

            for hold_ms, gap_ms in segments:
                with self._cond:
                    if self._stopped or self._gen != gen:
                        break
                    self._active_owner = owner
                    self._vkbd.acquire(code, owner)
                    if debug_msg and self.debug:
                        msg_to_log = debug_msg
                        debug_msg = ""
                    else:
                        msg_to_log = ""

                if msg_to_log:
                    log(msg_to_log, "DEBUG")

                with self._cond:
                    self._cond.wait_for(
                        lambda: self._stopped or self._gen != gen,
                        timeout=hold_ms / 1000.0,
                    )
                    self._vkbd.release_owner(owner)
                    if self._active_owner == owner:
                        self._active_owner = None
                    if self._stopped or self._gen != gen:
                        break
                    if gap_ms > 0:
                        self._cond.wait_for(
                            lambda: self._stopped or self._gen != gen,
                            timeout=gap_ms / 1000.0,
                        )
                        if self._stopped or self._gen != gen:
                            break


class AutoStopEngine:
    SHOOT_OWNER = "shoot"

    def __init__(self, vkbd: VirtualKeyboard, planner: StopPlanner, debug: bool = False) -> None:
        self.vkbd = vkbd
        self.planner = planner
        self.debug = debug
        self._axes = {
            "h": AxisWorker("h", vkbd, debug=debug),
            "v": AxisWorker("v", vkbd, debug=debug),
        }

    def schedule_release(
        self,
        released_code: int,
        plan: TapPlan,
        snap: FpsSnapshot,
        info_tag: str,
    ) -> None:
        opp = OPPOSITE_CODE[released_code]
        axis = AXIS_OF_CODE[released_code]
        msg = ""
        if self.debug:
            kind = f"2-тап {plan.segments[0][0]}+{plan.segments[1][0]}" if plan.double_tap else "1-тап"
            msg = (
                f"autostop {CODE_LABEL[released_code]} ({info_tag}) -> "
                f"{style(CODE_LABEL[opp], FG_CYAN)} {style(f'{plan.total_ms} мс', BOLD)} "
                f"[{kind} | fps={snap.fps_eff:.1f} ft={snap.ft_eff_ms:.1f}±{snap.jitter_ms:.1f}мс "
                f"src={snap.source}]"
            )
        self._axes[axis].schedule(opp, plan, msg)

    def trigger_shoot_tap(self, held_codes: Sequence[int], snap: FpsSnapshot) -> None:
        if not held_codes:
            return
        plan = self.planner.plan(ACCEL_FULL_SEC, snap)
        if plan is None:
            return
        for code in held_codes:
            opp = OPPOSITE_CODE[code]
            axis = AXIS_OF_CODE[code]
            msg = ""
            if self.debug:
                msg = f"shoot-tap -> {CODE_LABEL[opp]} {plan.total_ms} мс [fps={snap.fps_eff:.1f}]"
            self._axes[axis].schedule(opp, plan, msg)

    def set_shoot_hold(self, held_codes: Sequence[int]) -> None:
        opps: List[int] = []
        held_set = set(held_codes)
        for code in held_codes:
            opp = OPPOSITE_CODE[code]
            if opp not in held_set:
                opps.append(opp)
        self.vkbd.set_owner_keys(self.SHOOT_OWNER, opps)

    def clear_shoot_hold(self) -> None:
        self.vkbd.release_owner(self.SHOOT_OWNER)

    def cancel_axis(self, code: int) -> None:
        self._axes[AXIS_OF_CODE[code]].cancel()

    def cancel_all(self) -> None:
        for worker in self._axes.values():
            worker.cancel()
        self.clear_shoot_hold()
        self.vkbd.release_all()

    def close(self) -> None:
        self.clear_shoot_hold()
        for worker in self._axes.values():
            worker.stop()
        self.vkbd.release_all()


def spray_worker(
    vmouse: VirtualMouse,
    lmb_held: threading.Event,
    paused_ev: threading.Event,
    spray_x: int,
    spray_y: int,
    interval_ms: int,
    delay_ms: int,
    stop_flag: threading.Event,
) -> None:
    interval = max(0.005, interval_ms / 1000.0)
    delay = max(0.0, delay_ms / 1000.0)
    while not stop_flag.is_set():
        if not lmb_held.is_set() or paused_ev.is_set():
            stop_flag.wait(0.006)
            continue

        if delay > 0.0:
            deadline = time.monotonic() + delay
            while time.monotonic() < deadline:
                if stop_flag.is_set() or not lmb_held.is_set() or paused_ev.is_set():
                    break
                stop_flag.wait(min(0.005, max(0.0, deadline - time.monotonic())))

        next_tick = time.monotonic()
        while lmb_held.is_set() and not paused_ev.is_set() and not stop_flag.is_set():
            vmouse.move_rel(spray_x, spray_y)
            next_tick += interval
            rem = next_tick - time.monotonic()
            if rem > 0.0:
                stop_flag.wait(rem)
            else:
                next_tick = time.monotonic()


def _seed_device_states(
    keyboards: Sequence[InputDevice],
    mouse: Optional[InputDevice],
    state: Dict[int, bool],
    press_time: Dict[int, float],
    mods: Dict[int, bool],
    suppress_mods: Dict[int, bool],
    lmb_held: threading.Event,
    vel: VelocityEstimator,
) -> None:
    now = time.monotonic()
    for c in MOVEMENT_CODES:
        state[c] = False
        press_time[c] = 0.0
    for c in (*SHIFT_CODES, *CTRL_CODES):
        mods[c] = False
    for c in SUPPRESS_MOD_CODES:
        suppress_mods[c] = False
    for kbd in keyboards:
        try:
            active = set(kbd.active_keys())
        except OSError:
            continue
        for c in MOVEMENT_CODES:
            if c in active:
                state[c] = True
                press_time[c] = now - ACCEL_FULL_SEC
        for c in (*SHIFT_CODES, *CTRL_CODES):
            if c in active:
                mods[c] = True
        for c in SUPPRESS_MOD_CODES:
            if c in active:
                suppress_mods[c] = True
    if mouse is not None:
        try:
            if ecodes.BTN_LEFT in mouse.active_keys():
                lmb_held.set()
            else:
                lmb_held.clear()
        except OSError:
            lmb_held.clear()
    vel.seed_physical(
        state,
        walking=any(mods[c] for c in SHIFT_CODES),
        crouching=any(mods[c] for c in CTRL_CODES),
        now=now,
    )


def _axis_velocity_args(released_code: int, vx: float, vy: float, state: Dict[int, bool]) -> Tuple[float, float, int]:
    if released_code == KEY_D:
        return vx, vy, (1 if state[KEY_W] else 0) - (1 if state[KEY_S] else 0)
    if released_code == KEY_A:
        return -vx, vy, (1 if state[KEY_W] else 0) - (1 if state[KEY_S] else 0)
    if released_code == KEY_W:
        return vy, vx, (1 if state[KEY_D] else 0) - (1 if state[KEY_A] else 0)
    return -vy, vx, (1 if state[KEY_D] else 0) - (1 if state[KEY_A] else 0)


def _short_key(name: str) -> str:
    cleaned = (name or "").strip().upper()
    if cleaned in ("NONE", "OFF", "DISABLED", "-"):
        return ""
    return cleaned[4:] if cleaned.startswith("KEY_") else cleaned


def _format_uptime(sec: float) -> str:
    total = max(0, int(sec))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}ч {mins:02d}м"
    if mins > 0:
        return f"{mins}м {secs:02d}с"
    return f"{secs}с"


def _format_status(
    snap: FpsSnapshot,
    planner: StopPlanner,
    stats: ShotStats,
    paused_reason: Optional[str],
    uptime_sec: float = 0.0,
    restarts: int = 0,
    fps_stats: Optional[FpsStats] = None,
) -> str:
    sample_plan = planner.plan_from_velocity(REF_MAXSPEED, 0.0, snap)
    ms_str = style(f"{sample_plan.total_ms} мс", BOLD) if sample_plan is not None else "пропуск"
    fps_part = f"FPS {format_fps_colored(snap.fps_instant)} (эфф. {format_fps_colored(snap.fps_eff)})"
    if fps_stats is not None and fps_stats.count > 0:
        fps_part = f"{fps_part} {fps_stats.sparkline(width=10)}"
    parts = [
        fps_part,
        f"ft {snap.ft_eff_ms:.1f}±{snap.jitter_ms:.1f} мс [{snap.source}]",
        f"база {planner.base_ms} мс (стоп ≈ {ms_str})",
    ]
    st_str = stats.format_summary()
    if st_str:
        parts.append(st_str)
    if uptime_sec > 0.0:
        up = _format_uptime(uptime_sec)
        parts.append(f"аптайм: {up}" if restarts == 0 else f"аптайм: {up} (перезапусков: {restarts})")
    if paused_reason:
        parts.append(style(f"пауза: {paused_reason}", FG_YELLOW))
    return " | ".join(parts)


def print_status_card(
    snap: FpsSnapshot,
    planner: StopPlanner,
    stats: ShotStats,
    fps_stats: FpsStats,
    paused_reason: Optional[str],
    uptime_sec: float,
    restarts: int,
) -> None:
    sample_plan = planner.plan_from_velocity(REF_MAXSPEED, 0.0, snap)
    ms_str = style(f"{sample_plan.total_ms} мс", BOLD) if sample_plan is not None else "пропуск"
    state_str = style(f"ПАУЗА ({paused_reason})", FG_YELLOW) if paused_reason else style("АКТИВЕН", FG_GREEN)
    up = _format_uptime(uptime_sec)
    if restarts > 0:
        up = f"{up} · перезапусков: {restarts}"
    rows: List[Tuple[str, str]] = [
        ("Состояние", f"{state_str} · аптайм {up}"),
        (
            "FPS",
            f"{format_fps_colored(snap.fps_instant)} (эфф. {format_fps_colored(snap.fps_eff)}) · "
            f"ft {snap.ft_eff_ms:.1f}±{snap.jitter_ms:.1f} мс [{snap.source}]",
        ),
    ]
    if fps_stats.count > 0:
        rows.append(("График", f"{fps_stats.sparkline(width=24)}  {fps_stats.format_summary()}"))
    rows.append(("Параметры", f"база {planner.base_ms} мс [{planner.min_ms}..{planner.max_ms}] · стоп ≈ {ms_str}"))
    st_str = stats.format_summary()
    if st_str:
        rows.append(("Выстрелы", st_str))
    print_session_box(rows, title="СТАТУС")


def print_session_report(
    stats: ShotStats,
    fps_stats: FpsStats,
    uptime_sec: float,
    restarts: int,
) -> None:
    if stats.total <= 0 and fps_stats.count <= 0:
        return
    up = _format_uptime(uptime_sec)
    if restarts > 0:
        up = f"{up} · перезапусков: {restarts}"
    rows: List[Tuple[str, str]] = [("Аптайм", up)]
    if fps_stats.count > 0:
        rows.append(("FPS", f"{fps_stats.sparkline(width=20)}  {fps_stats.format_summary()}"))
    st_str = stats.format_summary()
    if st_str:
        rows.append(("Выстрелы", st_str))
    tip_msg = stats.tip()
    if tip_msg:
        rows.append(("Совет", style(tip_msg, FG_GREEN)))
    print_session_box(rows, title="ИТОГ СЕССИИ")


def run(args: argparse.Namespace, initial_fps_preset: Optional[float] = None) -> None:
    dec_code = parse_keycode(args.dec_key)
    inc_code = parse_keycode(args.inc_key)
    status_code = parse_keycode(args.status_key)
    toggle_code = parse_keycode(args.toggle_key)
    profile_code = parse_keycode(args.profile_key)
    process_names = [p.strip() for p in args.process.split(",") if p.strip()] or list(DEFAULT_PROCESS_NAMES)

    if args.spray_ms < 5:
        log("--spray-ms не может быть меньше 5 мс, установлено 5.", "WARN")
        args.spray_ms = 5

    lock = InstanceLock()
    if not lock.acquire():
        pid_hint = f" (PID {lock.other_pid})" if lock.other_pid else ""
        log(f"CS-GO AS уже запущен{pid_hint}. Закрой второй экземпляр, чтобы не было двойных нажатий.", "FAIL")
        sys.exit(1)

    def _handle_signal(signum: int, _frame: object) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _handle_signal)

    keyboards: List[InputDevice] = []
    mouse: Optional[InputDevice] = None
    notifier = DesktopNotifier(disabled=args.no_notify)
    start_mono = time.monotonic()
    restarts = 0
    kbd_diag_shown = False
    uinput_backoff = RETRY_UINPUT_SEC

    focus_enabled = bool(args.focus_check and not args.no_focus_check)
    chat_guard_enabled = bool(args.chat_guard and not args.no_chat_guard)

    planner = StopPlanner(
        base_ms=args.time,
        min_ms=args.min_time,
        max_ms=args.max_time,
        adaptive=not args.no_adaptive,
        use_velocity=not args.no_velocity,
        double_tap=not args.no_double_tap,
        frame_snap=not args.no_frame_snap,
        stance_scale=not args.no_stance_scale,
    )
    tracker = FpsTracker(
        mode=args.fps_mode,
        nominal_fps=args.fps,
        fps_min=args.fps_min,
        fps_floor=args.fps_floor,
        base_jitter_ms=args.jitter,
        fps_file=args.fps_file,
    )
    if initial_fps_preset is not None:
        tracker.set_preset_value(initial_fps_preset)
    focus = FocusChecker(mode="on" if focus_enabled else "off", env_profile=_env_profile)

    try:
        while True:
            try:
                if not keyboards:
                    if mouse is not None:
                        _close_quietly(mouse)
                        mouse = None
                    keyboards, mouse = find_initial_devices(
                        args.device, args.mouse, all_keyboards=args.all_keyboards
                    )
                    if not keyboards:
                        if not kbd_diag_shown:
                            print()
                            print_diagnostics()
                            log(
                                f"Клавиатура не найдена — жду подключения каждые {RETRY_DEVICE_SEC:.1f} с (Ctrl+C — выход).",
                                "WAIT",
                            )
                            kbd_diag_shown = True
                        set_terminal_title("CS-GO AS — ожидание клавиатуры")
                        time.sleep(RETRY_DEVICE_SEC)
                        continue
                    kbd_diag_shown = False

                if args.no_wait:
                    pid = None
                    pid_start = None
                    log("Режим --no-wait: старт без ожидания процесса игры.", "RUNNING")
                else:
                    set_terminal_title("CS-GO AS — ожидание CS:GO")
                    pid, pid_start = wait_for_game(process_names)
                    notifier.send("CS-GO AS", "Игра найдена — автостоп активен", icon="applications-games", timeout_ms=1600)

                vel = VelocityEstimator()
                stats = ShotStats()
                fps_stats = FpsStats()

                try:
                    vkbd = VirtualKeyboard(on_change=vel.set_virtual)
                except (PermissionError, OSError, UInputError):
                    log(f"Повторная попытка открыть uinput через {uinput_backoff:.0f} с (Ctrl+C — выход).", "WAIT")
                    set_terminal_title("CS-GO AS — ожидание uinput")
                    time.sleep(uinput_backoff)
                    uinput_backoff = min(10.0, uinput_backoff + 2.0)
                    continue

                vmouse: Optional[VirtualMouse] = None
                if args.spray:
                    try:
                        vmouse = VirtualMouse()
                    except (PermissionError, OSError, UInputError):
                        vkbd.close()
                        log(f"Повторная попытка открыть uinput-мышь через {uinput_backoff:.0f} с (Ctrl+C — выход).", "WAIT")
                        time.sleep(uinput_backoff)
                        uinput_backoff = min(10.0, uinput_backoff + 2.0)
                        continue

                uinput_backoff = RETRY_UINPUT_SEC

                time.sleep(0.25)
                log(
                    "Виртуальные устройства готовы: клавиатура (ID_INPUT_KEYBOARD)"
                    f"{' + мышь (ID_INPUT_MOUSE)' if vmouse else ''}",
                    "OK",
                )

                engine = AutoStopEngine(vkbd, planner, debug=args.debug)
                tracker.start(pid)

                state: Dict[int, bool] = {c: False for c in MOVEMENT_CODES}
                press_time: Dict[int, float] = {c: 0.0 for c in MOVEMENT_CODES}
                shoot_brake_start: Dict[int, float] = {c: 0.0 for c in MOVEMENT_CODES}
                mods: Dict[int, bool] = {c: False for c in (*SHIFT_CODES, *CTRL_CODES)}
                suppress_mods: Dict[int, bool] = {c: False for c in SUPPRESS_MOD_CODES}
                lmb_held = threading.Event()
                paused_ev = threading.Event()

                manual_paused = False
                focus_paused = False
                focus_hint_shown = False
                chat_pause_kind: Optional[str] = None
                chat_last_key_t = 0.0
                air_until = 0.0

                _seed_device_states(keyboards, mouse, state, press_time, mods, suppress_mods, lmb_held, vel)

                spray_stop = threading.Event()
                spray_thread: Optional[threading.Thread] = None
                if vmouse is not None:
                    spray_thread = threading.Thread(
                        target=spray_worker,
                        args=(
                            vmouse,
                            lmb_held,
                            paused_ev,
                            args.spray_x,
                            args.spray_y,
                            args.spray_ms,
                            args.spray_delay,
                            spray_stop,
                        ),
                        name="spray-worker",
                        daemon=True,
                    )
                    spray_thread.start()
                    log(
                        f"Спрей (фикс. сдвиг) ВКЛ: X={args.spray_x} Y={args.spray_y} "
                        f"каждые {args.spray_ms} мс, задержка {args.spray_delay} мс",
                        "RUNNING",
                    )

                def current_pause_reason() -> Optional[str]:
                    if manual_paused:
                        return _short_key(args.toggle_key) or args.toggle_key
                    if focus_paused:
                        return "фокус окна"
                    if chat_pause_kind:
                        return chat_pause_kind
                    return None

                def refresh_title() -> None:
                    reason = current_pause_reason()
                    if reason:
                        set_terminal_title(f"CS-GO AS — ПАУЗА ({reason})")
                        return
                    pv = tracker.preset_value()
                    fps_lbl = f"{pv:.0f} FPS" if pv is not None else args.fps_mode
                    set_terminal_title(f"CS-GO AS — АКТИВЕН ({planner.base_ms} мс · {fps_lbl})")

                def sync_paused() -> None:
                    should_pause = bool(manual_paused or focus_paused or chat_pause_kind)
                    if should_pause and not paused_ev.is_set():
                        paused_ev.set()
                        engine.cancel_all()
                        stats.cancel_down()
                        vel.reset()
                    elif not should_pause and paused_ev.is_set():
                        paused_ev.clear()
                        _seed_device_states(keyboards, mouse, state, press_time, mods, suppress_mods, lmb_held, vel)
                    refresh_title()

                def sync_shoot_hold(now: float) -> None:
                    if (
                        args.no_shoot_autostop
                        or args.no_shoot_repeat
                        or paused_ev.is_set()
                        or any(suppress_mods.values())
                        or not lmb_held.is_set()
                    ):
                        engine.clear_shoot_hold()
                        for c in MOVEMENT_CODES:
                            if shoot_brake_start[c] > 0.0:
                                braked = max(0.0, now - shoot_brake_start[c])
                                if state[c]:
                                    press_time[c] = max(press_time[c], now - max(0.0, 0.12 - braked))
                                shoot_brake_start[c] = 0.0
                        return
                    held = [c for c in MOVEMENT_CODES if state[c]]
                    engine.set_shoot_hold(held)
                    held_set = set(held)
                    for c in MOVEMENT_CODES:
                        if c in held_set and OPPOSITE_CODE[c] not in held_set:
                            if shoot_brake_start[c] == 0.0:
                                shoot_brake_start[c] = now
                        else:
                            shoot_brake_start[c] = 0.0

                def persist(updates: Dict[str, Any]) -> None:
                    if not args.no_config:
                        save_config(updates)

                shoot_desc = "нет"
                if not args.no_shoot_autostop and mouse is not None:
                    shoot_desc = "hold" if not args.no_shoot_repeat else "1-тап"

                fps_desc = (
                    f"{tracker.nominal_fps:.0f}"
                    if args.fps_mode == "fixed" or tracker.fps_min >= tracker.nominal_fps
                    else f"{tracker.fps_min:.0f}..{tracker.nominal_fps:.0f}"
                )
                if tracker.preset_value() is not None:
                    fps_desc = f"пресет {tracker.preset_value():.0f}"
                phys_desc = "2D-vel" if not args.no_velocity else "held-curve"

                built_in: List[str] = ["автоперезапуск", "Alt/Super"]
                if focus.enabled:
                    built_in.append(f"фокус({focus.backend})")
                if chat_guard_enabled:
                    built_in.append("чат/консоль")
                if not args.no_air_guard:
                    built_in.append("прыжок")
                if notifier.enabled:
                    built_in.append("уведомления")
                if not args.no_config:
                    built_in.append("автоконфиг")

                hk_parts: List[str] = []
                dk, ik = _short_key(args.dec_key), _short_key(args.inc_key)
                if dk and ik:
                    hk_parts.append(f"{dk}/{ik} ±{TUNE_STEP_MS}мс")
                elif dk:
                    hk_parts.append(f"{dk} -{TUNE_STEP_MS}мс")
                elif ik:
                    hk_parts.append(f"{ik} +{TUNE_STEP_MS}мс")
                sk, tk, pk = _short_key(args.status_key), _short_key(args.toggle_key), _short_key(args.profile_key)
                if sk:
                    hk_parts.append(f"{sk} статус")
                if tk:
                    hk_parts.append(f"{tk} пауза")
                if pk:
                    hk_parts.append(f"{pk} FPS")

                if tk and not focus.enabled and not chat_guard_enabled:
                    mode_desc = f"24/7 (пауза только вручную — {tk}, выход — Ctrl+C)"
                else:
                    mode_desc = "24/7 (выход только по Ctrl+C)"
                _, cur_distro, _ = detect_distro()
                cur_meta = ENV_PROFILES.get(_env_profile, ENV_PROFILES["universal"])
                print_session_box([
                    ("Окружение", f"{cur_meta['label']} · {cur_distro} ({detect_session_type()})"),
                    ("Режим", style(mode_desc, FG_GREEN)),
                    ("Физика", f"{phys_desc} · база {planner.base_ms} мс [{planner.min_ms}..{planner.max_ms}] · ЛКМ={shoot_desc}"),
                    ("FPS", f"{args.fps_mode} ({fps_desc})"),
                    ("Вшито", ", ".join(built_in)),
                    ("Клавиши", " · ".join(hk_parts) if hk_parts else "отключены"),
                ], title="СЕССИЯ")
                log("CS-GO AS активен. Ctrl+C — корректный выход.", "RUNNING")
                refresh_title()

                last_rescan = 0.0
                last_fps_log = 0.0
                last_fps_sample = 0.0
                last_alive_check = 0.0
                session_end = "game_exit"

                try:
                    while True:
                        now = time.monotonic()
                        if now - last_fps_sample >= 0.25:
                            last_fps_sample = now
                            fps_stats.record(tracker.snapshot().fps_instant)

                        if not vkbd.is_alive or (vmouse is not None and not vmouse.is_alive):
                            log("Виртуальное устройство uinput сброшено — пересоздаю...", "WARN")
                            session_end = "uinput"
                            break

                        if pid is not None and now - last_alive_check >= 0.4:
                            last_alive_check = now
                            if not process_alive(pid, pid_start):
                                break

                        if chat_pause_kind is not None and now - chat_last_key_t >= CHAT_IDLE_TIMEOUT_SEC:
                            ended = chat_pause_kind
                            chat_pause_kind = None
                            sync_paused()
                            log(f"Автопауза ({ended}) снята по таймауту", "OK")

                        if focus.enabled:
                            is_foc = focus.is_game_focused(now)
                            if not is_foc and not focus_paused:
                                focus_paused = True
                                sync_paused()
                                hint = " (отключить: --no-focus-check)" if not focus_hint_shown else ""
                                focus_hint_shown = True
                                log(f"Автопауза: окно CS:GO не в фокусе{hint}", "PAUSED")
                            elif is_foc and focus_paused:
                                focus_paused = False
                                sync_paused()
                                log("Фокус вернулся на окно CS:GO", "OK")

                        if args.fps_log and now - last_fps_log >= 2.0:
                            last_fps_log = now
                            st_text = _format_status(
                                tracker.snapshot(),
                                planner,
                                stats,
                                current_pause_reason(),
                                uptime_sec=now - start_mono,
                                restarts=restarts,
                                fps_stats=fps_stats,
                            )
                            log(st_text, "PAUSED" if paused_ev.is_set() else "INFO")

                        if (not keyboards or mouse is None) and now - last_rescan >= 2.5:
                            last_rescan = now
                            if not keyboards:
                                keyboards = find_keyboards(args.device, all_keyboards=args.all_keyboards)
                                if keyboards:
                                    _seed_device_states(keyboards, mouse, state, press_time, mods, suppress_mods, lmb_held, vel)
                                    notifier.send("CS-GO AS", "Клавиатура снова подключена")
                            if mouse is None:
                                mouse = find_mouse(args.mouse)
                                if mouse is not None:
                                    _seed_device_states(keyboards, mouse, state, press_time, mods, suppress_mods, lmb_held, vel)
                                    notifier.send("CS-GO AS", "Мышь снова подключена", icon="input-mouse")

                        devices: List[InputDevice] = list(keyboards) + ([mouse] if mouse is not None else [])
                        if not devices:
                            time.sleep(0.1)
                            continue

                        try:
                            ready, _, _ = select.select(devices, [], [], 0.04)
                        except (OSError, ValueError):
                            time.sleep(0.04)
                            continue

                        if not ready:
                            continue

                        for dev in ready:
                            try:
                                events = list(dev.read())
                            except BlockingIOError:
                                continue
                            except OSError as exc:
                                dev_name = getattr(dev, "name", "") or getattr(dev, "path", "?")
                                log(f"Устройство отключилось ({dev_name}): {exc}", "WARN")
                                notifier.send("CS-GO AS", f"Отключено: {dev_name}", icon="dialog-warning", timeout_ms=2200)
                                _close_quietly(dev)
                                if dev in keyboards:
                                    keyboards.remove(dev)
                                if dev is mouse:
                                    mouse = None
                                    lmb_held.clear()
                                    stats.cancel_down()
                                engine.cancel_all()
                                for c in MOVEMENT_CODES:
                                    state[c] = False
                                    shoot_brake_start[c] = 0.0
                                for c in SUPPRESS_MOD_CODES:
                                    suppress_mods[c] = False
                                vel.reset()
                                continue

                            for event in events:
                                if event.type != ecodes.EV_KEY:
                                    continue
                                val = event.value
                                if val not in (0, 1):
                                    continue
                                code = event.code
                                ev_now = time.monotonic()

                                if mouse is not None and dev is mouse:
                                    if code == ecodes.BTN_LEFT:
                                        if val == 1:
                                            if chat_pause_kind == "чат":
                                                chat_pause_kind = None
                                                sync_paused()
                                                if args.debug:
                                                    log("Автопауза (чат) снята по клику ЛКМ", "OK")
                                            if any(suppress_mods.values()):
                                                continue
                                            lmb_held.set()
                                            if not paused_ev.is_set() and not any(suppress_mods.values()):
                                                _, _, spd = vel.snapshot(ev_now)
                                                is_acc, thresh = stats.record_down(spd, ev_now)
                                                if args.debug:
                                                    mark = style("ТОЧНО", FG_GREEN) if is_acc else style("В ДВИЖЕНИИ", FG_YELLOW)
                                                    log(
                                                        f"выстрел [{mark}] |v|={spd:.0f} u/s (порог ≤{thresh:.0f})",
                                                        "DEBUG" if is_acc else "WARN",
                                                    )
                                                if not args.no_shoot_autostop and ev_now >= air_until:
                                                    if args.no_shoot_repeat:
                                                        held = [
                                                            c for c in MOVEMENT_CODES
                                                            if state[c] and not state[OPPOSITE_CODE[c]]
                                                        ]
                                                        engine.trigger_shoot_tap(held, tracker.snapshot())
                                                    else:
                                                        sync_shoot_hold(ev_now)
                                        else:
                                            lmb_held.clear()
                                            stats.record_up(ev_now)
                                            sync_shoot_hold(ev_now)
                                    continue

                                if code in suppress_mods:
                                    suppress_mods[code] = (val == 1)
                                    if val == 1:
                                        lmb_held.clear()
                                        if not paused_ev.is_set():
                                            engine.cancel_all()
                                    continue

                                if code in mods:
                                    mods[code] = (val == 1)
                                    vel.set_stance(
                                        walking=any(mods[c] for c in SHIFT_CODES),
                                        crouching=any(mods[c] for c in CTRL_CODES),
                                        now=ev_now,
                                    )
                                    continue

                                if val == 1:
                                    if toggle_code is not None and code == toggle_code:
                                        if chat_pause_kind is not None:
                                            chat_pause_kind = None
                                            manual_paused = False
                                        else:
                                            manual_paused = not manual_paused
                                        sync_paused()
                                        ring_bell(args.sound)
                                        if manual_paused:
                                            log("AutoStop на паузе", "PAUSED")
                                            notifier.send("CS-GO AS", "Пауза", icon="media-playback-pause", timeout_ms=1300)
                                        else:
                                            log("AutoStop возобновлён", "OK")
                                            notifier.send("CS-GO AS", "Возобновлено", icon="media-playback-start", timeout_ms=1300)
                                        continue
                                    if dec_code is not None and code == dec_code:
                                        nb, nmin, nmax = planner.adjust_base_ms(-TUNE_STEP_MS)
                                        persist({"time": nb, "min_time": nmin, "max_time": nmax})
                                        log(f"База стопа -> {style(f'{nb} мс', FG_CYAN)} [{nmin}..{nmax}]", "TUNE")
                                        notifier.send("CS-GO AS", f"База стопа: {nb} мс", timeout_ms=1200)
                                        refresh_title()
                                        continue
                                    if inc_code is not None and code == inc_code:
                                        nb, nmin, nmax = planner.adjust_base_ms(TUNE_STEP_MS)
                                        persist({"time": nb, "min_time": nmin, "max_time": nmax})
                                        log(f"База стопа -> {style(f'{nb} мс', FG_CYAN)} [{nmin}..{nmax}]", "TUNE")
                                        notifier.send("CS-GO AS", f"База стопа: {nb} мс", timeout_ms=1200)
                                        refresh_title()
                                        continue
                                    if profile_code is not None and code == profile_code:
                                        label = tracker.cycle_preset()
                                        persist({"fps_preset": tracker.preset_value()})
                                        log(f"Профиль FPS -> {style(label, FG_CYAN)}", "INFO")
                                        notifier.send("CS-GO AS", f"FPS: {label}", timeout_ms=1300)
                                        refresh_title()
                                        continue
                                    if status_code is not None and code == status_code:
                                        cur_snap = tracker.snapshot()
                                        p_reason = current_pause_reason()
                                        print_status_card(
                                            cur_snap,
                                            planner,
                                            stats,
                                            fps_stats,
                                            p_reason,
                                            uptime_sec=ev_now - start_mono,
                                            restarts=restarts,
                                        )
                                        st_text = _format_status(
                                            cur_snap,
                                            planner,
                                            stats,
                                            p_reason,
                                            uptime_sec=ev_now - start_mono,
                                            restarts=restarts,
                                        )
                                        notifier.send("CS-GO AS", strip_ansi(st_text), timeout_ms=2600)
                                        continue

                                    if chat_guard_enabled:
                                        if chat_pause_kind is not None:
                                            chat_last_key_t = ev_now
                                            if chat_pause_kind == "чат" and code in (KEY_ENTER, KEY_KPENTER, KEY_ESC):
                                                chat_pause_kind = None
                                                sync_paused()
                                                if args.debug:
                                                    log("Автопауза (чат) снята", "OK")
                                                continue
                                            if chat_pause_kind == "консоль" and code in (KEY_GRAVE, KEY_ESC):
                                                chat_pause_kind = None
                                                sync_paused()
                                                if args.debug:
                                                    log("Автопауза (консоль) снята", "OK")
                                                continue
                                        elif (
                                            not paused_ev.is_set()
                                            and not any(suppress_mods.values())
                                            and not any(mods[c] for c in CTRL_CODES)
                                        ):
                                            if code in CHAT_OPEN_CODES:
                                                chat_pause_kind = "чат"
                                                chat_last_key_t = ev_now
                                                sync_paused()
                                                log("Автопауза (чат — Enter/Esc/ЛКМ для выхода)", "PAUSED")
                                                continue
                                            if code == KEY_GRAVE:
                                                chat_pause_kind = "консоль"
                                                chat_last_key_t = ev_now
                                                sync_paused()
                                                log("Автопауза (консоль — ~/Esc/F8 для выхода)", "PAUSED")
                                                continue

                                    if (
                                        code == KEY_SPACE
                                        and not args.no_air_guard
                                        and not paused_ev.is_set()
                                        and not any(suppress_mods.values())
                                    ):
                                        air_until = ev_now + AIR_GUARD_SEC
                                        continue

                                if code not in state:
                                    continue

                                if val == 1:
                                    state[code] = True
                                    press_time[code] = ev_now
                                    vel.set_physical(code, True, ev_now)
                                    if not paused_ev.is_set() and not any(suppress_mods.values()):
                                        engine.cancel_axis(code)
                                        if (
                                            lmb_held.is_set()
                                            and not args.no_shoot_autostop
                                            and not args.no_shoot_repeat
                                            and ev_now >= air_until
                                        ):
                                            sync_shoot_hold(ev_now)
                                else:
                                    was_pressed = state[code]
                                    vx_before, vy_before = vel.set_physical(code, False, ev_now)
                                    state[code] = False
                                    braked_sec = 0.0
                                    if shoot_brake_start[code] > 0.0:
                                        braked_sec = max(0.0, ev_now - shoot_brake_start[code])
                                        shoot_brake_start[code] = 0.0

                                    if lmb_held.is_set() and not args.no_shoot_autostop and not args.no_shoot_repeat:
                                        sync_shoot_hold(ev_now)

                                    if paused_ev.is_set() or not was_pressed or any(suppress_mods.values()):
                                        continue

                                    if ev_now < air_until:
                                        if args.debug:
                                            log(f"пропуск {CODE_LABEL[code]} (в воздухе после прыжка)", "DEBUG")
                                        continue

                                    if state[OPPOSITE_CODE[code]]:
                                        continue

                                    walking = any(mods[c] for c in SHIFT_CODES)
                                    crouching = any(mods[c] for c in CTRL_CODES)
                                    snap = tracker.snapshot()

                                    if planner.use_velocity:
                                        v_dir, v_perp, perp_dir = _axis_velocity_args(code, vx_before, vy_before, state)
                                        plan = planner.plan_from_velocity(
                                            v_dir,
                                            v_perp,
                                            snap,
                                            perp_dir=perp_dir,
                                            crouching=crouching,
                                            walking=walking,
                                        )
                                        info_tag = f"v={v_dir:.0f} u/s"
                                    else:
                                        held_sec = max(0.0, ev_now - press_time[code])
                                        diagonal = any(state[c] for c in PERP_CODES[code])
                                        plan = planner.plan(
                                            held_sec,
                                            snap,
                                            walking=walking,
                                            crouching=crouching,
                                            diagonal=diagonal,
                                            already_braked_sec=braked_sec,
                                        )
                                        info_tag = f"{held_sec:.2f}с"

                                    if plan is not None:
                                        engine.schedule_release(code, plan, snap, info_tag)
                finally:
                    spray_stop.set()
                    lmb_held.clear()
                    engine.close()
                    tracker.stop()
                    if spray_thread is not None:
                        spray_thread.join(timeout=1.0)
                    if vmouse is not None:
                        vmouse.close()
                    vkbd.close()
                    if session_end != "uinput":
                        print_session_report(stats, fps_stats, uptime_sec=time.monotonic() - start_mono, restarts=restarts)

                if session_end == "uinput":
                    restarts += 1
                    time.sleep(1.0)
                    continue
                if args.no_wait:
                    time.sleep(1.0)
                    continue
                log("Игра закрылась. Продолжаю ждать следующий запуск...", "WAIT")
            except Exception as exc:
                restarts += 1
                log(
                    f"Ошибка ({type(exc).__name__}: {exc}) — автоперезапуск через {RETRY_ERROR_SEC:.0f} с (#{restarts})",
                    "FAIL",
                )
                notifier.send("CS-GO AS", f"Сбой: перезапуск (#{restarts})", icon="dialog-warning", timeout_ms=2200)
                set_terminal_title(f"CS-GO AS — перезапуск (#{restarts})")
                for d in keyboards:
                    _close_quietly(d)
                keyboards = []
                _close_quietly(mouse)
                mouse = None
                time.sleep(RETRY_ERROR_SEC)
    except (KeyboardInterrupt, SystemExit):
        log("Остановлено пользователем.", "STOP")
    finally:
        notifier.close()
        for d in keyboards:
            _close_quietly(d)
        _close_quietly(mouse)
        lock.release()
        set_terminal_title("CS-GO AS — завершён")
    log("Выход.", "STOP")


def build_parser() -> argparse.ArgumentParser:
    meta = ENV_PROFILES.get(_env_profile, ENV_PROFILES["universal"])
    parser = argparse.ArgumentParser(
        description=f"CS-GO AS v{VERSION} (by {AUTHOR_NAME}) — AutoStop для CS:GO Legacy (Linux · {meta['label']})."
    )
    parser.add_argument("--time", type=int, default=DEFAULT_STOP_MS, help=f"базовая калибровка стопа в мс ({DEFAULT_STOP_MS})")
    parser.add_argument("--min-time", type=int, default=DEFAULT_MIN_STOP_MS, help=f"минимальный тап в мс ({DEFAULT_MIN_STOP_MS})")
    parser.add_argument("--max-time", type=int, default=DEFAULT_MAX_STOP_MS, help=f"максимальный тап в мс ({DEFAULT_MAX_STOP_MS})")

    fps_grp = parser.add_argument_group("адаптация под FPS")
    fps_grp.add_argument("--fps-mode", choices=("auto", "telemetry", "load", "fixed"), default="auto", help="источник FPS (auto)")
    fps_grp.add_argument("--fps", type=float, default=DEFAULT_FPS, help=f"номинальный FPS ({DEFAULT_FPS:.0f})")
    fps_grp.add_argument("--fps-min", type=float, default=DEFAULT_FPS_MIN, help=f"нижний FPS на просадках в load ({DEFAULT_FPS_MIN:.0f})")
    fps_grp.add_argument("--fps-floor", type=float, default=DEFAULT_FPS_FLOOR, help=f"лимит снизу для расчётов ({DEFAULT_FPS_FLOOR:.0f})")
    fps_grp.add_argument("--jitter", type=float, default=DEFAULT_JITTER_MS, help=f"базовый джиттер кадра в мс ({DEFAULT_JITTER_MS})")
    fps_grp.add_argument("--fps-file", type=str, default=None, help="явный путь к файлу live-FPS")
    fps_grp.add_argument("--no-frame-snap", action="store_true", help="отключить выравнивание по границам кадров")
    fps_grp.add_argument("--fps-log", action="store_true", help="печатать статус каждые 2 секунды")

    behavior_grp = parser.add_argument_group("поведение и физика")
    behavior_grp.add_argument("--no-velocity", action="store_true", help="отключить 2D-трекер скорости, считать по удержанию")
    behavior_grp.add_argument("--no-adaptive", action="store_true", help="отключить адаптацию длительности")
    behavior_grp.add_argument("--no-double-tap", action="store_true", help="всегда одиночный тап")
    behavior_grp.add_argument("--no-stance-scale", action="store_true", help="не учитывать Shift и Ctrl")
    behavior_grp.add_argument("--no-shoot-autostop", action="store_true", help="отключить автостоп при нажатии ЛКМ")
    behavior_grp.add_argument("--no-shoot-repeat", action="store_true", help="ЛКМ-автостоп: один тап вместо удержания")

    comfort_grp = parser.add_argument_group("удобства и непрерывная работа")
    comfort_grp.add_argument("--chat-guard", action="store_true", help="включить автопаузу по Y/U (чат) и ~ (консоль)")
    comfort_grp.add_argument("--no-chat-guard", action="store_true", help="отключить автопаузу чата/консоли (по умолчанию выкл)")
    comfort_grp.add_argument("--no-air-guard", action="store_true", help="не пропускать автостоп сразу после прыжка (Space)")
    comfort_grp.add_argument("--focus-check", action="store_true", help="включить автопаузу вне окна CS:GO (kdotool / hyprctl / swaymsg / niri / xprop)")
    comfort_grp.add_argument("--no-focus-check", action="store_true", help="отключить проверку фокуса окна (по умолчанию выкл)")
    comfort_grp.add_argument("--no-notify", action="store_true", help="отключить системные уведомления (notify-send)")
    comfort_grp.add_argument("--sound", action="store_true", help="короткий сигнал терминала при переключении паузы (F8)")
    comfort_grp.add_argument("--no-config", action="store_true", help="не загружать и не сохранять автоконфиг")
    comfort_grp.add_argument("--show-config", action="store_true", help="показать текущий сохранённый автоконфиг и выйти")
    comfort_grp.add_argument("--save-config", action="store_true", help="сохранить текущие параметры в автоконфиг и выйти")
    comfort_grp.add_argument("--reset-config", action="store_true", help="удалить автоконфиг и выйти")

    dev_grp = parser.add_argument_group("устройства, клавиши и окружение Linux")
    dev_grp.add_argument("--env", choices=tuple(ENV_PROFILES.keys()), default=ENV_PROFILE, help=f"профиль окружения Linux ({ENV_PROFILE})")
    dev_grp.add_argument("--list-devices", action="store_true", help="диагностика системы и устройств")
    dev_grp.add_argument("--print-launch-options", action="store_true", help="команды udev и параметры запуска Steam")
    dev_grp.add_argument("--device", type=str, default=None, help="клавиатура вручную, напр. /dev/input/event3")
    dev_grp.add_argument("--all-keyboards", action="store_true", help="слушать все найденные реальные клавиатуры")
    dev_grp.add_argument("--mouse", type=str, default=None, help="мышь вручную, напр. /dev/input/event5")
    dev_grp.add_argument("--process", type=str, default=",".join(DEFAULT_PROCESS_NAMES), help="имена процессов через запятую")
    dev_grp.add_argument("--no-wait", action="store_true", help="не ждать запуска игры")
    dev_grp.add_argument("--dec-key", type=str, default=DEFAULT_DEC_KEY, help=f"уменьшить базу стопа ({DEFAULT_DEC_KEY} или none)")
    dev_grp.add_argument("--inc-key", type=str, default=DEFAULT_INC_KEY, help=f"увеличить базу стопа ({DEFAULT_INC_KEY} или none)")
    dev_grp.add_argument("--status-key", type=str, default=DEFAULT_STATUS_KEY, help=f"вывод статуса ({DEFAULT_STATUS_KEY} или none)")
    dev_grp.add_argument("--toggle-key", type=str, default=DEFAULT_TOGGLE_KEY, help=f"клавиша паузы ({DEFAULT_TOGGLE_KEY} или none)")
    dev_grp.add_argument("--profile-key", type=str, default=DEFAULT_PROFILE_KEY, help=f"пресет FPS ({DEFAULT_PROFILE_KEY} или none)")
    dev_grp.add_argument("--debug", action="store_true", help="подробный лог срабатываний и выстрелов")
    dev_grp.add_argument("--color", action="store_true", help="принудительно включить цвета ANSI")
    dev_grp.add_argument("--no-color", action="store_true", help="отключить цвета ANSI")
    dev_grp.add_argument("--theme", choices=tuple(THEMES.keys()), default=DEFAULT_THEME, help=f"цветовая тема интерфейса ({DEFAULT_THEME})")
    dev_grp.add_argument("--anim", action="store_true", help="принудительно показать анимацию запуска")
    dev_grp.add_argument("--no-anim", action="store_true", help="отключить анимацию запуска (статичный баннер)")
    dev_grp.add_argument("--no-banner", action="store_true", help="не печатать ASCII-баннер при запуске")

    spray_grp = parser.add_argument_group("простой сдвиг мыши (legacy, по умолчанию выключен)")
    spray_grp.add_argument("--spray", action="store_true", help="постоянный сдвиг мыши по ЛКМ (не RCS)")
    spray_grp.add_argument("--spray-y", type=int, default=DEFAULT_SPRAY_Y, help=f"пикселей вниз за тик ({DEFAULT_SPRAY_Y})")
    spray_grp.add_argument("--spray-x", type=int, default=DEFAULT_SPRAY_X, help=f"пикселей вбок за тик ({DEFAULT_SPRAY_X})")
    spray_grp.add_argument("--spray-ms", type=int, default=DEFAULT_SPRAY_MS, help=f"интервал тиков в мс ({DEFAULT_SPRAY_MS})")
    spray_grp.add_argument("--spray-delay", type=int, default=DEFAULT_SPRAY_DELAY, help=f"задержка старта в мс ({DEFAULT_SPRAY_DELAY})")

    parser.add_argument("--version", action="version", version=f"CS-GO AS {VERSION} [{_env_profile}] ({AUTHOR_URL})")
    return parser


def main() -> None:
    parser = build_parser()
    use_cfg = "--no-config" not in sys.argv and "--reset-config" not in sys.argv
    is_info_cmd = any(f in sys.argv for f in ("-h", "--help", "--version", "--list-devices", "--print-launch-options"))
    loaded_cfg: Dict[str, Any] = {}
    if use_cfg and not is_info_cmd:
        loaded_cfg = load_config(announce=False)
        parser_defaults = {k: v for k, v in loaded_cfg.items() if k != "fps_preset"}
        if parser_defaults:
            parser.set_defaults(**parser_defaults)

    args = parser.parse_args()
    argv_rest = sys.argv[1:]
    if "--focus-check" in argv_rest and "--no-focus-check" not in argv_rest:
        args.no_focus_check = False
    if "--no-focus-check" in argv_rest:
        args.focus_check = False
    if "--chat-guard" in argv_rest and "--no-chat-guard" not in argv_rest:
        args.no_chat_guard = False
    if "--no-chat-guard" in argv_rest:
        args.chat_guard = False
    if "--anim" in argv_rest and "--no-anim" not in argv_rest:
        args.no_anim = False

    init_colors(force_on=args.color, force_off=args.no_color)
    apply_theme(args.theme)
    apply_env(args.env)

    if args.show_config:
        if not args.no_banner:
            print_banner()
        print_config()
        return
    if args.reset_config:
        if not args.no_banner:
            print_banner()
        reset_config()
        return
    if args.list_devices:
        if not args.no_banner:
            print_banner()
        print_diagnostics()
        return
    if args.print_launch_options:
        if not args.no_banner:
            print_banner()
        print_launch_options()
        return

    if args.time < 15 or args.time > 250:
        parser.error("--time должен быть в диапазоне 15..250 мс")
    if args.min_time < 10 or args.min_time > args.max_time:
        parser.error("--min-time должен быть >= 10 и <= --max-time")
    if args.fps <= 0 or args.fps_min <= 0 or args.fps_floor <= 0:
        parser.error("--fps, --fps-min и --fps-floor должны быть > 0")

    try:
        parse_keycode(args.dec_key)
        parse_keycode(args.inc_key)
        parse_keycode(args.status_key)
        parse_keycode(args.toggle_key)
        parse_keycode(args.profile_key)
    except ValueError as exc:
        parser.error(str(exc))

    explicit_fps = any(
        a == flag or a.startswith(flag + "=")
        for a in argv_rest
        for flag in ("--fps-mode", "--fps")
    )

    if args.save_config:
        payload: Dict[str, Any] = {
            "time": args.time,
            "min_time": args.min_time,
            "max_time": args.max_time,
            "fps_mode": args.fps_mode,
            "fps": args.fps,
            "fps_min": args.fps_min,
            "fps_floor": args.fps_floor,
            "jitter": args.jitter,
            "fps_file": args.fps_file,
            "device": args.device,
            "mouse": args.mouse,
            "all_keyboards": args.all_keyboards,
            "no_velocity": args.no_velocity,
            "no_adaptive": args.no_adaptive,
            "no_double_tap": args.no_double_tap,
            "no_frame_snap": args.no_frame_snap,
            "no_stance_scale": args.no_stance_scale,
            "no_shoot_autostop": args.no_shoot_autostop,
            "no_shoot_repeat": args.no_shoot_repeat,
            "focus_check": bool(args.focus_check and not args.no_focus_check),
            "no_focus_check": False,
            "chat_guard": bool(args.chat_guard and not args.no_chat_guard),
            "no_chat_guard": False,
            "no_air_guard": args.no_air_guard,
            "no_notify": args.no_notify,
            "no_anim": args.no_anim,
            "sound": args.sound,
            "theme": args.theme,
        }
        if explicit_fps:
            payload["fps_preset"] = None
        if not args.no_banner:
            print_banner()
        if save_config(payload, replace=args.no_config):
            log(f"Конфиг сохранён: {style(get_config_path(), FG_CYAN)}", "CONFIG")
            return
        sys.exit(1)

    if not args.no_banner:
        if args.no_anim and not args.anim:
            print_banner()
        else:
            try:
                animate_banner(force=args.anim)
            except (KeyboardInterrupt, SystemExit):
                log("Остановлено пользователем.", "STOP")
                return

    if loaded_cfg:
        log(f"Загружен автоконфиг: {style(get_config_path(), DIM)}", "CONFIG")

    run(args, initial_fps_preset=None if explicit_fps else loaded_cfg.get("fps_preset"))


if __name__ == "__main__":
    main()
