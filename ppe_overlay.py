"""
Warehouse PPE Screen Overlay — Non-Invasive Detection
=======================================================
Play ANY video on your screen (VLC, browser, anything).
This script captures that region, runs detection, and draws
transparent bounding boxes directly on top of the video.

How it works:
  1. Run this script.
  2. A region-selector window appears. Drag to select the area of your screen
     where the video is playing.
  3. The script captures that region at ~4 FPS.
  4. Runs Person + Helmet detection.
  5. Draws a transparent overlay with bounding boxes on top.
  6. A floating CONTROL PANEL appears for Stop / Pause controls.

Usage:
    python ppe_overlay.py
    python ppe_overlay.py --fps 4
    python ppe_overlay.py --region 100,100,800,600   # x,y,width,height
"""

import argparse
import time
import math
import os
import sys
import threading
import ctypes

import cv2
import numpy as np
import mss
from ultralytics import YOLO
from huggingface_hub import hf_hub_download
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

# ─── Windows DPI Awareness (for correct screen coordinates) ─────────────────
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import tkinter as tk
from tkinter import font as tkfont


# ─── Configuration ───────────────────────────────────────────────────────────
PERSON_MODEL = "yolo11n.pt"
HELMET_MODEL_REPO = "keremberke/yolov8n-hard-hat-detection"
HELMET_MODEL_FILE = "best.pt"

PERSON_CLASS_ID = 0
PERSON_CONF = 0.45
HELMET_CONF = 0.30
HEAD_REGION_RATIO = 0.35

TARGET_FPS = 6  # Process 6 frames per second

# Violation saving
VIOLATION_BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Violation")
VIOLATION_IMAGE_DIR = os.path.join(VIOLATION_BASE_DIR, "Images")
VIOLATION_EXCEL_PATH = os.path.join(VIOLATION_BASE_DIR, "violation_log.xlsx")
VIOLATION_COOLDOWN = 3.0  # Seconds between saving violations for the same scene (avoid duplicates)

# Colors (tkinter hex)
COLOR_SAFE_HEX = "#00E600"
COLOR_VIOLATION_HEX = "#FF1744"  # Bright red (pure #FF0000 can vanish on transparent overlays)
COLOR_UNKNOWN_HEX = "#FFD700"
COLOR_HELMET_HEX = "#00BFFF"  # Cyan for helmet boxes in detailed mode
COLOR_HEAD_REGION_HEX = "#BB86FC"  # Purple for head region in detailed mode


# ─── Helper Functions ────────────────────────────────────────────────────────

def iou(box_a, box_b):
    """Calculate IoU between two boxes [x1,y1,x2,y2]."""
    xa = max(box_a[0], box_b[0])
    ya = max(box_a[1], box_b[1])
    xb = min(box_a[2], box_b[2])
    yb = min(box_a[3], box_b[3])
    inter = max(0, xb - xa) * max(0, yb - ya)
    area_a = (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
    area_b = (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0


def box_in_region(helmet_box, person_box, ratio=HEAD_REGION_RATIO):
    """Check if helmet_box overlaps with the upper portion of person_box."""
    px1, py1, px2, py2 = person_box
    head_bottom = py1 + int((py2 - py1) * ratio)
    head_region = [px1, py1, px2, head_bottom]
    return iou(helmet_box, head_region) > 0.05


def download_helmet_model(models_dir):
    """Download pre-trained helmet model from HuggingFace."""
    model_path = os.path.join(models_dir, "helmet_best.pt")
    if os.path.exists(model_path):
        return model_path
    print(f"[↓] Downloading helmet model from HuggingFace...")
    downloaded = hf_hub_download(
        repo_id=HELMET_MODEL_REPO,
        filename=HELMET_MODEL_FILE,
        local_dir=models_dir,
    )
    if os.path.exists(downloaded) and downloaded != model_path:
        os.rename(downloaded, model_path)
    return model_path


def log_violation_to_excel(filename, source, total_persons, safe_count,
                           violation_count, avg_confidence):
    """
    Append a violation record to the Excel log.
    Creates the file with styled headers if it doesn't exist.
    """
    os.makedirs(VIOLATION_BASE_DIR, exist_ok=True)

    headers = [
        "Date", "Time", "Source", "Total Persons", "Safe (Helmeted)",
        "Violations", "Compliance %", "Screenshot", "Avg Confidence %"
    ]

    if os.path.exists(VIOLATION_EXCEL_PATH):
        wb = load_workbook(VIOLATION_EXCEL_PATH)
        ws = wb.active
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Violation Log"

        # Style headers
        header_font = Font(name="Consolas", bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill(start_color="1a1a2e", end_color="1a1a2e", fill_type="solid")
        header_align = Alignment(horizontal="center", vertical="center")
        thin_border = Border(
            left=Side(style="thin"), right=Side(style="thin"),
            top=Side(style="thin"), bottom=Side(style="thin")
        )

        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = thin_border

        # Set column widths
        widths = [14, 12, 16, 14, 16, 12, 14, 42, 18]
        for col_idx, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + col_idx)].width = w

    # Build row data
    date_str = time.strftime("%d/%m/%Y")
    time_str = time.strftime("%H:%M:%S")
    total = safe_count + violation_count
    compliance = (safe_count / total * 100) if total > 0 else 0

    row = [
        date_str,
        time_str,
        source,
        total_persons,
        safe_count,
        violation_count,
        f"{compliance:.1f}%",
        filename,
        f"{avg_confidence:.1f}%"
    ]

    ws.append(row)

    # Style the new row
    new_row = ws.max_row
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin")
    )
    center_align = Alignment(horizontal="center", vertical="center")

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=new_row, column=col_idx)
        cell.alignment = center_align
        cell.border = thin_border

    # Make screenshot cell a clickable hyperlink to the image
    screenshot_cell = ws.cell(row=new_row, column=8)
    image_path = os.path.join(VIOLATION_IMAGE_DIR, filename)
    screenshot_cell.hyperlink = image_path
    screenshot_cell.font = Font(color="0563C1", underline="single")  # Blue underline

    # Highlight violation count in red if > 0
    viol_cell = ws.cell(row=new_row, column=6)
    if violation_count > 0:
        viol_cell.font = Font(bold=True, color="FF1744")

    wb.save(VIOLATION_EXCEL_PATH)
    wb.close()


# ─── Region Selector ───────────────────────────────────────────────────────────

class RegionSelector:
    """
    A transparent fullscreen window that lets the user drag to select
    a rectangular region of their screen.
    If parent is provided, uses Toplevel (safe during active mainloop).
    """
    def __init__(self, parent=None):
        self.region = None
        self.start_x = 0
        self.start_y = 0
        self._owns_root = parent is None

        if parent is None:
            self.root = tk.Tk()
        else:
            self.root = tk.Toplevel(parent)

        self.root.title("Select Region")
        self.root.attributes("-fullscreen", True)
        self.root.attributes("-alpha", 0.3)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="black")

        self.canvas = tk.Canvas(self.root, cursor="cross", bg="black",
                                highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        screen_w = self.root.winfo_screenwidth()
        self.canvas.create_text(
            screen_w // 2, 50,
            text="DRAG TO SELECT THE VIDEO REGION — then release",
            fill="white", font=("Consolas", 18, "bold")
        )
        self.canvas.create_text(
            screen_w // 2, 80,
            text="Press ESC to cancel",
            fill="gray", font=("Consolas", 12)
        )

        self.rect_id = None
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.root.bind("<Escape>", lambda e: self.root.destroy())

    def on_press(self, event):
        self.start_x = event.x
        self.start_y = event.y
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline="#00FF00", width=3
        )

    def on_drag(self, event):
        self.canvas.coords(self.rect_id,
                           self.start_x, self.start_y, event.x, event.y)

    def on_release(self, event):
        x1 = min(self.start_x, event.x)
        y1 = min(self.start_y, event.y)
        x2 = max(self.start_x, event.x)
        y2 = max(self.start_y, event.y)
        width = x2 - x1
        height = y2 - y1
        if width > 50 and height > 50:
            self.region = {"left": x1, "top": y1, "width": width, "height": height}
        self.root.destroy()

    def run(self):
        if self._owns_root:
            self.root.mainloop()
        else:
            self.root.wait_window(self.root)
        return self.region


# ─── Control Panel ───────────────────────────────────────────────────────────

class ControlPanel:
    """
    A small floating control panel with STOP, PAUSE, and live stats.
    This window is NOT click-through — you can interact with it.
    Draggable by clicking anywhere on the dark background.
    """
    def __init__(self, root, overlay, on_stop, on_recapture):
        self.overlay = overlay
        self.on_stop = on_stop
        self.on_recapture = on_recapture
        self.paused = False

        # Create a Toplevel window (child of the main root)
        self.win = tk.Toplevel(root)
        self.win.title("PPE Controls")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#1a1a2e")
        self.win.geometry("480x245+10+10")  # Top-left corner
        self.win.resizable(False, False)

        # ── Minimized gear icon (separate floating button) ──
        self.gear_win = tk.Toplevel(root)
        self.gear_win.title("PPE Gear")
        self.gear_win.overrideredirect(True)
        self.gear_win.attributes("-topmost", True)
        self.gear_win.configure(bg="#1a1a2e")
        self.gear_win.geometry("42x42+10+10")
        self.gear_win.withdraw()  # Start hidden

        gear_btn = tk.Button(
            self.gear_win, text="⚙", bg="#1a1a2e", fg="#FFD700",
            font=("Segoe UI Emoji", 18), relief=tk.FLAT, cursor="hand2",
            activebackground="#16213e", activeforeground="#e94560",
            command=self._expand
        )
        gear_btn.pack(fill=tk.BOTH, expand=True)
        # Make gear draggable
        self._gear_drag_x = 0
        self._gear_drag_y = 0
        self.gear_win.bind("<ButtonPress-1>", self._gear_start_drag)
        self.gear_win.bind("<B1-Motion>", self._gear_do_drag)

        self.is_minimized = False

        # Allow dragging the control panel
        self._drag_x = 0
        self._drag_y = 0
        self.win.bind("<ButtonPress-1>", self._start_drag)
        self.win.bind("<B1-Motion>", self._do_drag)

        # ── Title bar ──
        title_frame = tk.Frame(self.win, bg="#16213e", height=28)
        title_frame.pack(fill=tk.X)
        title_frame.pack_propagate(False)

        tk.Label(title_frame, text="🔒 PPE MONITOR", bg="#16213e", fg="#e94560",
                 font=("Consolas", 11, "bold")).pack(side=tk.LEFT, padx=8)

        # ── Stats display ──
        self.stats_frame = tk.Frame(self.win, bg="#1a1a2e")
        self.stats_frame.pack(fill=tk.X, padx=8, pady=(6, 2))

        self.fps_label = tk.Label(self.stats_frame, text="FPS: --", bg="#1a1a2e",
                                   fg=COLOR_SAFE_HEX, font=("Consolas", 10, "bold"))
        self.fps_label.pack(side=tk.LEFT, padx=(0, 8))

        self.safe_label = tk.Label(self.stats_frame, text="✅ 0", bg="#1a1a2e",
                                    fg=COLOR_SAFE_HEX, font=("Consolas", 10, "bold"))
        self.safe_label.pack(side=tk.LEFT, padx=4)

        self.viol_label = tk.Label(self.stats_frame, text="❌ 0", bg="#1a1a2e",
                                    fg=COLOR_VIOLATION_HEX, font=("Consolas", 10, "bold"))
        self.viol_label.pack(side=tk.LEFT, padx=4)

        self.comp_label = tk.Label(self.stats_frame, text="📊 --%", bg="#1a1a2e",
                                    fg="#FFD700", font=("Consolas", 10, "bold"))
        self.comp_label.pack(side=tk.LEFT, padx=4)

        # ── Display Mode row ──
        mode_frame = tk.Frame(self.win, bg="#1a1a2e")
        mode_frame.pack(fill=tk.X, padx=8, pady=(4, 2))

        tk.Label(mode_frame, text="VIEW:", bg="#1a1a2e", fg="#888888",
                 font=("Consolas", 9, "bold")).pack(side=tk.LEFT, padx=(0, 4))

        self.mode_btns = {}
        modes = [
            ("detailed", "🔍 DETAILED", "#0f3460"),
            ("normal",   "👁 NORMAL",   "#2d6a4f"),
            ("hidden",   "🚫 HIDDEN",   "#555555"),
        ]
        for mode_key, mode_text, mode_bg in modes:
            btn = tk.Button(
                mode_frame, text=mode_text, bg=mode_bg, fg="white",
                font=("Consolas", 9, "bold"), relief=tk.FLAT, cursor="hand2",
                activebackground="#16213e", activeforeground="white",
                width=11, command=lambda m=mode_key: self._set_mode(m)
            )
            btn.pack(side=tk.LEFT, padx=(0, 3))
            self.mode_btns[mode_key] = btn

        # Highlight the default mode
        self._highlight_active_mode("normal")

        # ── Button row 1: PAUSE + RECAPTURE ──
        btn_row1 = tk.Frame(self.win, bg="#1a1a2e")
        btn_row1.pack(fill=tk.X, padx=8, pady=(4, 2))

        self.pause_btn = tk.Button(
            btn_row1, text="⏸  PAUSE", bg="#0f3460", fg="white",
            font=("Consolas", 10, "bold"), relief=tk.FLAT, cursor="hand2",
            activebackground="#16213e", activeforeground="white",
            command=self._toggle_pause
        )
        self.pause_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))

        self.recapture_btn = tk.Button(
            btn_row1, text="🔄  RECAPTURE", bg="#533483", fg="white",
            font=("Consolas", 10, "bold"), relief=tk.FLAT, cursor="hand2",
            activebackground="#3d2066", activeforeground="white",
            command=self._recapture
        )
        self.recapture_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # ── Button row 2: CAMERA + STOP ──
        btn_row2 = tk.Frame(self.win, bg="#1a1a2e")
        btn_row2.pack(fill=tk.X, padx=8, pady=(0, 4))

        self.camera_btn = tk.Button(
            btn_row2, text="📷  CAMERA", bg="#0097A7", fg="white",
            font=("Consolas", 10, "bold"), relief=tk.FLAT, cursor="hand2",
            activebackground="#00838F", activeforeground="white",
            command=self._open_camera
        )
        self.camera_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))

        self.stop_btn = tk.Button(
            btn_row2, text="⏹  STOP", bg="#e94560", fg="white",
            font=("Consolas", 10, "bold"), relief=tk.FLAT, cursor="hand2",
            activebackground="#c81d4e", activeforeground="white",
            command=self._stop
        )
        self.stop_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Status bar
        self.status_label = tk.Label(self.win, text="● RUNNING  |  Mode: NORMAL", bg="#1a1a2e",
                                      fg=COLOR_SAFE_HEX, font=("Consolas", 9))
        self.status_label.pack(fill=tk.X, padx=8)

        # Violation save counter + minimize button row
        bottom_frame = tk.Frame(self.win, bg="#1a1a2e")
        bottom_frame.pack(fill=tk.X, padx=8)

        self.viol_saved_label = tk.Label(bottom_frame, text="📸 Violations saved: 0", bg="#1a1a2e",
                                          fg="#888888", font=("Consolas", 9))
        self.viol_saved_label.pack(side=tk.LEFT)

        minimize_btn = tk.Button(
            bottom_frame, text="─", bg="#333333", fg="white",
            font=("Consolas", 10, "bold"), relief=tk.FLAT, cursor="hand2",
            activebackground="#555555", activeforeground="white",
            width=3, command=self._minimize
        )
        minimize_btn.pack(side=tk.RIGHT)

        # Start the stats refresh loop
        self._refresh_stats()

    def _start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _do_drag(self, event):
        x = self.win.winfo_x() + event.x - self._drag_x
        y = self.win.winfo_y() + event.y - self._drag_y
        self.win.geometry(f"+{x}+{y}")

    def _gear_start_drag(self, event):
        self._gear_drag_x = event.x
        self._gear_drag_y = event.y

    def _gear_do_drag(self, event):
        x = self.gear_win.winfo_x() + event.x - self._gear_drag_x
        y = self.gear_win.winfo_y() + event.y - self._gear_drag_y
        self.gear_win.geometry(f"+{x}+{y}")

    def _minimize(self):
        """Collapse control panel to a small gear icon."""
        self.is_minimized = True
        # Position gear where the panel was
        x = self.win.winfo_x()
        y = self.win.winfo_y()
        self.gear_win.geometry(f"42x42+{x}+{y}")
        self.win.withdraw()
        self.gear_win.deiconify()

    def _expand(self):
        """Expand the gear icon back to the full control panel."""
        self.is_minimized = False
        # Position panel where the gear was
        x = self.gear_win.winfo_x()
        y = self.gear_win.winfo_y()
        self.win.geometry(f"420x215+{x}+{y}")
        self.gear_win.withdraw()
        self.win.deiconify()

    def _set_mode(self, mode):
        """Switch display mode: detailed, normal, or hidden."""
        self.overlay.display_mode = mode
        self._highlight_active_mode(mode)
        mode_upper = mode.upper()
        if not self.paused:
            self.status_label.config(text=f"● RUNNING  |  Mode: {mode_upper}", fg=COLOR_SAFE_HEX)

    def _highlight_active_mode(self, active_mode):
        """Visually highlight the active mode button."""
        default_colors = {
            "detailed": "#0f3460",
            "normal": "#2d6a4f",
            "hidden": "#555555",
        }
        for mode_key, btn in self.mode_btns.items():
            if mode_key == active_mode:
                btn.config(bg="#FFD700", fg="black")  # Gold highlight
            else:
                btn.config(bg=default_colors[mode_key], fg="white")

    def _toggle_pause(self):
        self.paused = not self.paused
        self.overlay.paused = self.paused
        mode_upper = self.overlay.display_mode.upper()
        if self.paused:
            self.pause_btn.config(text="▶  RESUME", bg="#2d6a4f")
            self.status_label.config(text="⏸ PAUSED", fg="#FFD700")
        else:
            self.pause_btn.config(text="⏸  PAUSE", bg="#0f3460")
            self.status_label.config(text=f"● RUNNING  |  Mode: {mode_upper}", fg=COLOR_SAFE_HEX)

    def _recapture(self):
        """Pause detection, let user re-select region, then resume."""
        self.overlay.paused = True
        self.status_label.config(text="🔄 RECAPTURING...", fg="#BB86FC")
        # Hide overlay during recapture
        self.overlay.overlay_win.withdraw()
        self.win.withdraw()

        # Show region selector (use Toplevel to avoid killing mainloop)
        selector = RegionSelector(parent=self.overlay.root)
        new_region = selector.run()

        if new_region and new_region["width"] > 50 and new_region["height"] > 50:
            self.overlay.update_region(new_region)
            self.status_label.config(text="● RUNNING", fg=COLOR_SAFE_HEX)
        else:
            self.status_label.config(text="● RUNNING (kept old region)", fg=COLOR_SAFE_HEX)

        # Show overlay and control panel again
        self.overlay.overlay_win.deiconify()
        self.win.deiconify()
        self.overlay.paused = False
        self.paused = False
        self.pause_btn.config(text="⏸  PAUSE", bg="#0f3460")

    def _open_camera(self):
        """Toggle camera mode on/off."""
        if hasattr(self, '_camera_active') and self._camera_active:
            # Camera is running — stop it
            self._camera_stop_event.set()
            return

        # Start camera in a background thread
        self._camera_active = True
        self._camera_stop_event = threading.Event()
        self.overlay.paused = True
        self.overlay.overlay_win.withdraw()
        self.camera_btn.config(text="✕ CLOSE CAM", bg="#D32F2F")
        self.status_label.config(text="📷 CAMERA MODE  |  Click CLOSE CAM to exit", fg="#00BCD4")

        def _camera_thread():
            run_camera_detection(
                self.overlay.person_model,
                self.overlay.helmet_model,
                self.overlay.target_fps,
                self._camera_stop_event
            )
            # Schedule UI restoration on the main thread
            self.win.after(0, self._on_camera_closed)

        t = threading.Thread(target=_camera_thread, daemon=True)
        t.start()

    def _on_camera_closed(self):
        """Restore overlay mode after camera closes."""
        self._camera_active = False
        self.overlay.overlay_win.deiconify()
        self.overlay.paused = False
        self.paused = False
        self.camera_btn.config(text="📷 CAMERA", bg="#0097A7")
        mode_upper = self.overlay.display_mode.upper()
        self.status_label.config(text=f"● RUNNING  |  Mode: {mode_upper}", fg=COLOR_SAFE_HEX)
        self.pause_btn.config(text="⏸  PAUSE", bg="#0f3460")

    def _stop(self):
        self.status_label.config(text="● STOPPED", fg=COLOR_VIOLATION_HEX)
        self.on_stop()

    def _refresh_stats(self):
        """Pull latest stats from the overlay and update labels."""
        if not self.overlay.running:
            return

        with self.overlay.lock:
            stats = self.overlay.stats.copy()

        fps = stats.get("fps", 0)
        safe = stats.get("safe", 0)
        viol = stats.get("violation", 0)

        self.fps_label.config(text=f"FPS: {fps:.1f}")
        self.safe_label.config(text=f"✅ {safe}")
        self.viol_label.config(text=f"❌ {viol}")

        total = safe + viol
        if total > 0:
            comp = safe / total * 100
            self.comp_label.config(text=f"📊 {comp:.0f}%",
                                    fg=COLOR_SAFE_HEX if comp >= 80 else COLOR_VIOLATION_HEX)
        else:
            self.comp_label.config(text="📊 --%", fg="#FFD700")

        # Update violation save count
        viol_saved = stats.get("violations_saved", 0)
        self.viol_saved_label.config(text=f"📸 Violations saved: {viol_saved}")

        # Refresh every 250ms
        self.win.after(250, self._refresh_stats)


# ─── Transparent Overlay Window ──────────────────────────────────────────────

class OverlayWindow:
    """
    A transparent, click-through, always-on-top window that draws
    bounding boxes over the selected screen region.
    """
    TRANSPARENT_COLOR = "#010101"

    def __init__(self, region, person_model=None, helmet_model=None, target_fps=TARGET_FPS):
        self.region = region
        self.running = True
        self.paused = False
        self.display_mode = "normal"  # "detailed", "normal", "hidden"
        self.recapture_event = threading.Event()
        self.detections = []  # Person detections
        self.helmet_detections = []  # Helmet detections (for detailed mode)
        self.stats = {"safe": 0, "violation": 0, "unknown": 0, "fps": 0.0}
        self.lock = threading.Lock()

        # Store model references for camera mode
        self.person_model = person_model
        self.helmet_model = helmet_model
        self.target_fps = target_fps

        self.root = tk.Tk()
        self.root.withdraw()  # Hide root — we use Toplevels

        # ── Overlay Toplevel ──
        self.overlay_win = tk.Toplevel(self.root)
        self.overlay_win.title("PPE Overlay")
        self.overlay_win.overrideredirect(True)
        self.overlay_win.attributes("-topmost", True)
        self.overlay_win.attributes("-transparentcolor", self.TRANSPARENT_COLOR)
        self.overlay_win.geometry(
            f"{region['width']}x{region['height']}+"
            f"{region['left']}+{region['top']}"
        )

        self.canvas = tk.Canvas(
            self.overlay_win,
            width=region["width"],
            height=region["height"],
            bg=self.TRANSPARENT_COLOR,
            highlightthickness=0
        )
        self.canvas.pack()

        # Make overlay click-through on Windows
        if sys.platform == "win32":
            self._make_click_through()

        # ── Control Panel (separate window, NOT click-through) ──
        self.control_panel = ControlPanel(self.root, self, self.stop, self._recapture_region)

        # Start the draw loop
        self._draw_loop()

    def update_region(self, new_region):
        """Update the capture region and reposition the overlay."""
        self.region = new_region
        self.overlay_win.geometry(
            f"{new_region['width']}x{new_region['height']}+"
            f"{new_region['left']}+{new_region['top']}"
        )
        self.canvas.config(width=new_region["width"], height=new_region["height"])
        self.recapture_event.set()  # Signal detection thread
        # Re-apply click-through
        if sys.platform == "win32":
            self.overlay_win.update_idletasks()
            self._make_click_through()

    def _recapture_region(self):
        """Called by control panel — delegates to ControlPanel._recapture."""
        pass  # Logic is in ControlPanel._recapture

    def _make_click_through(self):
        """Make the overlay window click-through using Windows API."""
        # Need to wait a moment for the window to be created
        self.overlay_win.update_idletasks()
        hwnd = ctypes.windll.user32.FindWindowW(None, "PPE Overlay")
        if hwnd:
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE,
                style | WS_EX_LAYERED | WS_EX_TRANSPARENT
            )

    def update_detections(self, detections, stats, helmet_boxes=None):
        """Thread-safe update of detections from the AI thread."""
        with self.lock:
            self.detections = detections
            self.helmet_detections = helmet_boxes or []
            self.stats = stats.copy()

    def _draw_loop(self):
        """Periodically redraw the bounding boxes on the canvas."""
        if not self.running:
            self.root.destroy()
            return

        self.canvas.delete("all")
        mode = self.display_mode

        if mode != "hidden":
            with self.lock:
                detections = list(self.detections)
                helmet_boxes = list(self.helmet_detections)

            # ── DETAILED MODE: Draw helmet boxes + head region first (under person boxes) ──
            if mode == "detailed":
                # Draw head region indicators on each person
                for (x, y, w, h, status, label) in detections:
                    head_h = int(h * HEAD_REGION_RATIO)
                    self.canvas.create_rectangle(
                        x, y, x + w, y + head_h,
                        outline=COLOR_HEAD_REGION_HEX, width=1, dash=(4, 4)
                    )
                    self.canvas.create_text(
                        x + 3, y + head_h - 4,
                        text="HEAD ZONE", fill=COLOR_HEAD_REGION_HEX,
                        font=("Consolas", 7), anchor="sw"
                    )

                # Draw each helmet box
                for (hx, hy, hw, hh, cls_id, h_conf) in helmet_boxes:
                    if cls_id == 0:  # Hardhat
                        hcolor = COLOR_HELMET_HEX
                        hlabel = f"✅ HELMET {h_conf:.0%}"
                    else:  # NO-Hardhat
                        hcolor = COLOR_VIOLATION_HEX
                        hlabel = f"⚠ NO HELMET {h_conf:.0%}"

                    # Thick solid rectangle for helmet
                    self.canvas.create_rectangle(
                        hx, hy, hx + hw, hy + hh,
                        outline=hcolor, width=4
                    )
                    # Filled label badge above helmet box
                    lbl_w = len(hlabel) * 7 + 12
                    self.canvas.create_rectangle(
                        hx, hy - 18, hx + lbl_w, hy,
                        fill=hcolor, outline=hcolor
                    )
                    self.canvas.create_text(
                        hx + 4, hy - 9,
                        text=hlabel,
                        fill="white" if cls_id != 0 else "black",
                        font=("Consolas", 9, "bold"), anchor="w"
                    )

            # ── Draw person bounding boxes (both DETAILED and NORMAL) ──
            for (x, y, w, h, status, label) in detections:
                if status == "safe":
                    color = COLOR_SAFE_HEX
                elif status == "violation":
                    color = COLOR_VIOLATION_HEX
                else:
                    color = COLOR_UNKNOWN_HEX

                # Main rectangle (thicker for violations in detailed mode)
                box_width = 5 if (mode == "detailed" and status == "violation") else 3
                self.canvas.create_rectangle(
                    x, y, x + w, y + h, outline=color, width=box_width
                )

                # Extra inner glow for violations in detailed mode
                if mode == "detailed" and status == "violation":
                    self.canvas.create_rectangle(
                        x + 3, y + 3, x + w - 3, y + h - 3,
                        outline="#FF6B6B", width=1, dash=(8, 4)
                    )

                # Corner accents
                cl = 20
                ct = 4
                self.canvas.create_line(x, y, x + cl, y, fill=color, width=ct)
                self.canvas.create_line(x, y, x, y + cl, fill=color, width=ct)
                self.canvas.create_line(x + w, y, x + w - cl, y, fill=color, width=ct)
                self.canvas.create_line(x + w, y, x + w, y + cl, fill=color, width=ct)
                self.canvas.create_line(x, y + h, x + cl, y + h, fill=color, width=ct)
                self.canvas.create_line(x, y + h, x, y + h - cl, fill=color, width=ct)
                self.canvas.create_line(x + w, y + h, x + w - cl, y + h, fill=color, width=ct)
                self.canvas.create_line(x + w, y + h, x + w, y + h - cl, fill=color, width=ct)

                # Label badge
                self.canvas.create_rectangle(
                    x, y - 22, x + len(label) * 8 + 12, y,
                    fill=color, outline=color
                )
                self.canvas.create_text(
                    x + 6, y - 11,
                    text=label, fill="white" if status == "violation" else "black",
                    font=("Consolas", 10, "bold"), anchor="w"
                )

                # DETAILED: show confidence bar inside the person box
                if mode == "detailed":
                    # Extract confidence from label (last token)
                    try:
                        conf_str = label.split()[-1].replace("%", "")
                        conf_val = int(conf_str) / 100.0
                    except (ValueError, IndexError):
                        conf_val = 0.5
                    bar_w = max(1, int(w * conf_val))
                    self.canvas.create_rectangle(
                        x, y + h + 2, x + bar_w, y + h + 6,
                        fill=color, outline=""
                    )
                    self.canvas.create_rectangle(
                        x, y + h + 2, x + w, y + h + 6,
                        outline="#444444", width=1
                    )

        # Schedule next redraw (~30fps for smooth overlay)
        self.root.after(33, self._draw_loop)

    def stop(self):
        self.running = False

    def run(self):
        self.root.mainloop()


# ─── AI Detection Thread ────────────────────────────────────────────────────

def detection_thread(overlay, person_model, helmet_model, target_fps):
    """
    Background thread that captures the screen region,
    runs AI detection, and pushes results to the overlay.
    """
    interval = 1.0 / target_fps
    sct = mss.mss()
    violations_saved = 0
    last_violation_save = 0  # Timestamp of last saved violation

    # Ensure violation directory exists
    os.makedirs(VIOLATION_IMAGE_DIR, exist_ok=True)

    region = overlay.region
    monitor = {
        "left": region["left"],
        "top": region["top"],
        "width": region["width"],
        "height": region["height"]
    }

    print(f"[►] Detection running at {target_fps} FPS target...")
    print(f"    Region: {region['width']}x{region['height']} at ({region['left']}, {region['top']})")
    print(f"    Violations saved to: {VIOLATION_IMAGE_DIR}")
    print(f"    Excel log: {VIOLATION_EXCEL_PATH}")
    print(f"    Use the CONTROL PANEL to Pause/Stop.\n")

    while overlay.running:
        if overlay.paused:
            time.sleep(0.1)
            continue

        # Check if region was recaptured
        if overlay.recapture_event.is_set():
            overlay.recapture_event.clear()
            region = overlay.region
            monitor = {
                "left": region["left"],
                "top": region["top"],
                "width": region["width"],
                "height": region["height"]
            }
            print(f"[🔄] Region recaptured: {region['width']}x{region['height']} at ({region['left']}, {region['top']})")

        start = time.time()

        # Capture screen region
        screenshot = sct.grab(monitor)
        frame = np.array(screenshot)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

        # Detect Persons
        person_results = person_model(frame, classes=[PERSON_CLASS_ID],
                                       conf=PERSON_CONF, verbose=False)
        persons = []
        for result in person_results:
            if result.boxes is not None:
                for box in result.boxes:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    conf = float(box.conf[0])
                    persons.append((x1, y1, x2, y2, conf))

        # Detect Helmets
        helmet_results = helmet_model(frame, conf=HELMET_CONF, verbose=False)
        helmets = []
        for result in helmet_results:
            if result.boxes is not None:
                for box in result.boxes:
                    hx1, hy1, hx2, hy2 = map(int, box.xyxy[0])
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    helmets.append((hx1, hy1, hx2, hy2, cls_id, conf))

        # Associate Helmets with Persons
        detections = []
        safe_count = 0
        violation_count = 0
        unknown_count = 0

        for pid, (px1, py1, px2, py2, p_conf) in enumerate(persons, 1):
            best_helmet = None
            best_overlap = 0

            for (hx1, hy1, hx2, hy2, cls_id, h_conf) in helmets:
                if box_in_region([hx1, hy1, hx2, hy2], [px1, py1, px2, py2]):
                    overlap = iou(
                        [hx1, hy1, hx2, hy2],
                        [px1, py1, px2, py1 + int((py2 - py1) * HEAD_REGION_RATIO)]
                    )
                    if overlap > best_overlap:
                        best_overlap = overlap
                        best_helmet = (hx1, hy1, hx2, hy2, cls_id, h_conf)

            if best_helmet is not None:
                cls_id = best_helmet[4]
                if cls_id == 0:  # Hardhat
                    status = "safe"
                    safe_count += 1
                    label = f"SAFE #{pid} {p_conf:.0%}"
                else:
                    status = "violation"
                    violation_count += 1
                    label = f"VIOLATION #{pid} {p_conf:.0%}"
            else:
                status = "unknown"
                unknown_count += 1
                label = f"PERSON #{pid} {p_conf:.0%}"

            detections.append((
                px1, py1, px2 - px1, py2 - py1, status, label
            ))

        # Build helmet box list for detailed mode
        helmet_boxes_out = []
        for (hx1, hy1, hx2, hy2, cls_id, h_conf) in helmets:
            helmet_boxes_out.append((
                hx1, hy1, hx2 - hx1, hy2 - hy1, cls_id, h_conf
            ))

        # ── Save violation screenshots ──
        now = time.time()
        if violation_count > 0 and (now - last_violation_save) > VIOLATION_COOLDOWN:
            timestamp = time.strftime("DATE_%d_%m_%Y_TIME_%H_%M_%S")
            filename = f"{timestamp}.jpg"
            filepath = os.path.join(VIOLATION_IMAGE_DIR, filename)
            cv2.imwrite(filepath, frame)
            violations_saved += 1
            last_violation_save = now
            print(f"[📸] Violation saved: {filename}")

            # Log to Excel
            all_confs = [p[4] for p in persons]  # person confidences
            avg_conf = (sum(all_confs) / len(all_confs) * 100) if all_confs else 0
            try:
                log_violation_to_excel(
                    filename=filename,
                    source="Screen Overlay",
                    total_persons=len(persons),
                    safe_count=safe_count,
                    violation_count=violation_count,
                    avg_confidence=avg_conf
                )
            except Exception as e:
                print(f"[!] Excel log error: {e}")

        # Calculate FPS
        elapsed = time.time() - start
        actual_fps = 1.0 / elapsed if elapsed > 0 else 0

        # Push to overlay
        overlay.update_detections(detections, {
            "safe": safe_count,
            "violation": violation_count,
            "unknown": unknown_count,
            "fps": actual_fps,
            "violations_saved": violations_saved
        }, helmet_boxes=helmet_boxes_out)

        # Sleep to maintain target FPS
        sleep_time = interval - elapsed
        if sleep_time > 0:
            time.sleep(sleep_time)


# ─── Camera Detection Mode ──────────────────────────────────────────────────────────

def run_camera_detection(person_model, helmet_model, target_fps, stop_event):
    """
    Opens the laptop camera, runs PPE detection, and draws results
    directly on camera frames using OpenCV.
    Stops when stop_event is set, or Q/ESC is pressed, or window is closed.
    """
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("[!] Could not open camera.")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    interval = 1.0 / target_fps
    violations_saved = 0
    last_violation_save = 0
    os.makedirs(VIOLATION_IMAGE_DIR, exist_ok=True)

    print(f"[\U0001f4f7] Camera mode started. Press Q or ESC to exit.")

    # Color mappings (BGR for OpenCV)
    COLOR_SAFE_BGR = (0, 230, 0)
    COLOR_VIOLATION_BGR = (23, 68, 255)  # #FF1744 in BGR
    COLOR_UNKNOWN_BGR = (0, 215, 255)
    COLOR_HELMET_BGR = (255, 191, 0)
    COLOR_HEAD_BGR = (252, 134, 187)

    WINDOW_NAME = "PPE Camera Detection"

    while not stop_event.is_set():
        start = time.time()

        ret, frame = cap.read()
        if not ret:
            print("[!] Camera read failed.")
            break

        display = frame.copy()

        # Detect persons
        person_results = person_model(frame, classes=[PERSON_CLASS_ID],
                                       conf=PERSON_CONF, verbose=False)
        persons = []
        for result in person_results:
            if result.boxes is not None:
                for box in result.boxes:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    conf = float(box.conf[0])
                    persons.append((x1, y1, x2, y2, conf))

        # Detect helmets
        helmet_results = helmet_model(frame, conf=HELMET_CONF, verbose=False)
        helmets = []
        for result in helmet_results:
            if result.boxes is not None:
                for box in result.boxes:
                    hx1, hy1, hx2, hy2 = map(int, box.xyxy[0])
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    helmets.append((hx1, hy1, hx2, hy2, cls_id, conf))

        safe_count = 0
        violation_count = 0
        unknown_count = 0

        for pid, (px1, py1, px2, py2, p_conf) in enumerate(persons, 1):
            best_helmet = None
            best_overlap = 0

            for (hx1, hy1, hx2, hy2, cls_id, h_conf) in helmets:
                if box_in_region([hx1, hy1, hx2, hy2], [px1, py1, px2, py2]):
                    overlap = iou(
                        [hx1, hy1, hx2, hy2],
                        [px1, py1, px2, py1 + int((py2 - py1) * HEAD_REGION_RATIO)]
                    )
                    if overlap > best_overlap:
                        best_overlap = overlap
                        best_helmet = (hx1, hy1, hx2, hy2, cls_id, h_conf)

            if best_helmet is not None:
                cls_id = best_helmet[4]
                if cls_id == 0:
                    status = "safe"
                    safe_count += 1
                    label = f"SAFE #{pid} {p_conf:.0%}"
                    color = COLOR_SAFE_BGR
                else:
                    status = "violation"
                    violation_count += 1
                    label = f"VIOLATION #{pid} {p_conf:.0%}"
                    color = COLOR_VIOLATION_BGR
            else:
                status = "unknown"
                unknown_count += 1
                label = f"PERSON #{pid} {p_conf:.0%}"
                color = COLOR_UNKNOWN_BGR

            # Draw person box
            cv2.rectangle(display, (px1, py1), (px2, py2), color, 3)

            # Corner accents
            cl = 20
            ct = 4
            cv2.line(display, (px1, py1), (px1 + cl, py1), color, ct)
            cv2.line(display, (px1, py1), (px1, py1 + cl), color, ct)
            cv2.line(display, (px2, py1), (px2 - cl, py1), color, ct)
            cv2.line(display, (px2, py1), (px2, py1 + cl), color, ct)
            cv2.line(display, (px1, py2), (px1 + cl, py2), color, ct)
            cv2.line(display, (px1, py2), (px1, py2 - cl), color, ct)
            cv2.line(display, (px2, py2), (px2 - cl, py2), color, ct)
            cv2.line(display, (px2, py2), (px2, py2 - cl), color, ct)

            # Label badge
            lbl_w = len(label) * 10 + 10
            cv2.rectangle(display, (px1, py1 - 25), (px1 + lbl_w, py1), color, -1)
            txt_color = (255, 255, 255) if status == "violation" else (0, 0, 0)
            cv2.putText(display, label, (px1 + 5, py1 - 7),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, txt_color, 2)

            # Draw helmet box if found
            if best_helmet is not None:
                hx1, hy1, hx2, hy2, hcls, hconf = best_helmet
                hcolor = COLOR_HELMET_BGR if hcls == 0 else COLOR_VIOLATION_BGR
                cv2.rectangle(display, (hx1, hy1), (hx2, hy2), hcolor, 3)
                hlabel = f"HELMET {hconf:.0%}" if hcls == 0 else f"NO HELMET {hconf:.0%}"
                cv2.putText(display, hlabel, (hx1, hy1 - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, hcolor, 2)

            # Draw head zone
            head_bottom = py1 + int((py2 - py1) * HEAD_REGION_RATIO)
            cv2.rectangle(display, (px1, py1), (px2, head_bottom), COLOR_HEAD_BGR, 1)

        # Save violations
        now = time.time()
        if violation_count > 0 and (now - last_violation_save) > VIOLATION_COOLDOWN:
            timestamp = time.strftime("DATE_%d_%m_%Y_TIME_%H_%M_%S")
            filename = f"{timestamp}.jpg"
            filepath = os.path.join(VIOLATION_IMAGE_DIR, filename)
            cv2.imwrite(filepath, frame)
            violations_saved += 1
            last_violation_save = now
            print(f"[\U0001f4f8] Violation saved: {filename}")

            # Log to Excel
            all_confs = [p[4] for p in persons]
            avg_conf = (sum(all_confs) / len(all_confs) * 100) if all_confs else 0
            try:
                log_violation_to_excel(
                    filename=filename,
                    source="Camera",
                    total_persons=len(persons),
                    safe_count=safe_count,
                    violation_count=violation_count,
                    avg_confidence=avg_conf
                )
            except Exception as e:
                print(f"[!] Excel log error: {e}")

        # HUD overlay
        elapsed = time.time() - start
        actual_fps = 1.0 / elapsed if elapsed > 0 else 0
        total = safe_count + violation_count
        comp = (safe_count / total * 100) if total > 0 else 0

        hud_lines = [
            f"FPS: {actual_fps:.1f}  |  Safe: {safe_count}  Violations: {violation_count}",
            f"Compliance: {comp:.0f}%  |  Violations Saved: {violations_saved}",
            f"Press Q or ESC to exit camera mode"
        ]

        # Dark HUD background
        cv2.rectangle(display, (5, 5), (470, 80), (20, 20, 30), -1)
        cv2.rectangle(display, (5, 5), (470, 80), (100, 100, 100), 1)

        for i, line in enumerate(hud_lines):
            cv2.putText(display, line, (12, 25 + i * 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

        cv2.imshow(WINDOW_NAME, display)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q') or key == 27:  # Q or ESC
            break

        # Check if window was closed via X button
        try:
            if cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                break
        except cv2.error:
            break

        # Maintain FPS
        sleep_time = interval - (time.time() - start)
        if sleep_time > 0:
            time.sleep(sleep_time)

    cap.release()
    cv2.destroyAllWindows()
    print(f"[\U0001f4f7] Camera mode ended.")


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="PPE Screen Overlay — Non-Invasive Detection")
    parser.add_argument("--fps", type=int, default=TARGET_FPS,
                        help=f"Target detection FPS (default: {TARGET_FPS})")
    parser.add_argument("--region", type=str, default=None,
                        help="Screen region as x,y,width,height (e.g., '100,100,800,600')")
    args = parser.parse_args()

    print(f"\n{'='*60}")
    print(f"  WAREHOUSE PPE OVERLAY — Non-Invasive Mode")
    print(f"  Detection FPS: {args.fps}")
    print(f"{'='*60}\n")

    # Load Models
    print("[1/3] Loading Person Detection Model...")
    person_model = YOLO(PERSON_MODEL)
    print(f"      [✓] {PERSON_MODEL} loaded.\n")

    print("[2/3] Loading Helmet Detection Model...")
    models_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
    os.makedirs(models_dir, exist_ok=True)
    helmet_path = download_helmet_model(models_dir)
    helmet_model = YOLO(helmet_path)
    print(f"      [✓] Helmet model loaded.\n")

    # Select Region
    if args.region:
        parts = list(map(int, args.region.split(",")))
        region = {"left": parts[0], "top": parts[1], "width": parts[2], "height": parts[3]}
        print(f"[3/3] Using provided region: {region}\n")
    else:
        print("[3/3] Select the screen region to monitor...")
        print("      A transparent overlay will appear. DRAG to select the video area.\n")
        selector = RegionSelector()
        region = selector.run()
        if region is None:
            print("[✗] No region selected. Exiting.")
            return
        print(f"      [✓] Region selected: {region['width']}x{region['height']} "
              f"at ({region['left']}, {region['top']})\n")

    # Create Overlay + Control Panel
    overlay = OverlayWindow(region, person_model, helmet_model, args.fps)

    # Start Detection Thread
    det_thread = threading.Thread(
        target=detection_thread,
        args=(overlay, person_model, helmet_model, args.fps),
        daemon=True
    )
    det_thread.start()

    # Run (main thread)
    overlay.run()

    print(f"\n{'='*60}")
    print(f"  Session ended.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
