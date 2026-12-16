#!/usr/bin/env python3

from __future__ import annotations

import argparse
import collections
import grp
import math
import os
import pwd
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

VERSION = "2.0.0"

DEFAULT_PROCESS_NAMES = ["csgo.exe", "csgo_linux64"]

DEFAULT_STOP_MS = 100
DEFAULT_MIN_STOP_MS = 28
DEFAULT_MAX_STOP_MS = 135
MIN_HELD_MS = 15.0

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
CROUCH_SCALE = 0.0
DIAGONAL_SCALE = 0.85

DEFAULT_SPRAY_Y = 4
DEFAULT_SPRAY_X = 0
DEFAULT_SPRAY_MS = 40
DEFAULT_SPRAY_DELAY = 90

DEFAULT_TOGGLE_KEY = "KEY_F8"
DEFAULT_PROFILE_KEY = "KEY_F9"
DEFAULT_STATUS_KEY = "KEY_F7"

VIRTUAL_KBD_NAME = "AutoStop Virtual Keyboard"
VIRTUAL_MOUSE_NAME = "AutoStop Virtual Mouse"

WRAPPER_EXECUTABLES = {
    "python", "python3", "python3.11", "python3.12", "python3.13", "python3.14",
    "sh", "bash", "zsh", "fish", "dash", "env",
    "proton", "reaper", "steam", "steam-runtime-launcher-service",
    "pressure-vessel-wrap", "pressure-vessel-adverb", "pv-bwrap", "pv-adverb", "bwrap",
    "srt-bwrap", "gamemoderun", "mangohud", "gamescope", "nice", "ionice", "taskset",
    "sudo", "grep", "rg", "pgrep", "pkill", "gdb", "strace",
}

IGNORED_DEVICE_TOKENS = (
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

try:
    from evdev import InputDevice, UInput, ecodes, list_devices
    from evdev.uinput import UInputError
except ImportError:
    print("[!] Не найден модуль python-evdev.")
    print("    Установи на Arch Linux:  sudo pacman -S python-evdev")
    sys.exit(1)


KEY_W = ecodes.KEY_W
KEY_A = ecodes.KEY_A
KEY_S = ecodes.KEY_S
KEY_D = ecodes.KEY_D
KEY_LEFTSHIFT = ecodes.KEY_LEFTSHIFT
KEY_RIGHTSHIFT = ecodes.KEY_RIGHTSHIFT
KEY_LEFTCTRL = ecodes.KEY_LEFTCTRL
KEY_RIGHTCTRL = ecodes.KEY_RIGHTCTRL

MOVEMENT_CODES = (KEY_W, KEY_A, KEY_S, KEY_D)
CODE_LABEL = {
    KEY_W: "W",
    KEY_A: "A",
    KEY_S: "S",
    KEY_D: "D",
}
OPPOSITE_CODE = {
    KEY_A: KEY_D,
    KEY_D: KEY_A,
    KEY_W: KEY_S,
    KEY_S: KEY_W,
}
AXIS_OF_CODE = {
    KEY_A: "h",
    KEY_D: "h",
    KEY_W: "v",
    KEY_S: "v",
}
PERP_CODES = {
    KEY_A: (KEY_W, KEY_S),
    KEY_D: (KEY_W, KEY_S),
    KEY_W: (KEY_A, KEY_D),
    KEY_S: (KEY_A, KEY_D),
}

SHIFT_CODES = (KEY_LEFTSHIFT, KEY_RIGHTSHIFT)
CTRL_CODES = (KEY_LEFTCTRL, KEY_RIGHTCTRL)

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

_log_lock = threading.Lock()


def log(msg: str) -> None:
    with _log_lock:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def resolve_real_user() -> Tuple[str, int, str]:
    sudo_user = os.environ.get("SUDO_USER")
    if os.getuid() == 0 and sudo_user:
        try:
            pw = pwd.getpwnam(sudo_user)
            return pw.pw_name, pw.pw_uid, pw.pw_dir
        except KeyError:
            pass
    try:
        pw = pwd.getpwuid(os.getuid())
        return pw.pw_name, pw.pw_uid, pw.pw_dir
    except KeyError:
        return os.environ.get("USER", "?"), os.getuid(), os.path.expanduser("~")


def get_active_groups() -> List[str]:
    names: List[str] = []
    seen: Set[int] = set()
    gids = [os.getgid(), *os.getgroups()]
    for gid in gids:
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
    if path == "~":
        return resolve_real_user()[2]
    if path.startswith("~/"):
        return os.path.join(resolve_real_user()[2], path[2:])
    return os.path.expanduser(path)


def default_fps_candidates() -> List[str]:
    _, _, home = resolve_real_user()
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
    paths = sorted(list_devices())
    if verbose:
        print(f"Найдено устройств ввода: {len(paths)}")
        print("-" * 78)

    for path in paths:
        try:
            dev = InputDevice(path)
        except PermissionError:
            results.append(DeviceInfo(path, "?", "", 0, 0, 0, 0, False, False, True, -1, -1, "PermissionError"))
            if verbose:
                print(f"{path}: НЕТ ДОСТУПА (PermissionError)")
            continue
        except OSError as exc:
            results.append(DeviceInfo(path, "?", "", 0, 0, 0, 0, False, False, True, -1, -1, str(exc)))
            if verbose:
                print(f"{path}: ошибка открытия: {exc}")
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
                    tags.append(f"КЛАВИАТУРА(score={kbd_score})")
                if is_mouse and not is_ignored:
                    tags.append(f"МЫШЬ(score={mouse_score})")
                if is_touchpad:
                    tags.append("ТАЧПАД")
                if is_ignored:
                    tags.append("ПРОПУСК")
                print(f"{path}: {name}  [WASD:{wasd}/4 A-Z:{alpha}/26] {' '.join(tags)}")
        except OSError as exc:
            _close_quietly(dev)
            results.append(DeviceInfo(path, "?", "", 0, 0, 0, 0, False, False, True, -1, -1, str(exc)))
            if verbose:
                print(f"{path}: ошибка чтения возможностей: {exc}")

    if verbose:
        print("-" * 78)
    return results


def find_keyboards(forced_path: Optional[str] = None, all_keyboards: bool = False) -> List[InputDevice]:
    if forced_path:
        try:
            dev = InputDevice(forced_path)
            log(f"Клавиатура задана вручную: {dev.name} ({forced_path})")
            return [dev]
        except PermissionError:
            print(f"[!] Нет доступа к {forced_path}. Проверь группу input или запусти с sudo.")
            return []
        except OSError as exc:
            print(f"[!] Не удалось открыть {forced_path}: {exc}")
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
        log(f"Клавиатура найдена: {r.name} ({r.path})")
    if not all_keyboards and len(candidates) > 1:
        others = ", ".join(f"{r.name} ({r.path})" for r in candidates[1:4])
        log(f"Другие клавиатуры: {others} (если нужна другая: --device или --all-keyboards)")

    return [r.dev for r in chosen_infos if r.dev is not None]


def find_mouse(forced_path: Optional[str] = None) -> Optional[InputDevice]:
    if forced_path:
        try:
            dev = InputDevice(forced_path)
            log(f"Мышь задана вручную: {dev.name} ({forced_path})")
            return dev
        except (PermissionError, OSError) as exc:
            log(f"[!] Не удалось открыть мышь {forced_path}: {exc}")
            return None

    results = scan_devices(verbose=False)
    candidates = [r for r in results if r.error is None and r.dev is not None and r.mouse_score > 0]
    candidates.sort(key=lambda r: (-r.mouse_score, r.path))

    chosen = candidates[0] if candidates else None
    for r in results:
        if r is not chosen:
            _close_quietly(r.dev)

    if chosen is None or chosen.dev is None:
        log("Мышь не найдена — ЛКМ-автостоп и спрей-контролл будут отключены")
        return None

    log(f"Мышь найдена: {chosen.name} ({chosen.path})")
    return chosen.dev


def check_mesa_overlay_installed() -> Tuple[bool, bool]:
    has_json = os.path.exists("/usr/share/vulkan/explicit_layer.d/VkLayer_MESA_overlay.json")
    has_64 = os.path.exists("/usr/lib/libVkLayer_MESA_overlay.so")
    has_32 = os.path.exists("/usr/lib32/libVkLayer_MESA_overlay.so")
    return (has_json and has_64), has_32


def print_diagnostics() -> None:
    real_user, real_uid, real_home = resolve_real_user()
    active_groups = get_active_groups()
    configured_groups = get_configured_groups(real_user)
    session_type = os.environ.get("XDG_SESSION_TYPE", "неизвестно")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "неизвестно")

    print(f"=== Диагностика AutoStop v{VERSION} (Arch Linux / KDE Plasma 6) ===")
    print(f"Пользователь: {real_user} (реальный uid={real_uid}, euid процесса={os.geteuid()})")
    print(f"Сессия: {desktop} / {session_type}")
    print(f"Активные группы процесса: {active_groups}")
    if os.geteuid() != 0 and "input" not in active_groups:
        if "input" in configured_groups:
            print("  [!] Группа 'input' уже добавлена в /etc/group, но ещё НЕ активна в сессии —")
            print("      выйди из KDE Plasma и зайди заново (или перезагрузи ПК).")
        else:
            print("  [!] Нет группы 'input'! Выполни: sudo usermod -aG input $USER и перезайди.")

    uinput_exists = os.path.exists("/dev/uinput")
    uinput_rw = os.access("/dev/uinput", os.R_OK | os.W_OK) if uinput_exists else False
    print(f"/dev/uinput: существует={uinput_exists}, чтение/запись={uinput_rw}")
    if not uinput_exists:
        print("  [!] Загрузи модуль ядра: sudo modprobe uinput")
    elif not uinput_rw:
        print("  [!] Нет прав на /dev/uinput. Настрой udev-правило (--print-launch-options) или запусти с sudo.")

    has_64, has_32 = check_mesa_overlay_installed()
    print(f"VK_LAYER_MESA_overlay: 64-bit={has_64}, 32-bit={has_32} (нужен для точного live-FPS в Proton)")
    if not (has_64 and has_32):
        print("  [i] Опционально для точного FPS: sudo pacman -S vulkan-mesa-layers lib32-vulkan-mesa-layers")

    print(f"PSI (/proc/pressure/cpu): {os.path.exists('/proc/pressure/cpu')}")
    print(f"kdotool (фокус Wayland): {shutil.which('kdotool') or 'не установлен'}")
    print(f"xprop (фокус X11):       {shutil.which('xprop') or 'не установлен'}")
    print(f"Путь live-FPS по умолчанию: {os.path.join(real_home, '.cache', 'csgo_fps.txt')}")
    print()

    results = scan_devices(verbose=True)
    kbds = [r for r in results if r.error is None and r.kbd_score > 0]
    mice = [r for r in results if r.error is None and r.mouse_score > 0]
    for r in results:
        _close_quietly(r.dev)

    print()
    if kbds:
        print(f"[OK] Подходящих клавиатур: {len(kbds)}")
    else:
        print("[!] Подходящая клавиатура не найдена/недоступна. Проверь права или запусти с sudo.")
    print(f"[{'OK' if mice else 'i'}] Подходящих мышей: {len(mice)}")

    pid = find_game_process(DEFAULT_PROCESS_NAMES)
    if pid is not None:
        print(f"[OK] Игра уже запущена (PID={pid})")
    else:
        print(f"[i] Игра ({', '.join(DEFAULT_PROCESS_NAMES)}) сейчас не запущена.")


def print_launch_options() -> None:
    print("=== Настройка прав без sudo (Arch Linux / KDE Plasma 6) ===")
    print('sudo pacman -S python-evdev')
    print('sudo usermod -aG input "$USER"')
    print("echo 'uinput' | sudo tee /etc/modules-load.d/uinput.conf")
    print("""echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/99-uinput-input.rules""")
    print("sudo modprobe uinput && sudo udevadm control --reload-rules && sudo udevadm trigger /dev/uinput")
    print("# После этого выйди из KDE Plasma и зайди заново (или перезагрузи ПК).")
    print()
    print("=== Точный live-FPS в Steam (опционально, но даёт лучшую точность на просадках) ===")
    print("1) Установи пакеты (должен быть включён [multilib] в /etc/pacman.conf):")
    print("   sudo pacman -S vulkan-mesa-layers lib32-vulkan-mesa-layers")
    print()
    print("2) В Steam -> CS:GO -> Свойства -> Параметры запуска (Proton/DXVK или -vulkan):")
    print("   VK_INSTANCE_LAYERS=VK_LAYER_MESA_overlay VK_LAYER_MESA_OVERLAY_CONFIG=fps=1,frame_timing=0,device=0,format=0,no_display=1,fps_sampling_period=100,output_file=$HOME/.cache/csgo_fps.txt %command%")
    print("   (Не совмещай с MANGOHUD=1 одновременно. Чтобы видеть счётчик, замени no_display=1 на no_display=0.)")
    print()
    print("   Для OpenGL (нативный csgo_linux64 без -vulkan или PROTON_USE_WINED3D=1):")
    print("   mkdir -p ~/.cache/csgo_hud")
    print("   GALLIUM_HUD=fps GALLIUM_HUD_PERIOD=0.15 GALLIUM_HUD_DUMP_DIR=$HOME/.cache/csgo_hud %command%")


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
        state = fields[0]
        starttime = int(fields[19])
        return state, starttime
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
    log(f"Жду запуска {label} ...")
    while True:
        pid = find_game_process(target_names)
        if pid is not None:
            info = _read_proc_stat_info(pid)
            st = info[1] if info else None
            log(f"Игра найдена (PID: {pid})")
            return pid, st
        time.sleep(1.0)


GAME_WINDOW_TOKENS = ("csgo", "steam_app_730", "counter-strike", "gamescope")


class FocusChecker:
    def __init__(self, enabled: bool = False, interval_sec: float = 0.8) -> None:
        self.enabled = enabled
        self.interval_sec = interval_sec
        self._last_check = 0.0
        self._focused = True
        self._failures = 0
        self._backend: Optional[str] = None

        if not enabled:
            return

        session = os.environ.get("XDG_SESSION_TYPE", "").lower()
        if session == "wayland" or os.environ.get("WAYLAND_DISPLAY"):
            if shutil.which("kdotool"):
                self._backend = "kdotool"
            else:
                log("[!] --focus-check: на Wayland нужен kdotool (установи из AUR), проверка фокуса отключена.")
                self.enabled = False
        else:
            if shutil.which("xprop"):
                self._backend = "xprop"
            elif shutil.which("xdotool"):
                self._backend = "xdotool"
            else:
                log("[!] --focus-check: на X11 нужен xprop или xdotool, проверка фокуса отключена.")
                self.enabled = False

        if self.enabled and self._backend == "kdotool" and os.geteuid() == 0:
            log("[!] --focus-check: запуск под sudo может мешать kdotool обращаться к KWin D-Bus; "
                "при ошибках проверка отключится автоматически.")
        elif self.enabled:
            log(f"Проверка фокуса окна активна (backend: {self._backend}, интервал {interval_sec:.1f}с)")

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

    def is_game_focused(self, now: float) -> bool:
        if not self.enabled or self._backend is None:
            return True
        if now - self._last_check < self.interval_sec:
            return self._focused
        self._last_check = now

        out: Optional[str] = None
        if self._backend == "kdotool":
            out = self._run_cmd(["kdotool", "getactivewindow", "getwindowclassname"])
        elif self._backend == "xprop":
            root = self._run_cmd(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
            if root and "#" in root:
                wid = root.split("#", 1)[1].strip().split(",")[0].strip()
                if wid and wid != "0x0":
                    out = self._run_cmd(["xprop", "-id", wid, "WM_CLASS", "WM_NAME"])
                else:
                    out = ""
        elif self._backend == "xdotool":
            out = self._run_cmd(["xdotool", "getactivewindow", "getwindowclassname"])

        if out is None:
            self._failures += 1
            if self._failures >= 4:
                log("[!] Проверка фокуса окна не отвечает — отключаю (fail-open), используй F8 для паузы.")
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

    def _parse_header(self, line: str, path: str) -> bool:
        stripped = line.strip()
        if not stripped:
            return False
        if not any(ch.isalpha() for ch in stripped):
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
        if not self._has_header and self._parse_header(stripped, path):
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
            if len(parts) > self._cols_expected and self._cols_expected > 0:
                from_end = self._cols_expected - 1 - self._fps_col
                idx = len(parts) - 1 - from_end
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
            if self._ft_is_us or raw_val > 500.0:
                ms = raw_val / 1000.0
            else:
                ms = raw_val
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
                self._parse_header(first_line, path)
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
                line = f.readline()
            parts = line.split()
            if len(parts) < 5 or parts[0] != "cpu":
                return None
            vals = [int(x) for x in parts[1:]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            total = sum(vals)
            return idle, total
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

    def cycle_preset(self) -> str:
        with self._lock:
            self._preset_idx = (self._preset_idx + 1) % len(self.PRESETS)
            val = self.PRESETS[self._preset_idx]
            if val is None:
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

    def _announce_if_changed(self, key: str, msg: str) -> None:
        if key != self._last_announced_source:
            self._last_announced_source = key
            log(msg)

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
            preset_fps = self.PRESETS[self._preset_idx]
            if preset_fps is not None:
                return self._snapshot

        use_telemetry = self.mode in ("auto", "telemetry")
        if use_telemetry:
            samples = self._tailer.poll(self.candidates, now_mono, now_wall)
            if samples:
                with self._lock:
                    for fps in samples[-15:]:
                        clamped_fps = max(self.fps_floor, fps)
                        ft = 1000.0 / clamped_fps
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
                    self._announce_if_changed(
                        f"tel:{src_path}",
                        f"FPS-телеметрия активна: {src_path} (сейчас {last_fps:.1f} FPS)",
                    )
                    return self._snapshot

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
                self._announce_if_changed(
                    "fixed",
                    f"Режим FPS: фиксированный {self.nominal_fps:.0f} FPS (джиттер {self.base_jitter_ms:.1f} мс)",
                )
                return self._snapshot

        if self.mode in ("auto", "load", "telemetry"):
            if now_mono - self._last_load_sample >= 0.18 or self._last_load_sample == 0.0:
                self._last_load_sample = now_mono
                pressure, extra_jitter = self._load.sample(now_mono, sleep_drift_ms)
                est_fps = self.nominal_fps - pressure * (self.nominal_fps - self.fps_min)
                est_fps = max(self.fps_floor, est_fps)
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
                    if self.mode == "telemetry":
                        self._announce_if_changed(
                            "tel-wait",
                            "Файл FPS-телеметрии не обновляется — жду его (временно работает оценка по нагрузке).",
                        )
                    else:
                        self._announce_if_changed(
                            "load",
                            f"Режим FPS: оценка по нагрузке ({self.fps_min:.0f}..{self.nominal_fps:.0f} FPS). "
                            "Для точного live-FPS добавь VK_LAYER_MESA_overlay (--print-launch-options).",
                        )
                    return self._snapshot

        return self.snapshot()


@dataclass(frozen=True)
class TapPlan:
    total_ms: int
    segments: Tuple[Tuple[int, int], ...]
    double_tap: bool
    reason: str = ""


class StopPlanner:
    def __init__(
        self,
        base_ms: int = DEFAULT_STOP_MS,
        min_ms: int = DEFAULT_MIN_STOP_MS,
        max_ms: int = DEFAULT_MAX_STOP_MS,
        adaptive: bool = True,
        double_tap: bool = True,
        frame_snap: bool = True,
        stance_scale: bool = True,
    ) -> None:
        self.base_ms = int(base_ms)
        self.min_ms = int(min_ms)
        self.max_ms = max(self.min_ms, int(max_ms))
        self.adaptive = adaptive
        self.double_tap = double_tap
        self.frame_snap = frame_snap
        self.stance_scale = stance_scale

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
        jitter = max(0.0, snap.jitter_ms)

        if ft >= 28.0 and held_ms < min(26.0, ft * 0.60):
            return None

        if already_braked_sec >= 0.12:
            return None

        if self.adaptive:
            frac = (1.0 - math.exp(-held_sec / ACCEL_TAU_SEC)) / ACCEL_NORM
            frac = clamp(frac, 0.18, 1.0)
        else:
            frac = 1.0

        if diagonal:
            frac *= DIAGONAL_SCALE
        if self.stance_scale and walking:
            frac *= WALK_SCALE
        if already_braked_sec > 0.0:
            frac *= clamp(1.0 - already_braked_sec / 0.12, 0.25, 1.0)

        target = self.base_ms * frac

        if ft > REF_FT_MS:
            target += 0.30 * (ft - REF_FT_MS)
        target += 0.25 * min(jitter, 20.0)

        floor_ms = max(self.min_ms, math.ceil(ft * 1.12 + 4.0))

        if self.frame_snap and ft >= 16.0:
            k = max(1, round(target / ft))
            snapped = k * ft + 3.0
            if abs(snapped - target) <= 0.60 * ft:
                target = snapped
            if target < self.base_ms * frac * 0.80 and (k + 1) * ft + 3.0 <= self.max_ms:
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


def _explain_uinput_error(exc: Exception) -> None:
    print(f"[!] Не удалось создать виртуальное устройство uinput: {exc}")
    if not os.path.exists("/dev/uinput"):
        print("    Модуль uinput не загружен: sudo modprobe uinput")
    else:
        print("    Нет прав на /dev/uinput. Для постоянной настройки выполни --print-launch-options")
        print("    Или временно: sudo chmod 660 /dev/uinput && sudo chgrp input /dev/uinput")


class VirtualKeyboard:
    def __init__(self) -> None:
        caps = {ecodes.EV_KEY: STANDARD_KBD_KEYS}
        try:
            self._ui = UInput(caps, name=VIRTUAL_KBD_NAME, bustype=ecodes.BUS_USB)
        except (PermissionError, OSError, UInputError) as exc:
            _explain_uinput_error(exc)
            raise
        self._lock = threading.Lock()
        self._owners: Dict[int, Set[str]] = {}
        self._closed = False

    def _emit_locked(self, events: Sequence[Tuple[int, int]]) -> None:
        if self._closed or not events:
            return
        try:
            for code, val in events:
                self._ui.write(ecodes.EV_KEY, code, val)
            self._ui.syn()
        except OSError:
            self._closed = True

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
            if not self._closed:
                self._closed = True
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
                    log(msg_to_log)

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

    def trigger_release(
        self,
        released_code: int,
        held_sec: float,
        snap: FpsSnapshot,
        *,
        walking: bool = False,
        crouching: bool = False,
        diagonal: bool = False,
        already_braked_sec: float = 0.0,
    ) -> Optional[TapPlan]:
        plan = self.planner.plan(
            held_sec,
            snap,
            walking=walking,
            crouching=crouching,
            diagonal=diagonal,
            already_braked_sec=already_braked_sec,
        )
        if plan is None:
            return None
        opp = OPPOSITE_CODE[released_code]
        axis = AXIS_OF_CODE[released_code]
        msg = ""
        if self.debug:
            kind = (
                f"2-тап {plan.segments[0][0]}+{plan.segments[1][0]}"
                if plan.double_tap
                else "1-тап"
            )
            msg = (
                f"  -> autostop: {CODE_LABEL[released_code]} ({held_sec:.2f}с) -> "
                f"{CODE_LABEL[opp]} {plan.total_ms} мс [{kind} | "
                f"fps={snap.fps_eff:.1f} ft={snap.ft_eff_ms:.1f}±{snap.jitter_ms:.1f}мс src={snap.source}]"
            )
        self._axes[axis].schedule(opp, plan, msg)
        return plan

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
                msg = (
                    f"  -> shoot-tap: {CODE_LABEL[opp]} {plan.total_ms} мс "
                    f"[fps={snap.fps_eff:.1f} src={snap.source}]"
                )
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
    lmb_held: threading.Event,
) -> None:
    now = time.monotonic()
    for c in MOVEMENT_CODES:
        state[c] = False
        press_time[c] = 0.0
    for c in (*SHIFT_CODES, *CTRL_CODES):
        mods[c] = False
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
    if mouse is not None:
        try:
            if ecodes.BTN_LEFT in mouse.active_keys():
                lmb_held.set()
            else:
                lmb_held.clear()
        except OSError:
            lmb_held.clear()


def _format_status(snap: FpsSnapshot, planner: StopPlanner, paused: bool) -> str:
    sample_plan = planner.plan(ACCEL_FULL_SEC, snap)
    ms_str = f"{sample_plan.total_ms} мс" if sample_plan else "выкл"
    p_str = " [ПАУЗА]" if paused else ""
    return (
        f"Статус{p_str}: src={snap.source} ({snap.detail}) | "
        f"FPS={snap.fps_instant:.1f} (эфф. {snap.fps_eff:.1f}) | "
        f"ft={snap.ft_eff_ms:.1f}±{snap.jitter_ms:.1f} мс | полный стоп ≈ {ms_str}"
    )


def run(args: argparse.Namespace) -> None:
    toggle_code = parse_keycode(args.toggle_key)
    profile_code = parse_keycode(args.profile_key)
    status_code = parse_keycode(args.status_key)
    process_names = [p.strip() for p in args.process.split(",") if p.strip()] or list(DEFAULT_PROCESS_NAMES)

    if args.spray_ms < 5:
        log("[!] --spray-ms не может быть меньше 5 мс, установлено 5.")
        args.spray_ms = 5

    def _handle_signal(signum: int, _frame: object) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    keyboards = find_keyboards(args.device, all_keyboards=args.all_keyboards)
    if not keyboards:
        print()
        print_diagnostics()
        print("\nИсправь права (см. --print-launch-options) и запусти снова.")
        sys.exit(1)

    need_mouse = (not args.no_shoot_autostop) or args.spray
    mouse = find_mouse(args.mouse) if need_mouse else None

    planner = StopPlanner(
        base_ms=args.time,
        min_ms=args.min_time,
        max_ms=args.max_time,
        adaptive=not args.no_adaptive,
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
    focus = FocusChecker(enabled=args.focus_check)

    try:
        while True:
            if args.no_wait:
                pid = None
                pid_start = None
                log("Режим --no-wait: запуск без ожидания процесса игры.")
            else:
                pid, pid_start = wait_for_game(process_names)

            try:
                vkbd = VirtualKeyboard()
            except Exception:
                sys.exit(1)

            vmouse: Optional[VirtualMouse] = None
            if args.spray:
                try:
                    vmouse = VirtualMouse()
                except Exception:
                    vkbd.close()
                    sys.exit(1)

            time.sleep(0.25)
            log(
                f"Виртуальные устройства готовы: клавиатура (ID_INPUT_KEYBOARD)"
                f"{' + мышь (ID_INPUT_MOUSE)' if vmouse else ''}"
            )

            engine = AutoStopEngine(vkbd, planner, debug=args.debug)
            tracker.start(pid)

            state: Dict[int, bool] = {c: False for c in MOVEMENT_CODES}
            press_time: Dict[int, float] = {c: 0.0 for c in MOVEMENT_CODES}
            shoot_brake_start: Dict[int, float] = {c: 0.0 for c in MOVEMENT_CODES}
            mods: Dict[int, bool] = {c: False for c in (*SHIFT_CODES, *CTRL_CODES)}
            lmb_held = threading.Event()
            paused_ev = threading.Event()
            manual_paused = False
            focus_paused = False

            _seed_device_states(keyboards, mouse, state, press_time, mods, lmb_held)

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
                    f"Спрей-контролл ВКЛ: X={args.spray_x} Y={args.spray_y} "
                    f"каждые {args.spray_ms} мс, задержка {args.spray_delay} мс"
                )

            def sync_paused() -> None:
                should_pause = manual_paused or focus_paused
                if should_pause and not paused_ev.is_set():
                    paused_ev.set()
                    engine.cancel_all()
                elif not should_pause and paused_ev.is_set():
                    paused_ev.clear()
                    _seed_device_states(keyboards, mouse, state, press_time, mods, lmb_held)

            def sync_shoot_hold(now: float) -> None:
                if args.no_shoot_autostop or args.no_shoot_repeat or paused_ev.is_set() or not lmb_held.is_set():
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

            hotkeys = []
            if toggle_code is not None:
                hotkeys.append(f"{args.toggle_key}=пауза")
            if profile_code is not None:
                hotkeys.append(f"{args.profile_key}=пресет FPS")
            if status_code is not None:
                hotkeys.append(f"{args.status_key}=статус")

            shoot_desc = "нет"
            if not args.no_shoot_autostop and mouse is not None:
                shoot_desc = "hold" if not args.no_shoot_repeat else "1-тап"

            fps_desc = (
                f"{tracker.nominal_fps:.0f}"
                if args.fps_mode == "fixed" or tracker.fps_min >= tracker.nominal_fps
                else f"{tracker.fps_min:.0f}..{tracker.nominal_fps:.0f}"
            )
            log(
                f"AutoStop v{VERSION} активен | база {args.time} мс [{args.min_time}..{args.max_time}] | "
                f"fps-mode={args.fps_mode} ({fps_desc}) | "
                f"frame-snap={'да' if not args.no_frame_snap else 'нет'} | "
                f"ЛКМ-стоп={shoot_desc} | "
                f"клавиши: {', '.join(hotkeys) if hotkeys else 'нет'} | Ctrl+C — выход"
            )

            last_rescan = 0.0
            last_fps_log = 0.0
            last_alive_check = 0.0

            try:
                while True:
                    now = time.monotonic()
                    if pid is not None and now - last_alive_check >= 0.4:
                        last_alive_check = now
                        if not process_alive(pid, pid_start):
                            break

                    if focus.enabled:
                        is_foc = focus.is_game_focused(now)
                        if not is_foc and not focus_paused:
                            focus_paused = True
                            sync_paused()
                            if args.debug:
                                log("Фокус ушёл с окна игры — автопауза.")
                        elif is_foc and focus_paused:
                            focus_paused = False
                            sync_paused()
                            if args.debug:
                                log("Фокус вернулся на окно игры — продолжаю.")

                    if args.fps_log and now - last_fps_log >= 2.0:
                        last_fps_log = now
                        log(_format_status(tracker.snapshot(), planner, paused_ev.is_set()))

                    if (not keyboards or (need_mouse and mouse is None)) and now - last_rescan >= 2.5:
                        last_rescan = now
                        if not keyboards:
                            keyboards = find_keyboards(args.device, all_keyboards=args.all_keyboards)
                            if keyboards:
                                _seed_device_states(keyboards, mouse, state, press_time, mods, lmb_held)
                        if need_mouse and mouse is None:
                            mouse = find_mouse(args.mouse)
                            if mouse is not None:
                                _seed_device_states(keyboards, mouse, state, press_time, mods, lmb_held)

                    devices: List[InputDevice] = list(keyboards) + ([mouse] if mouse is not None else [])
                    if not devices:
                        time.sleep(0.1)
                        continue

                    try:
                        ready, _, _ = select.select(devices, [], [], 0.05)
                    except (OSError, ValueError):
                        time.sleep(0.05)
                        continue

                    if not ready:
                        continue

                    for dev in ready:
                        try:
                            events = list(dev.read())
                        except BlockingIOError:
                            continue
                        except OSError as exc:
                            log(f"[!] Устройство отключилось ({getattr(dev, 'path', '?')}): {exc}")
                            _close_quietly(dev)
                            if dev in keyboards:
                                keyboards.remove(dev)
                            if dev is mouse:
                                mouse = None
                                lmb_held.clear()
                            engine.cancel_all()
                            for c in MOVEMENT_CODES:
                                state[c] = False
                                shoot_brake_start[c] = 0.0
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
                                        lmb_held.set()
                                        if not paused_ev.is_set() and not args.no_shoot_autostop:
                                            if args.no_shoot_repeat:
                                                held = [
                                                    c for c in MOVEMENT_CODES
                                                    if state[c] and not state[OPPOSITE_CODE[c]]
                                                ]
                                                engine.trigger_shoot_tap(held, tracker.snapshot())
                                            else:
                                                sync_shoot_hold(ev_now)
                                        if args.debug and vmouse is not None and not paused_ev.is_set():
                                            log("  -> spray: ЛКМ зажата")
                                    else:
                                        lmb_held.clear()
                                        sync_shoot_hold(ev_now)
                                        if args.debug and vmouse is not None and not paused_ev.is_set():
                                            log("  -> spray: ЛКМ отпущена")
                                continue

                            if val == 1:
                                if toggle_code is not None and code == toggle_code:
                                    manual_paused = not manual_paused
                                    sync_paused()
                                    log(f"AutoStop: {'ПАУЗА' if manual_paused else 'АКТИВЕН'}")
                                    continue
                                if profile_code is not None and code == profile_code:
                                    label = tracker.cycle_preset()
                                    log(f"Профиль FPS -> {label}")
                                    continue
                                if status_code is not None and code == status_code:
                                    log(_format_status(tracker.snapshot(), planner, paused_ev.is_set()))
                                    continue

                            if code in mods:
                                mods[code] = (val == 1)
                                continue

                            if code not in state:
                                continue

                            if val == 1:
                                state[code] = True
                                press_time[code] = ev_now
                                if not paused_ev.is_set():
                                    engine.cancel_axis(code)
                                    if lmb_held.is_set() and not args.no_shoot_autostop and not args.no_shoot_repeat:
                                        sync_shoot_hold(ev_now)
                            else:
                                was_pressed = state[code]
                                state[code] = False
                                braked_sec = 0.0
                                if shoot_brake_start[code] > 0.0:
                                    braked_sec = max(0.0, ev_now - shoot_brake_start[code])
                                    shoot_brake_start[code] = 0.0

                                if lmb_held.is_set() and not args.no_shoot_autostop and not args.no_shoot_repeat:
                                    sync_shoot_hold(ev_now)

                                if paused_ev.is_set() or not was_pressed:
                                    continue

                                opp_held = state[OPPOSITE_CODE[code]]
                                if opp_held:
                                    continue

                                held_sec = max(0.0, ev_now - press_time[code])
                                walking = any(mods[c] for c in SHIFT_CODES)
                                crouching = any(mods[c] for c in CTRL_CODES)
                                diagonal = any(state[c] for c in PERP_CODES[code])
                                engine.trigger_release(
                                    code,
                                    held_sec,
                                    tracker.snapshot(),
                                    walking=walking,
                                    crouching=crouching,
                                    diagonal=diagonal,
                                    already_braked_sec=braked_sec,
                                )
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

            if args.no_wait:
                break
            log("Игра закрылась. Снова жду запуск...")
    except (KeyboardInterrupt, SystemExit):
        log("Остановлено пользователем.")
    finally:
        for d in keyboards:
            _close_quietly(d)
        _close_quietly(mouse)
    log("Выход.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=f"AutoStop v{VERSION} для CS:GO Legacy (Arch Linux / KDE Plasma 6) "
                    "с адаптацией под неровный FPS и просадки."
    )
    parser.add_argument(
        "--time", type=int, default=DEFAULT_STOP_MS,
        help=f"базовая длительность полного контр-стрейфа в мс (по умолчанию {DEFAULT_STOP_MS})",
    )
    parser.add_argument(
        "--min-time", type=int, default=DEFAULT_MIN_STOP_MS,
        help=f"минимальная длительность тапа в мс (по умолчанию {DEFAULT_MIN_STOP_MS})",
    )
    parser.add_argument(
        "--max-time", type=int, default=DEFAULT_MAX_STOP_MS,
        help=f"максимальная длительность тапа в мс (по умолчанию {DEFAULT_MAX_STOP_MS})",
    )

    fps_grp = parser.add_argument_group("адаптация под FPS")
    fps_grp.add_argument(
        "--fps-mode", choices=("auto", "telemetry", "load", "fixed"), default="auto",
        help="источник FPS: auto (файл телеметрии -> оценка нагрузки), telemetry, load, fixed (по умолчанию auto)",
    )
    fps_grp.add_argument(
        "--fps", type=float, default=DEFAULT_FPS,
        help=f"номинальный FPS (по умолчанию {DEFAULT_FPS:.0f})",
    )
    fps_grp.add_argument(
        "--fps-min", type=float, default=DEFAULT_FPS_MIN,
        help=f"ожидаемый FPS на просадках в режиме load (по умолчанию {DEFAULT_FPS_MIN:.0f})",
    )
    fps_grp.add_argument(
        "--fps-floor", type=float, default=DEFAULT_FPS_FLOOR,
        help=f"нижний лимит FPS для расчётов (защита от 5 FPS при загрузке карты, по умолчанию {DEFAULT_FPS_FLOOR:.0f})",
    )
    fps_grp.add_argument(
        "--jitter", type=float, default=DEFAULT_JITTER_MS,
        help=f"базовый джиттер кадра в мс для режимов load/fixed (по умолчанию {DEFAULT_JITTER_MS})",
    )
    fps_grp.add_argument(
        "--fps-file", type=str, default=None,
        help="путь к файлу live-FPS (VK_LAYER_MESA_overlay / GALLIUM_HUD); в auto ищется сам",
    )
    fps_grp.add_argument(
        "--no-frame-snap", action="store_true",
        help="отключить выравнивание длительности тапа по границам кадров",
    )
    fps_grp.add_argument(
        "--fps-log", action="store_true",
        help="печатать текущий FPS и расчётную длительность стопа каждые 2 секунды",
    )

    behavior_grp = parser.add_argument_group("поведение автостопа")
    behavior_grp.add_argument("--no-adaptive", action="store_true", help="отключить адаптацию по времени удержания WASD")
    behavior_grp.add_argument("--no-double-tap", action="store_true", help="всегда использовать одиночный тап")
    behavior_grp.add_argument("--no-stance-scale", action="store_true", help="не учитывать Shift (шаг) и Ctrl (присяд)")
    behavior_grp.add_argument("--no-shoot-autostop", action="store_true", help="отключить автостоп при стрельбе (ЛКМ)")
    behavior_grp.add_argument("--no-shoot-repeat", action="store_true", help="ЛКМ-автостоп: один тап на клик вместо удержания")

    dev_grp = parser.add_argument_group("устройства и окружение KDE Plasma 6")
    dev_grp.add_argument("--list-devices", action="store_true", help="показать диагностику системы и устройств")
    dev_grp.add_argument("--print-launch-options", action="store_true", help="показать команды udev и параметры запуска Steam")
    dev_grp.add_argument("--device", type=str, default=None, help="клавиатура вручную, напр. /dev/input/event3")
    dev_grp.add_argument("--all-keyboards", action="store_true", help="слушать все найденные реальные клавиатуры")
    dev_grp.add_argument("--mouse", type=str, default=None, help="мышь вручную, напр. /dev/input/event5")
    dev_grp.add_argument(
        "--process", type=str, default=",".join(DEFAULT_PROCESS_NAMES),
        help=f"имена процессов игры через запятую (по умолчанию {','.join(DEFAULT_PROCESS_NAMES)})",
    )
    dev_grp.add_argument("--no-wait", action="store_true", help="активировать сразу, не дожидаясь запуска игры")
    dev_grp.add_argument(
        "--focus-check", action="store_true",
        help="автопауза при сворачивании окна CS:GO (нужен kdotool на Wayland или xprop/xdotool на X11)",
    )
    dev_grp.add_argument("--toggle-key", type=str, default=DEFAULT_TOGGLE_KEY, help=f"клавиша паузы ({DEFAULT_TOGGLE_KEY} или none)")
    dev_grp.add_argument("--profile-key", type=str, default=DEFAULT_PROFILE_KEY, help=f"переключение пресета FPS ({DEFAULT_PROFILE_KEY} или none)")
    dev_grp.add_argument("--status-key", type=str, default=DEFAULT_STATUS_KEY, help=f"вывод статуса ({DEFAULT_STATUS_KEY} или none)")
    dev_grp.add_argument("--debug", action="store_true", help="подробно логировать каждое срабатывание")

    spray_grp = parser.add_argument_group("спрей-контролл (по умолчанию выключен)")
    spray_grp.add_argument("--spray", action="store_true", help="включить простой сдвиг мыши по ЛКМ")
    spray_grp.add_argument("--spray-y", type=int, default=DEFAULT_SPRAY_Y, help=f"пикселей вниз за тик ({DEFAULT_SPRAY_Y})")
    spray_grp.add_argument("--spray-x", type=int, default=DEFAULT_SPRAY_X, help=f"пикселей вбок за тик ({DEFAULT_SPRAY_X})")
    spray_grp.add_argument("--spray-ms", type=int, default=DEFAULT_SPRAY_MS, help=f"интервал между тиками в мс ({DEFAULT_SPRAY_MS})")
    spray_grp.add_argument("--spray-delay", type=int, default=DEFAULT_SPRAY_DELAY, help=f"задержка перед стартом в мс ({DEFAULT_SPRAY_DELAY})")

    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_devices:
        print_diagnostics()
        return
    if args.print_launch_options:
        print_launch_options()
        return

    if args.time < 15 or args.time > 250:
        parser.error("--time должен быть в диапазоне 15..250 мс")
    if args.min_time < 10 or args.min_time > args.max_time:
        parser.error("--min-time должен быть >= 10 и <= --max-time")
    if args.fps <= 0 or args.fps_min <= 0 or args.fps_floor <= 0:
        parser.error("--fps, --fps-min и --fps-floor должны быть > 0")

    try:
        parse_keycode(args.toggle_key)
        parse_keycode(args.profile_key)
        parse_keycode(args.status_key)
    except ValueError as exc:
        parser.error(str(exc))

    run(args)


if __name__ == "__main__":
    main()
