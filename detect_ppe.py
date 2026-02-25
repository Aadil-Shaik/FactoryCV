"""
Warehouse PPE Detection MVP — Human + Helmet Detection
========================================================
Non-invasive approach: processes a video file (screen recording of CCTV)
and overlays flashy bounding boxes with safety compliance status.

Pipeline:
  1. Detect all persons (YOLOv11 pre-trained on COCO)
  2. Detect helmets/no-helmets (YOLOv8n fine-tuned on hard hat dataset)
  3. Associate helmet ↔ person using spatial overlap
  4. Green box = SAFE (helmet detected), Red box = VIOLATION (no helmet)

Usage:
    python detect_ppe.py --source path/to/video.mp4
    python detect_ppe.py --source path/to/video.mp4 --save
    python detect_ppe.py                                    # Webcam
"""

import argparse
import time
import math
import os
import cv2
import numpy as np
from ultralytics import YOLO
from huggingface_hub import hf_hub_download


# ─── Configuration ───────────────────────────────────────────────────────────
PERSON_MODEL = "yolo11n.pt"
HELMET_MODEL_REPO = "keremberke/yolov8n-hard-hat-detection"
HELMET_MODEL_FILE = "best.pt"

PERSON_CLASS_ID = 0         # COCO class 0 = 'person'
PERSON_CONF = 0.45
HELMET_CONF = 0.30          # Lower threshold to catch more helmets

# Helmet model classes (from the HuggingFace model)
# 0: 'Hardhat', 1: 'NO-Hardhat'
HARDHAT_CLASS = 0
NO_HARDHAT_CLASS = 1

# How much of the person's upper body to check for helmet (top X%)
HEAD_REGION_RATIO = 0.35


# ─── Visual Style ────────────────────────────────────────────────────────────
# Status Colors (BGR)
COLOR_SAFE = (0, 230, 0)            # Bright green
COLOR_SAFE_GLOW = (0, 180, 0)
COLOR_VIOLATION = (0, 0, 255)       # Bright red
COLOR_VIOLATION_GLOW = (0, 0, 200)
COLOR_UNKNOWN = (0, 200, 255)       # Yellow/amber — no helmet data

COLOR_HUD_BG = (15, 15, 15)
COLOR_WHITE = (255, 255, 255)
COLOR_CYAN = (255, 220, 0)
COLOR_ACCENT = (0, 140, 255)

FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_BOLD = cv2.FONT_HERSHEY_DUPLEX
CORNER_LEN = 22
CORNER_THICK = 3


def iou(box_a, box_b):
    """Calculate Intersection over Union between two boxes [x1,y1,x2,y2]."""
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
    return iou(helmet_box, head_region) > 0.05  # Any meaningful overlap


def draw_corners(frame, x1, y1, x2, y2, color, thickness=CORNER_THICK, length=CORNER_LEN):
    """Draw corner bracket accents."""
    cl = length
    # Top-left
    cv2.line(frame, (x1, y1), (x1 + cl, y1), color, thickness)
    cv2.line(frame, (x1, y1), (x1, y1 + cl), color, thickness)
    # Top-right
    cv2.line(frame, (x2, y1), (x2 - cl, y1), color, thickness)
    cv2.line(frame, (x2, y1), (x2, y1 + cl), color, thickness)
    # Bottom-left
    cv2.line(frame, (x1, y2), (x1 + cl, y2), color, thickness)
    cv2.line(frame, (x1, y2), (x1, y2 - cl), color, thickness)
    # Bottom-right
    cv2.line(frame, (x2, y2), (x2 - cl, y2), color, thickness)
    cv2.line(frame, (x2, y2), (x2, y2 - cl), color, thickness)


def draw_person_box(frame, x1, y1, x2, y2, person_id, status, conf):
    """
    Draw a person bounding box with safety status.
    status: 'safe', 'violation', or 'unknown'
    """
    if status == "safe":
        color = COLOR_SAFE
        glow = COLOR_SAFE_GLOW
        label = f"SAFE #{person_id}"
        icon = "[H]"  # Helmet icon placeholder
    elif status == "violation":
        color = COLOR_VIOLATION
        glow = COLOR_VIOLATION_GLOW
        label = f"VIOLATION #{person_id}"
        icon = "[!]"
    else:
        color = COLOR_UNKNOWN
        glow = COLOR_UNKNOWN
        label = f"PERSON #{person_id}"
        icon = "[?]"

    # Glow overlay
    overlay = frame.copy()
    cv2.rectangle(overlay, (x1 - 2, y1 - 2), (x2 + 2, y2 + 2), glow, 4)
    cv2.addWeighted(overlay, 0.35, frame, 0.65, 0, frame)

    # Main box
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

    # Corner accents
    draw_corners(frame, x1, y1, x2, y2, color)

    # Status badge at top
    badge_text = f"{icon} {label}  {conf:.0%}"
    (tw, th), _ = cv2.getTextSize(badge_text, FONT, 0.5, 2)
    badge_h = th + 14
    badge_w = tw + 16

    cv2.rectangle(frame, (x1, y1 - badge_h), (x1 + badge_w, y1), color, -1)
    cv2.putText(frame, badge_text, (x1 + 8, y1 - 6),
                FONT, 0.5, COLOR_WHITE if status == "violation" else COLOR_HUD_BG,
                2, cv2.LINE_AA)

    # Pulsing border for violations
    if status == "violation":
        pulse = abs(math.sin(time.time() * 4))
        if pulse > 0.5:
            cv2.rectangle(frame, (x1 - 3, y1 - 3), (x2 + 3, y2 + 3), COLOR_VIOLATION, 3)

    # Crosshair at center
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    cv2.line(frame, (cx - 8, cy), (cx + 8, cy), color, 1)
    cv2.line(frame, (cx, cy - 8), (cx, cy + 8), color, 1)


def draw_helmet_indicator(frame, hx1, hy1, hx2, hy2, is_hardhat, conf):
    """Draw a small indicator around detected helmet."""
    color = COLOR_SAFE if is_hardhat else COLOR_VIOLATION
    label = "HELMET" if is_hardhat else "NO HELMET"
    cv2.rectangle(frame, (hx1, hy1), (hx2, hy2), color, 1)
    cv2.putText(frame, f"{label} {conf:.0%}", (hx1, hy1 - 4),
                FONT, 0.35, color, 1, cv2.LINE_AA)


def draw_hud(frame, fps, safe_count, violation_count, unknown_count, frame_num, total_frames):
    """Draw the full heads-up display."""
    h, w = frame.shape[:2]

    # ── Top bar ──
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 55), COLOR_HUD_BG, -1)
    cv2.addWeighted(overlay, 0.8, frame, 0.2, 0, frame)

    # Title
    cv2.putText(frame, "WAREHOUSE PPE MONITOR", (15, 25),
                FONT_BOLD, 0.7, COLOR_CYAN, 1, cv2.LINE_AA)
    cv2.putText(frame, "Human + Helmet Detection", (15, 45),
                FONT, 0.45, (150, 150, 150), 1, cv2.LINE_AA)

    # Live indicator
    pulse = int(abs(math.sin(time.time() * 3)) * 255)
    cv2.circle(frame, (w - 30, 28), 8, (0, 0, pulse), -1)
    cv2.putText(frame, "LIVE", (w - 78, 35),
                FONT, 0.55, (0, 0, 255), 2, cv2.LINE_AA)

    # ── Bottom stats bar ──
    overlay2 = frame.copy()
    cv2.rectangle(overlay2, (0, h - 55), (w, h), COLOR_HUD_BG, -1)
    cv2.addWeighted(overlay2, 0.8, frame, 0.2, 0, frame)

    # Stats
    x_pos = 15
    # FPS
    fps_color = COLOR_SAFE if fps > 10 else COLOR_VIOLATION
    cv2.putText(frame, f"FPS: {fps:.1f}", (x_pos, h - 30),
                FONT, 0.5, fps_color, 1, cv2.LINE_AA)
    x_pos += 110

    # Safe count
    cv2.circle(frame, (x_pos, h - 33), 6, COLOR_SAFE, -1)
    cv2.putText(frame, f"SAFE: {safe_count}", (x_pos + 12, h - 28),
                FONT, 0.5, COLOR_SAFE, 1, cv2.LINE_AA)
    x_pos += 120

    # Violation count
    cv2.circle(frame, (x_pos, h - 33), 6, COLOR_VIOLATION, -1)
    cv2.putText(frame, f"VIOLATIONS: {violation_count}", (x_pos + 12, h - 28),
                FONT, 0.5, COLOR_VIOLATION, 1, cv2.LINE_AA)
    x_pos += 170

    # Unknown count
    cv2.circle(frame, (x_pos, h - 33), 6, COLOR_UNKNOWN, -1)
    cv2.putText(frame, f"UNCHECKED: {unknown_count}", (x_pos + 12, h - 28),
                FONT, 0.5, COLOR_UNKNOWN, 1, cv2.LINE_AA)

    # Compliance percentage
    total = safe_count + violation_count
    if total > 0:
        compliance = safe_count / total * 100
        comp_color = COLOR_SAFE if compliance >= 80 else COLOR_VIOLATION
        comp_text = f"COMPLIANCE: {compliance:.0f}%"
    else:
        comp_color = (150, 150, 150)
        comp_text = "COMPLIANCE: --"
    cv2.putText(frame, comp_text, (15, h - 8),
                FONT_BOLD, 0.55, comp_color, 1, cv2.LINE_AA)

    # Progress bar
    if total_frames > 0:
        progress = frame_num / total_frames
        bar_x = w - 250
        bar_w = 220
        bar_y = h - 20
        bar_h = 10
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (50, 50, 50), -1)
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + int(bar_w * progress), bar_y + bar_h), COLOR_ACCENT, -1)
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), COLOR_WHITE, 1)
        cv2.putText(frame, f"{progress:.0%}", (bar_x + bar_w + 5, bar_y + 10),
                    FONT, 0.35, COLOR_WHITE, 1, cv2.LINE_AA)

    # Scan line
    scan_y = int((time.time() * 80) % h)
    overlay3 = frame.copy()
    cv2.line(overlay3, (0, scan_y), (w, scan_y), COLOR_CYAN, 1)
    cv2.addWeighted(overlay3, 0.12, frame, 0.88, 0, frame)


def download_helmet_model(models_dir):
    """Download the pre-trained helmet detection model from HuggingFace."""
    model_path = os.path.join(models_dir, "helmet_best.pt")
    if os.path.exists(model_path):
        print(f"[✓] Helmet model found at: {model_path}")
        return model_path

    print(f"[↓] Downloading helmet detection model from HuggingFace...")
    print(f"    Repo: {HELMET_MODEL_REPO}")
    downloaded = hf_hub_download(
        repo_id=HELMET_MODEL_REPO,
        filename=HELMET_MODEL_FILE,
        local_dir=models_dir,
    )
    # Rename to something clearer
    if os.path.exists(downloaded):
        os.rename(downloaded, model_path)
    print(f"[✓] Helmet model saved to: {model_path}")
    return model_path


def main():
    parser = argparse.ArgumentParser(description="Warehouse PPE Detection - Human + Helmet")
    parser.add_argument("--source", type=str, default="0",
                        help="Path to video file, or '0' for webcam")
    parser.add_argument("--save", action="store_true",
                        help="Save output video to 'output_ppe_detected.mp4'")
    parser.add_argument("--person-model", type=str, default=PERSON_MODEL,
                        help=f"Person detection model (default: {PERSON_MODEL})")
    parser.add_argument("--person-conf", type=float, default=PERSON_CONF,
                        help=f"Person confidence threshold (default: {PERSON_CONF})")
    parser.add_argument("--helmet-conf", type=float, default=HELMET_CONF,
                        help=f"Helmet confidence threshold (default: {HELMET_CONF})")
    args = parser.parse_args()

    # ── Banner ──
    print(f"\n{'='*60}")
    print(f"  WAREHOUSE PPE MONITOR")
    print(f"  Human Detection + Helmet Compliance")
    print(f"  Person Model : {args.person_model}")
    print(f"  Helmet Model : {HELMET_MODEL_REPO}")
    print(f"  Source        : {'Webcam' if args.source == '0' else args.source}")
    print(f"{'='*60}\n")

    # ── Load Models ──
    print("[1/3] Loading Person Detection Model...")
    person_model = YOLO(args.person_model)
    print(f"      [✓] {args.person_model} loaded.\n")

    print("[2/3] Loading Helmet Detection Model...")
    models_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
    os.makedirs(models_dir, exist_ok=True)
    helmet_model_path = download_helmet_model(models_dir)
    helmet_model = YOLO(helmet_model_path)
    print(f"      [✓] Helmet model loaded.\n")

    # ── Open Video ──
    print("[3/3] Opening video source...")
    source = int(args.source) if args.source.isdigit() else args.source
    cap = cv2.VideoCapture(source)

    if not cap.isOpened():
        print(f"[✗] ERROR: Cannot open video source: {args.source}")
        return

    frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30

    print(f"      [✓] Video: {frame_w}x{frame_h} @ {src_fps:.0f}fps")
    if total_frames > 0:
        print(f"          Frames: {total_frames} ({total_frames/src_fps:.1f}s)")
    print()

    # ── Output Writer ──
    writer = None
    if args.save:
        out_path = "output_ppe_detected.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(out_path, fourcc, src_fps, (frame_w, frame_h))
        print(f"[✓] Saving to: {out_path}\n")

    # ── Processing Loop ──
    frame_num = 0
    prev_time = time.time()
    fps = 0.0

    # Running totals for compliance
    total_safe = 0
    total_violations = 0

    print("[►] Processing... Press 'Q' to quit, SPACE to pause.\n")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("\n[✓] End of video reached.")
            break

        frame_num += 1

        # ── Step 1: Detect Persons ──
        person_results = person_model(frame, classes=[PERSON_CLASS_ID],
                                       conf=args.person_conf, verbose=False)

        persons = []  # List of (x1, y1, x2, y2, conf)
        for result in person_results:
            if result.boxes is not None:
                for box in result.boxes:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    conf = float(box.conf[0])
                    persons.append((x1, y1, x2, y2, conf))

        # ── Step 2: Detect Helmets ──
        helmet_results = helmet_model(frame, conf=args.helmet_conf, verbose=False)

        helmets = []   # (x1, y1, x2, y2, class_id, conf)
        for result in helmet_results:
            if result.boxes is not None:
                for box in result.boxes:
                    hx1, hy1, hx2, hy2 = map(int, box.xyxy[0])
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    helmets.append((hx1, hy1, hx2, hy2, cls_id, conf))

        # ── Step 3: Associate Helmets with Persons ──
        safe_count = 0
        violation_count = 0
        unknown_count = 0

        for pid, (px1, py1, px2, py2, p_conf) in enumerate(persons, 1):
            status = "unknown"  # Default

            # Check all helmet detections for this person
            best_helmet = None
            best_overlap = 0

            for (hx1, hy1, hx2, hy2, cls_id, h_conf) in helmets:
                if box_in_region([hx1, hy1, hx2, hy2], [px1, py1, px2, py2]):
                    overlap = iou([hx1, hy1, hx2, hy2],
                                  [px1, py1, px2, py1 + int((py2 - py1) * HEAD_REGION_RATIO)])
                    if overlap > best_overlap:
                        best_overlap = overlap
                        best_helmet = (hx1, hy1, hx2, hy2, cls_id, h_conf)

            if best_helmet is not None:
                hx1, hy1, hx2, hy2, cls_id, h_conf = best_helmet
                if cls_id == HARDHAT_CLASS:
                    status = "safe"
                    safe_count += 1
                else:
                    status = "violation"
                    violation_count += 1
                # Draw helmet indicator
                draw_helmet_indicator(frame, hx1, hy1, hx2, hy2,
                                      cls_id == HARDHAT_CLASS, h_conf)
            else:
                # No helmet detection associated — could be a violation or just too far
                # For now, mark as unknown (might be angle/distance issue)
                unknown_count += 1

            draw_person_box(frame, px1, py1, px2, py2, pid, status, p_conf)

        # Update running totals
        total_safe += safe_count
        total_violations += violation_count

        # FPS calculation
        current_time = time.time()
        fps = 1.0 / (current_time - prev_time) if (current_time - prev_time) > 0 else 0
        prev_time = current_time

        # Draw HUD
        draw_hud(frame, fps, safe_count, violation_count, unknown_count,
                 frame_num, total_frames)

        # Display
        cv2.imshow("Warehouse PPE Monitor - Helmet Detection", frame)

        if writer:
            writer.write(frame)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q') or key == ord('Q'):
            print("\n[✗] Quit by user.")
            break
        elif key == ord(' '):
            print("[⏸] Paused. Press any key to resume...")
            cv2.waitKey(0)

    # ── Cleanup ──
    cap.release()
    if writer:
        writer.release()
        print(f"[✓] Output saved.")
    cv2.destroyAllWindows()

    # ── Summary ──
    print(f"\n{'='*60}")
    print(f"  SESSION SUMMARY")
    print(f"  Frames Processed : {frame_num}")
    print(f"  Total Safe       : {total_safe} detections")
    print(f"  Total Violations : {total_violations} detections")
    if (total_safe + total_violations) > 0:
        rate = total_safe / (total_safe + total_violations) * 100
        print(f"  Compliance Rate  : {rate:.1f}%")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
