# CS-GO AS (`v4.3.0`) — KDE Plasma 5 / 6

`by` [solidlink.devs.surf](https://solidlink.devs.surf)

Сборка для **Linux** · профиль **`kde`** (KDE Plasma 5/6 (Wayland и X11)).  
Предназначена для **CS:GO Legacy** (`csgo.exe` через Proton и нативный `csgo_linux64`).

> **Важно:** скрипт работает только на Linux через стандартные интерфейсы `evdev`/`uinput`. Он **не** читает и **не** изменяет память игры; RCS, АБХ, аимбота и триггербота нет. Флаг `--spray` сохранён без изменений для совместимости с исходным скриптом (постоянный сдвиг мыши, по умолчанию выключен). Внешняя автоматизация ввода запрещена на большинстве онлайн-серверов — используйте только офлайн или там, где макросы явно разрешены.

---

## Особенности KDE Plasma 5 / 6

- **Автопауза по фокусу (`--focus-check`, опционально):**
  - **Wayland:** использует `kdotool` (Arch: `yay -S kdotool`; другие дистрибутивы: `cargo install kdotool`). Запускайте скрипт от обычного пользователя (через группу `input` + `udev`), а не через `sudo`, чтобы `kdotool` видел KWin D-Bus.
  - **X11:** использует `xprop` или `xdotool`.
- **Уведомления:** работают через встроенные уведомления KDE Plasma (`notify-send`, пакет `libnotify` / `libnotify-bin`).
- **Терминал:** в **Konsole** поддерживаются все 4 темы (256-цветный градиент), анимация запуска и кликабельная ссылка OSC 8 (`Ctrl+Click`).
- **Плавность CS:GO на KDE Plasma 6 (Wayland):** в *Параметры системы → Дисплей и монитор* можно включить **Разрешить тиринг в полноэкранных окнах** (снижает задержку ввода при поддержке драйвера).

---

## Установка

### 1. Установите `python-evdev`

| Дистрибутив | Команда |
|---|---|
| Arch / Manjaro / CachyOS / EndeavourOS | `sudo pacman -S python-evdev` |
| Ubuntu / Debian / Mint / Pop!_OS | `sudo apt install python3-evdev` |
| Fedora / Nobara / Bazzite | `sudo dnf install python3-evdev` |
| openSUSE | `sudo zypper install python3-evdev` |
| Void Linux | `sudo xbps-install -S python3-evdev` |
| Другие (pip) | `python3 -m pip install --user evdev` |

### 2. Настройте права (для запуска без `sudo`)

```bash
sudo usermod -aG input "$USER"
echo 'uinput' | sudo tee /etc/modules-load.d/uinput.conf
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/99-uinput-input.rules
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger /dev/uinput
```

**Выйдите из сессии и зайдите заново** (или перезагрузите ПК), чтобы группа `input` активировалась.

### 3. Проверьте диагностику

```bash
chmod +x autostop_csgo.py
python3 autostop_csgo.py --list-devices
```

---

## Запуск

```bash
python3 autostop_csgo.py
```

С выбором цветовой темы (`cyan`, `emerald`, `amber`, `violet`) и логом FPS:

```bash
python3 autostop_csgo.py --theme emerald --fps-log
```

Показать готовые команды настройки для вашего дистрибутива:

```bash
python3 autostop_csgo.py --print-launch-options
```

---

## Горячие клавиши

| Клавиша | Действие |
|---|---|
| **F5** | Уменьшить базу стопа на `5 мс` (автосохранение) |
| **F6** | Увеличить базу стопа на `5 мс` (автосохранение) |
| **F7** | Карточка `[ СТАТУС ]` со спарклайном FPS + системное уведомление |
| **F8** | Пауза / возобновление (также снимает паузу чата/консоли) |
| **F9** | Пресет FPS: `AUTO → 60 → 45 → 30 → AUTO` (автосохранение) |
| **Ctrl+C** | Корректный выход (все виртуальные клавиши отпускаются) |

---

## Точный live-FPS в Steam (опционально)

### Proton / DXVK (`csgo.exe`) или нативный `-vulkan`

Установите слой Mesa Vulkan overlay (64-bit и 32-bit):
- Arch: `sudo pacman -S vulkan-mesa-layers lib32-vulkan-mesa-layers`
- Ubuntu / Debian: `sudo apt install mesa-vulkan-drivers mesa-vulkan-drivers:i386`
- Fedora: `sudo dnf install mesa-vulkan-drivers.x86_64 mesa-vulkan-drivers.i686`

В **Steam → CS:GO → Свойства → Параметры запуска**:
```bash
VK_INSTANCE_LAYERS=VK_LAYER_MESA_overlay VK_LAYER_MESA_OVERLAY_CONFIG=fps=1,frame_timing=0,device=0,format=0,no_display=1,fps_sampling_period=100,output_file=$HOME/.cache/csgo_fps.txt %command%
```
*(Не совмещайте с `MANGOHUD=1`. Для видимого счётчика замените `no_display=1` на `no_display=0`.)*

### OpenGL (нативный без `-vulkan` или `PROTON_USE_WINED3D=1`)

```bash
mkdir -p ~/.cache/csgo_hud
```
```bash
GALLIUM_HUD=fps GALLIUM_HUD_PERIOD=0.15 GALLIUM_HUD_DUMP_DIR=$HOME/.cache/csgo_hud %command%
```

---

## Основные аргументы CLI

| Флаг | По умолчанию | Описание |
|---|---|---|
| `--env PROFILE` | из папки | Профиль окружения: `universal`, `kde`, `gnome`, `wlroots`, `x11` |
| `--time N` | `105` | Базовая длительность стопа (мс) |
| `--min-time / --max-time` | `28 / 140` | Минимум и максимум длительности (мс) |
| `--fps-mode M` | `auto` | `auto`, `telemetry`, `load`, `fixed` |
| `--fps N` / `--fps-min N` | `60 / 32` | Номинальный FPS и нижний FPS в режиме `load` |
| `--fps-floor N` | `20` | Нижний предел расчётов |
| `--fps-file PATH` | авто | Явный путь к файлу live-FPS |
| `--focus-check` / `--no-focus-check` | выкл | Автопауза вне окна CS:GO |
| `--chat-guard` / `--no-chat-guard` | выкл | Автопауза по `Y`/`U`/`~` |
| `--no-air-guard` | выкл | Отключить паузу сразу после `Space` |
| `--no-notify` | выкл | Отключить уведомления (`notify-send`) |
| `--sound` | выкл | Короткий сигнал терминала на `F8` |
| `--no-config` | выкл | Не читать и не писать `~/.config/csgo_as/config.json` |
| `--show-config` / `--save-config` / `--reset-config` | — | Показать, сохранить или сбросить конфиг |
| `--device / --mouse` | авто | Указать клавиатуру/мышь вручную |
| `--all-keyboards` | выкл | Слушать все найденные реальные клавиатуры |
| `--no-wait` | выкл | Запуститься без ожидания процесса игры |
| `--theme NAME` | `cyan` | Цветовая тема: `cyan`, `emerald`, `amber`, `violet` |
| `--color` / `--no-color` | авто | Управление цветами ANSI |
| `--anim` / `--no-anim` / `--no-banner` | авто | Анимация запуска / статичный баннер / без баннера |
| `--debug` / `--fps-log` | выкл | Подробный лог / статус со спарклайном каждые 2 с |
| `--list-devices` | — | Диагностика системы, конфига и устройств |
| `--print-launch-options` | — | Команды `udev`, Steam и пакетов под ваш дистрибутив |
| `--spray` *(legacy)* | выкл | Постоянный сдвиг мыши по ЛКМ (`--spray-x/y/ms/delay`, не RCS) |

---

## Лицензия

MIT — см. [LICENSE](LICENSE).
