"""
Warehouse Human Detection MVP
==============================
Non-invasive approach: processes a video file (e.g., screen recording of CCTV)
and overlays flashy bounding boxes on detected humans.

Usage:
    python detect_humans.py                         # Uses webcam (default)
    python detect_humans.py --source path/to/video.mp4  # Uses video file
    python detect_humans.py --source path/to/video.mp4 --save  # Saves output video
"""

import argparse
import time
import math
import cv2
import numpy as np
from ultralytics import YOLO


# ─── Configuration ───────────────────────────────────────────────────────────
MODEL_NAME = "yolo11n.pt"  # YOLOv11 Nano (fast). Use "yolo11m.pt" for better accuracy.
PERSON_CLASS_ID = 0         # COCO class 0 = 'person'
CONFIDENCE_THRESHOLD = 0.45

# ─── Visual Style ────────────────────────────────────────────────────────────
# Colors (BGR format for OpenCV)
COLOR_PRIMARY = (0, 255, 128)       # Neon green
COLOR_SECONDARY = (255, 200, 0)     # Cyan-ish
COLOR_ACCENT = (0, 140, 255)        # Orange accent
COLOR_BG = (20, 20, 20)             # Dark background for HUD
COLOR_WHITE = (255, 255, 255)
COLOR_GLOW = (0, 255, 128)          # Glow color

FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_SCALE_LABEL = 0.55
FONT_SCALE_HUD = 0.6
FONT_SCALE_TITLE = 0.8
FONT_THICKNESS = 2
BOX_THICKNESS = 2
CORNER_LENGTH = 20
CORNER_THICKNESS = 3


def draw_flashy_box(frame, x1, y1, x2, y2, confidence, person_id):
    """Draw a stylish bounding box with corner accents and glow effect."""
    h, w = frame.shape[:2]

    # ── Glow effect (subtle outer border) ──
    overlay = frame.copy()
    cv2.rectangle(overlay, (x1 - 2, y1 - 2), (x2 + 2, y2 + 2), COLOR_GLOW, 3)
    cv2.addWeighted(overlay, 0.3, frame, 0.7, 0, frame)

    # ── Main rectangle (thin) ──
    cv2.rectangle(frame, (x1, y1), (x2, y2), COLOR_PRIMARY, BOX_THICKNESS)

    # ── Corner accents (thick L-shapes) ──
    cl = CORNER_LENGTH
    ct = CORNER_THICKNESS
    # Top-left
    cv2.line(frame, (x1, y1), (x1 + cl, y1), COLOR_SECONDARY, ct)
    cv2.line(frame, (x1, y1), (x1, y1 + cl), COLOR_SECONDARY, ct)
    # Top-right
    cv2.line(frame, (x2, y1), (x2 - cl, y1), COLOR_SECONDARY, ct)
    cv2.line(frame, (x2, y1), (x2, y1 + cl), COLOR_SECONDARY, ct)
    # Bottom-left
    cv2.line(frame, (x1, y2), (x1 + cl, y2), COLOR_SECONDARY, ct)
    cv2.line(frame, (x1, y2), (x1, y2 - cl), COLOR_SECONDARY, ct)
    # Bottom-right
    cv2.line(frame, (x2, y2), (x2 - cl, y2), COLOR_SECONDARY, ct)
    cv2.line(frame, (x2, y2), (x2, y2 - cl), COLOR_SECONDARY, ct)

    # ── Label badge ──
    label = f"PERSON #{person_id}  {confidence:.0%}"
    (tw, th), _ = cv2.getTextSize(label, FONT, FONT_SCALE_LABEL, FONT_THICKNESS)
    badge_x1 = x1
    badge_y1 = y1 - th - 14
    badge_x2 = x1 + tw + 16
    badge_y2 = y1

    # Badge background with rounded feel
    cv2.rectangle(frame, (badge_x1, badge_y1), (badge_x2, badge_y2), COLOR_PRIMARY, -1)
    cv2.rectangle(frame, (badge_x1, badge_y1), (badge_x2, badge_y2), COLOR_SECONDARY, 1)
    cv2.putText(frame, label, (badge_x1 + 8, badge_y2 - 5),
                FONT, FONT_SCALE_LABEL, COLOR_BG, FONT_THICKNESS, cv2.LINE_AA)

    # ── Crosshair at center of person ──
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    cross_size = 8
    cv2.line(frame, (cx - cross_size, cy), (cx + cross_size, cy), COLOR_ACCENT, 1)
    cv2.line(frame, (cx, cy - cross_size), (cx, cy + cross_size), COLOR_ACCENT, 1)


def draw_hud(frame, fps, person_count, frame_num, total_frames):
    """Draw a heads-up display with stats."""
    h, w = frame.shape[:2]

    # ── Top bar ──
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 50), COLOR_BG, -1)
    cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)

    # Title
    cv2.putText(frame, "WAREHOUSE PPE MONITOR", (15, 33),
                FONT, FONT_SCALE_TITLE, COLOR_PRIMARY, 2, cv2.LINE_AA)

    # Live indicator (pulsing dot)
    pulse = int(abs(math.sin(time.time() * 3)) * 255)
    cv2.circle(frame, (w - 30, 25), 8, (0, 0, pulse), -1)
    cv2.putText(frame, "LIVE", (w - 75, 33),
                FONT, FONT_SCALE_HUD, (0, 0, 255), 2, cv2.LINE_AA)

    # ── Bottom stats bar ──
    overlay2 = frame.copy()
    cv2.rectangle(overlay2, (0, h - 45), (w, h), COLOR_BG, -1)
    cv2.addWeighted(overlay2, 0.7, frame, 0.3, 0, frame)

    # FPS
    fps_color = COLOR_PRIMARY if fps > 15 else (0, 0, 255)
    cv2.putText(frame, f"FPS: {fps:.1f}", (15, h - 15),
                FONT, FONT_SCALE_HUD, fps_color, 2, cv2.LINE_AA)

    # Person count
    cv2.putText(frame, f"PERSONS DETECTED: {person_count}", (200, h - 15),
                FONT, FONT_SCALE_HUD, COLOR_SECONDARY, 2, cv2.LINE_AA)

    # Progress bar (if video file)
    if total_frames > 0:
        progress = frame_num / total_frames
        bar_x = w - 250
        bar_w = 220
        bar_y = h - 25
        bar_h = 12
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (60, 60, 60), -1)
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + int(bar_w * progress), bar_y + bar_h), COLOR_ACCENT, -1)
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), COLOR_WHITE, 1)
        pct_text = f"{progress:.0%}"
        cv2.putText(frame, pct_text, (bar_x + bar_w + 8, bar_y + 11),
                    FONT, 0.4, COLOR_WHITE, 1, cv2.LINE_AA)

    # ── Scan line effect (horizontal line that sweeps down) ──
    scan_y = int((time.time() * 100) % h)
    overlay3 = frame.copy()
    cv2.line(overlay3, (0, scan_y), (w, scan_y), COLOR_PRIMARY, 1)
    cv2.addWeighted(overlay3, 0.15, frame, 0.85, 0, frame)


def main():
    parser = argparse.ArgumentParser(description="Warehouse Human Detection - PPE MVP")
    parser.add_argument("--source", type=str, default="0",
                        help="Path to video file, or '0' for webcam")
    parser.add_argument("--save", action="store_true",
                        help="Save output video to 'output_detected.mp4'")
    parser.add_argument("--model", type=str, default=MODEL_NAME,
                        help=f"YOLO model to use (default: {MODEL_NAME})")
    parser.add_argument("--conf", type=float, default=CONFIDENCE_THRESHOLD,
                        help=f"Confidence threshold (default: {CONFIDENCE_THRESHOLD})")
    args = parser.parse_args()

    # ── Load Model ──
    print(f"\n{'='*60}")
    print(f"  WAREHOUSE PPE MONITOR - Human Detection")
    print(f"  Model: {args.model}")
    print(f"  Source: {'Webcam' if args.source == '0' else args.source}")
    print(f"{'='*60}\n")

    model = YOLO(args.model)
    print("[✓] Model loaded successfully.\n")

    # ── Open Video Source ──
    source = int(args.source) if args.source.isdigit() else args.source
    cap = cv2.VideoCapture(source)

    if not cap.isOpened():
        print(f"[✗] ERROR: Cannot open video source: {args.source}")
        print("    Make sure the file path is correct or webcam is connected.")
        return

    frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30

    print(f"[✓] Video opened: {frame_w}x{frame_h} @ {src_fps:.0f}fps")
    if total_frames > 0:
        print(f"    Total frames: {total_frames} ({total_frames/src_fps:.1f}s)")
    print()

    # ── Output Writer ──
    writer = None
    if args.save:
        out_path = "output_detected.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(out_path, fourcc, src_fps, (frame_w, frame_h))
        print(f"[✓] Saving output to: {out_path}\n")

    # ── Processing Loop ──
    frame_num = 0
    prev_time = time.time()
    fps = 0.0

    print("[►] Processing... Press 'Q' to quit.\n")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("\n[✓] End of video reached.")
            break

        frame_num += 1

        # Run YOLO inference (only detect persons)
        results = model(frame, classes=[PERSON_CLASS_ID], conf=args.conf, verbose=False)

        # Count persons
        person_count = 0

        for result in results:
            boxes = result.boxes
            if boxes is not None:
                for i, box in enumerate(boxes):
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    conf = float(box.conf[0])
                    person_count += 1
                    draw_flashy_box(frame, x1, y1, x2, y2, conf, person_count)

        # Calculate FPS
        current_time = time.time()
        fps = 1.0 / (current_time - prev_time) if (current_time - prev_time) > 0 else 0
        prev_time = current_time

        # Draw HUD
        draw_hud(frame, fps, person_count, frame_num, total_frames)

        # Display
        cv2.imshow("Warehouse PPE Monitor - Human Detection", frame)

        # Save frame
        if writer:
            writer.write(frame)

        # Keyboard control
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q') or key == ord('Q'):
            print("\n[✗] Quit by user.")
            break
        elif key == ord(' '):  # Pause on spacebar
            print("[⏸] Paused. Press any key to resume...")
            cv2.waitKey(0)

    # ── Cleanup ──
    cap.release()
    if writer:
        writer.release()
        print(f"[✓] Output saved.")
    cv2.destroyAllWindows()

    print(f"\n{'='*60}")
    print(f"  Summary: Processed {frame_num} frames")
    print(f"  Average FPS: {fps:.1f}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
