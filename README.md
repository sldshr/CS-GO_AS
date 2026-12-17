# CS-GO AS (`v4.3.0`)

`by` [solidlink.devs.surf](https://solidlink.devs.surf)

Коллекция самостоятельных сборок **CS-GO AS v4.3.0** для **Linux** под разные окружения рабочего стола и дистрибутивы (Arch, Ubuntu/Debian, Fedora, openSUSE, Void и др.). В каждой папке лежат готовый `autostop_csgo.py`, отдельный `README.md` и `LICENSE` (MIT).

> **Про Windows и macOS:** версии для Windows и macOS **не включены** — портирование автоматизации ввода (`autostop` / `--spray`) на Windows (`SendInput`, системные хуки клавиатуры/мыши) и macOS не выполняется. При запуске на не-Linux системе скрипт аккуратно выводит сообщение об ошибке и завершается с кодом `1`.

---

## Выбор папки (Linux)

| Папка | Профиль | Для чего подходит | Проверка фокуса (`--focus-check`) |
|---|---|---|---|
| `linux/universal/` | `universal` | **Универсальная** — сама определяет DE/WM и дистрибутив | авто (`kdotool` / `hyprctl` / `swaymsg` / `niri` / `xprop` / `xdotool`) |
| `linux/kde-plasma/` | `kde` | KDE Plasma 5 / 6 (Wayland и X11) | Wayland: `kdotool` · X11: `xprop` / `xdotool` |
| `linux/gnome/` | `gnome` | GNOME Shell (Wayland и X11) | Wayland: пауза **F8** · X11: `xprop` / `xdotool` |
| `linux/hyprland-sway/` | `wlroots` | Hyprland, Sway, Niri (Wayland) | `hyprctl` / `swaymsg` / `niri` (встроены) |
| `linux/x11/` | `x11` | XFCE, i3, bspwm, Openbox, Cinnamon, MATE, LXQt | `xprop` / `xdotool` |

*(Отдельные папки под каждый дистрибутив не нужны — все 5 версий сами читают `/etc/os-release` и подставляют нужный пакетный менеджер: `pacman`, `apt`, `dnf`, `zypper`, `xbps-install` или `pip`.)*

---

## Что нового в `v4.3.0`

*(Ядро автостопа, 2D-физика, `VirtualKeyboard`, `VirtualMouse` и legacy `spray_worker` не изменялись — проверено по SHA-256 AST. АБХ, RCS и новых игровых макросов нет.)*

- **Отдельные папки под окружения Linux:** `universal`, `kde-plasma`, `gnome`, `hyprland-sway`, `x11` + флаг `--env` для ручного переключения профиля (не перезаписывает `~/.config/csgo_as/config.json`).
- **Автоопределение дистрибутива (`/etc/os-release`):** баннер, `--list-devices`, `--print-launch-options` и сообщение об отсутствии `evdev` больше не привязаны к Arch Linux — выводят команды для вашего дистрибутива.
- **Расширенная автопауза по фокусу (`--focus-check`, опционально):** добавлена поддержка **Hyprland** (`hyprctl`), **Sway** (`swaymsg`) и **Niri** (`niri`) через встроенный `json`, плюс понятное предупреждение для **GNOME Wayland**.
- **Мульти-дистрибутивная диагностика `VK_LAYER_MESA_overlay`:** проверка 64-bit и 32-bit библиотек по ELF-заголовку работает на Arch (`/usr/lib`, `/usr/lib32`), Debian/Ubuntu (`/usr/lib/x86_64-linux-gnu`, `/usr/lib/i386-linux-gnu`) и Fedora (`/usr/lib64`, `/usr/lib`).
- **Совместимость уведомлений (`notify-send`):** автоматический откат без флага `-r` на старых версиях `libnotify-bin` (например, Ubuntu 22.04 LTS).
- **Чистая проверка ОС:** при запуске на Windows/macOS скрипт выходит с понятным сообщением до импорта Linux-модулей (`fcntl`, `grp`, `pwd`, `evdev`).
- **Строка `Окружение` в карточке `[ СЕССИЯ ]`** и обновлённый нижний тег баннера (`EVDEV // WAYLAND` / `X11` / `LINUX`).
- Сохранены все возможности `v4.2.0` (4 цветовые темы, пассивная статистика FPS с `1%-low` и спарклайном, карточки `[ СЕССИЯ ]` / `[ СТАТУС ]` / `[ ИТОГ СЕССИИ ]` / `[ КОНФИГ ]`, `--show-config`, 24/7 автоперезапуск, анимация запуска, 0 комментариев в коде).

---

## Быстрый старт

```bash
cd linux/universal   # или выберите нужную папку DE выше
chmod +x autostop_csgo.py
python3 autostop_csgo.py --print-launch-options
python3 autostop_csgo.py --list-devices
python3 autostop_csgo.py
```

---

## Лицензия

MIT — см. [LICENSE](LICENSE).
