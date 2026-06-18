#!/usr/bin/env python3
"""
Live camera viewer for GR00T inference debugging.
Shows head (D435i) and wrist (D405) camera feeds side by side.

Usage (Terminal 4, conda env):
    conda activate gr00t
    python3 view_cameras.py
"""

import numpy as np

try:
    import pyrealsense2 as rs
except ImportError:
    print("ERROR: pyrealsense2 not installed. Run: pip install pyrealsense2")
    exit(1)

try:
    import cv2
except ImportError:
    print("ERROR: opencv not installed. Run: pip install opencv-python")
    exit(1)

HEAD_SERIAL = "243122070766"    # D435i
WRIST_SERIAL = "335122273029"   # D405

# Start head camera
pipe_head = rs.pipeline()
cfg_head = rs.config()
cfg_head.enable_device(HEAD_SERIAL)
cfg_head.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
try:
    pipe_head.start(cfg_head)
    print(f"✅ Head camera ({HEAD_SERIAL}) started")
except RuntimeError as e:
    print(f"❌ Head camera failed: {e}")
    exit(1)

# Start wrist camera
pipe_wrist = rs.pipeline()
cfg_wrist = rs.config()
cfg_wrist.enable_device(WRIST_SERIAL)
cfg_wrist.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
try:
    pipe_wrist.start(cfg_wrist)
    print(f"✅ Wrist camera ({WRIST_SERIAL}) started")
except RuntimeError as e:
    print(f"❌ Wrist camera failed: {e}")
    pipe_head.stop()
    exit(1)

print("\nShowing camera feeds. Press 'q' to quit.\n")
print("Left = Head camera (D435i) | Right = Wrist camera (D405)")

try:
    while True:
        head_frames = pipe_head.wait_for_frames(timeout_ms=3000)
        wrist_frames = pipe_wrist.wait_for_frames(timeout_ms=3000)

        head_color = head_frames.get_color_frame()
        wrist_color = wrist_frames.get_color_frame()

        if not head_color or not wrist_color:
            continue

        head_img = np.asanyarray(head_color.get_data())
        wrist_img = np.asanyarray(wrist_color.get_data())

        # Convert RGB → BGR for OpenCV
        head_bgr = cv2.cvtColor(head_img, cv2.COLOR_RGB2BGR)
        wrist_bgr = cv2.cvtColor(wrist_img, cv2.COLOR_RGB2BGR)

        # Add labels
        cv2.putText(head_bgr, "HEAD (D435i)", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.putText(wrist_bgr, "WRIST (D405)", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)

        # Side by side
        combined = np.hstack([head_bgr, wrist_bgr])
        cv2.imshow("GR00T Camera View", combined)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

except KeyboardInterrupt:
    pass

finally:
    pipe_head.stop()
    pipe_wrist.stop()
    cv2.destroyAllWindows()
    print("Cameras stopped.")
