```### Notes for Developers
1. Why invest !=software +=hardware&software
2. Not Penalizing but ensuring safety and avoid timeloss(day loss) from SeriousIncidents
3. Zones capture. Vehicle zone and no vehicle zone

TO DO:
1. Everything working. All 5 detections. 
2. Designate zone for multiple cameras. Yellow Zone, Green Zone, Blue Zone etc so that only 1 violation is raised at a time
3. Capture mutliple violations and assign them as 1 violation using another model. Batch the 5min worth of violations and decide on only 1 image. 

```
# 🔒 Warehouse PPE Detection — Screen Overlay

A **non-invasive** real-time PPE (Personal Protective Equipment) compliance monitor.  
Play any warehouse video on your screen → this tool overlays bounding boxes directly on top, detecting **helmets** and **violations** without modifying the video.

---

## 📸 What It Does

- Detects **people** and **hard hats** in real-time from any video playing on your screen
- Draws transparent bounding boxes:
  - 🟢 **Green** = Wearing helmet (SAFE)
  - 🔴 **Red** = No helmet detected (VIOLATION)
  - 🟡 **Yellow** = Person detected, helmet status unknown
- Automatically **saves violation screenshots** to `Violation/Images/` with timestamps
- Logs every violation to **`Violation/violation_log.xlsx`** (Excel) with stats and clickable image links
- **Live camera mode** — open your laptop webcam for on-the-spot PPE detection
- Floating **control panel** with live statistics (FPS, compliance %, violation count)

### 3 Display Modes
| Mode | Description |
|------|-------------|
| 🔍 **DETAILED** | All boxes: person + helmet + head zone + confidence bars |
| 👁 **NORMAL** | Clean single bounding box per person |
| 🚫 **HIDDEN** | No boxes (detection + violation saving still runs in background) |

### Controls
| Button | Action |
|--------|--------|
| ⏸ PAUSE / ▶ RESUME | Pause or resume detection |
| 🔄 RECAPTURE | Re-select the screen region without restarting |
| 📷 CAMERA / ✕ CLOSE CAM | Toggle laptop webcam detection (press Q/ESC to close camera window) |
| ⏹ STOP | Gracefully shut down |
| ─ (minimize) | Collapse panel to ⚙ gear icon |

---

## 🚀 Quick Start (First Time)

### Prerequisites
- **Windows 10/11**
- **Python 3.10+** installed ([download](https://www.python.org/downloads/))
  - ⚠️ During install, check **"Add Python to PATH"**
- **Internet connection** (first run only — to download AI models)

### Setup

1. **Copy this entire folder** to the target machine (USB, zip, network share — whatever works).  
   ⚠️ Do **NOT** include the `venv/` folder — it won't work on another machine.

2. **Double-click `setup.bat`**  
   Creates a virtual environment and installs all dependencies. Only needed once.

3. **Double-click `run.bat`** to start the overlay.

That's it. No need to activate any virtual environment manually.

### Uninstall

Double-click **`uninstall.bat`** to remove everything (venv, models, cache, violations).  
Your scripts and config are preserved — run `setup.bat` again to reinstall.

---

## 📂 Folder Structure

```
CV/
├── ppe_overlay.py         ← Main application
├── requirements.txt       ← Python dependencies
├── setup.bat              ← One-time setup (creates venv, installs packages)
├── run.bat                ← Double-click to run
├── uninstall.bat          ← Remove all generated files
├── yolo11n.pt             ← Person detection model
├── models/                ← Helmet detection model (auto-downloaded on first run)
│   └── helmet_best.pt
├── Violation/
│   ├── violation_log.xlsx ← Excel log with clickable image links
│   └── Images/            ← Timestamped violation screenshots
│       └── DATE_20_02_2026_TIME_18_39_41.jpg
└── venv/                  ← Virtual environment (created by setup.bat)
```

---

## 💻 Running from Terminal (Alternative)

If you prefer the command line instead of double-clicking:

```powershell
# Navigate to the project folder
cd D:\CV

# Activate the virtual environment
.\venv\Scripts\Activate.ps1

# Run the overlay
python ppe_overlay.py
```

### Command-Line Options

```powershell
# Custom FPS (default is 6)
python ppe_overlay.py --fps 8

# Skip region selection (provide coordinates directly)
python ppe_overlay.py --region 100,100,800,600
```

---

## 📊 Violation Excel Log

Every violation is automatically logged to `Violation/violation_log.xlsx`:

| Column | Example |
|--------|---------|
| Date | 20/02/2026 |
| Time | 18:39:41 |
| Source | Screen Overlay / Camera |
| Total Persons | 5 |
| Safe (Helmeted) | 3 |
| Violations | 2 |
| Compliance % | 60.0% |
| Screenshot | [clickable link to image] |
| Avg Confidence % | 87.5% |

The Excel file is auto-created on the first violation. Screenshots are clickable hyperlinks.

---

## 🔄 Sharing to Another Laptop

1. **Zip these files** for the other laptop:
   - `ppe_overlay.py`
   - `requirements.txt`
   - `setup.bat`
   - `run.bat`
   - `uninstall.bat`
   - `README.md`
   - `yolo11n.pt`

2. **Do NOT include:**
   - `venv/` — machine-specific (~2GB), will be recreated by `setup.bat`
   - `__pycache__/` — auto-generated
   - `Violation/` — your local violation data
   - `models/` — optional (auto-downloads on first run if missing)

3. On the new laptop: double-click **`setup.bat`** → then **`run.bat`**.

---

## ⚙️ Configuration

These values can be tweaked at the top of `ppe_overlay.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `TARGET_FPS` | `6` | Detection frames per second |
| `PERSON_CONF` | `0.45` | Minimum confidence for person detection |
| `HELMET_CONF` | `0.30` | Minimum confidence for helmet detection |
| `VIOLATION_COOLDOWN` | `3.0` | Seconds between saving duplicate violations |
| `HEAD_REGION_RATIO` | `0.35` | Top 35% of person box = "head zone" |

---

## 🧠 How It Works

1. **Screen Capture** — Uses `mss` to grab pixels from your selected screen region at the target FPS
2. **Person Detection** — YOLOv11-nano (`yolo11n.pt`) finds all people in the frame
3. **Helmet Detection** — YOLOv8-nano (from HuggingFace) checks each person's head region for a hard hat
4. **Overlay** — Transparent tkinter window draws bounding boxes directly over your screen
5. **Violation Logging** — Frames with violations are saved as timestamped JPEGs + logged to Excel
6. **Camera Mode** — Opens laptop webcam with OpenCV, runs the same detection pipeline live

---

## 🛠 Troubleshooting

| Problem | Solution |
|---------|----------|
| `setup.bat` says "Python not found" | Install Python and check "Add to PATH" |
| Overlay doesn't appear | Run as Administrator, or try a smaller region |
| Low FPS | Reduce `--fps` to 4, or select a smaller screen region |
| Models won't download | Check internet connection; models download on first run |
| Excel file won't update | Close `violation_log.xlsx` in Excel first — it locks the file |
| Camera won't open | Make sure no other app is using the webcam |
