# THE-MACHINE 🖥️

> A real-time, terminal-based system monitoring tool built with Python.

---

## Description

**THE-MACHINE** is a lightweight, production-quality CLI dashboard that displays live system metrics directly in your terminal. No browser, no GUI — just clean, colorized output that refreshes automatically every 1.5 seconds.

Built on top of `psutil`, it works cross-platform on **Linux**, **macOS**, and **Windows**.

---

## Features

- ⚡ **Real-time CPU monitoring** — usage %, core count, and clock frequency
- 🧠 **Memory tracking** — usage %, total, used, and available RAM
- 💾 **Disk usage** — usage %, total, used, and free space
- 🎨 **Colorized output** — green → yellow → red as usage climbs
- ⚠️ **Smart warnings** — alerts when CPU or memory exceed 80%
- 🔴 **Critical alerts** — red highlights above 95% usage
- ⏱️ **System uptime** display
- 🔄 **Auto-refresh** every 1.5 seconds with flicker-free rendering
- 🛑 **Graceful exit** on `Ctrl+C`

---

## Project Structure

```
THE-MACHINE/
├── main.py           # Entry point — all monitoring logic lives here
├── requirements.txt  # Python dependencies
└── README.md         # This file
```

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/your-username/THE-MACHINE.git
cd THE-MACHINE
```

### 2. (Optional) Create a virtual environment

```bash
python -m venv venv

# Activate on macOS/Linux:
source venv/bin/activate

# Activate on Windows:
venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

---

## How to Run

```bash
python main.py
```

Press **`Ctrl+C`** at any time to quit gracefully.

---

## Example Output

```
╔══════════════════════════════════════════════════════════════════════╗
║ THE-MACHINE  System Monitor                      2025-06-01  14:32:08 ║
║ Uptime: 03h 42m 17s                                                  ║
╠══════════════════════════════════════════════════════════════════════╣
║──────────────────────── CPU ─────────────────────────────────────────║
║  23.4%  [███████░░░░░░░░░░░░░░░░░░░░░░]  8 cores @ 2.4 GHz         ║
╠──────────────────────────────────────────────────────────────────────╣
║─────────────────────── MEMORY ───────────────────────────────────────║
║  67.1%  [████████████████████░░░░░░░░░]                             ║
║  Used 10.73 GB / 16.00 GB  |  Free 5.27 GB                          ║
╠──────────────────────────────────────────────────────────────────────╣
║─────────────────────── DISK  (/) ────────────────────────────────────║
║  84.3%  [█████████████████████████░░░░]                             ║
║  Used 420.50 GB / 499.00 GB  |  Free 78.50 GB                       ║
║  ⚠  WARNING: Disk usage is high (84.3%)                             ║
╠══════════════════════════════════════════════════════════════════════╣
║  Press Ctrl+C to quit                                                ║
╚══════════════════════════════════════════════════════════════════════╝
```

Color coding:
- 🟢 **Green** — Normal  (0–79%)
- 🟡 **Yellow** — Warning (80–94%)
- 🔴 **Red** — Critical (95–100%)

---

## Requirements

| Package    | Version   | Purpose                        |
|------------|-----------|--------------------------------|
| Python     | ≥ 3.10    | f-string `type union` support  |
| psutil     | ≥ 5.9.0   | System metrics collection      |
| colorama   | ≥ 0.4.6   | Cross-platform ANSI colors     |

---

## Configuration

You can tweak these constants at the top of `main.py`:

| Constant             | Default | Description                          |
|----------------------|---------|--------------------------------------|
| `REFRESH_INTERVAL`   | `1.5`   | Seconds between screen refreshes     |
| `WARNING_THRESHOLD`  | `80.0`  | % usage that triggers a yellow alert |
| `CRITICAL_THRESHOLD` | `95.0`  | % usage that triggers a red alert    |

---

## License

MIT — free to use, modify, and distribute.

---

> *"The machine is always watching."*
