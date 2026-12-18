"""Standalone OpenCV webcam preview process to avoid Qt plugin conflicts with PyQt5."""

from __future__ import annotations

import sys


def main() -> int:
    import cv2

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        return 2

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                return 3
            cv2.imshow("webcam", frame)
            if cv2.waitKey(30) == 27:  # ESC key closes the camera feed
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
