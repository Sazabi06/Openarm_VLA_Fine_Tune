#!/usr/bin/env python3
"""
Quick camera viewer — shows both RealSense camera feeds in OpenCV windows.
Use this to verify cameras are working before starting inference.

Usage:
    python3 camera_check.py --head-serial 243122070766 --wrist-serial 335122273029
"""
import argparse
import sys
import time

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--head-serial", default="243122070766")
    parser.add_argument("--wrist-serial", default="335122273029")
    args = parser.parse_args()

    import pyrealsense2 as rs
    import numpy as np
    import cv2

    # List connected cameras
    ctx = rs.context()
    devices = ctx.query_devices()
    print(f"Found {len(devices)} RealSense device(s):")
    for d in devices:
        sn = d.get_info(rs.camera_info.serial_number)
        name = d.get_info(rs.camera_info.name)
        print(f"  {sn} — {name}")

    if len(devices) == 0:
        print("❌ No cameras found!")
        sys.exit(1)

    # Start head camera
    print(f"\nStarting head camera ({args.head_serial})...")
    pipe_head = rs.pipeline()
    cfg_head = rs.config()
    cfg_head.enable_device(args.head_serial)
    cfg_head.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
    try:
        pipe_head.start(cfg_head)
        print("  ✅ Head camera started")
    except RuntimeError as e:
        print(f"  ❌ Head camera failed: {e}")
        sys.exit(1)

    # Start wrist camera
    print(f"Starting wrist camera ({args.wrist_serial})...")
    pipe_wrist = rs.pipeline()
    cfg_wrist = rs.config()
    cfg_wrist.enable_device(args.wrist_serial)
    cfg_wrist.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
    try:
        pipe_wrist.start(cfg_wrist)
        print("  ✅ Wrist camera started")
    except RuntimeError as e:
        print(f"  ❌ Wrist camera failed: {e}")
        pipe_head.stop()
        sys.exit(1)

    time.sleep(1.0)
    print("\n✅ Both cameras streaming. Press 'q' to quit.\n")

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

            # Convert RGB to BGR for OpenCV display
            head_bgr = cv2.cvtColor(head_img, cv2.COLOR_RGB2BGR)
            wrist_bgr = cv2.cvtColor(wrist_img, cv2.COLOR_RGB2BGR)

            # Add labels
            cv2.putText(head_bgr, "HEAD", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            cv2.putText(wrist_bgr, "WRIST", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)

            cv2.imshow("Head Camera", head_bgr)
            cv2.imshow("Wrist Camera", wrist_bgr)

            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

    except KeyboardInterrupt:
        pass
    finally:
        pipe_head.stop()
        pipe_wrist.stop()
        cv2.destroyAllWindows()
        print("Done.")


if __name__ == "__main__":
    main()
