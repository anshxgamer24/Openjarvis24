"""JARVIS Shared Vision: hand-mouse plus face recognition in ONE webcam loop.

Standalone companion for JARVIS voice assistant. Runs locally and never stores
webcam frames. The MediaPipe model bundle is downloaded once from Google's
official MediaPipe model hosting if not present alongside this script.

Gestures:
    Open palm for 1.2s: arm/disarm hand control.
    Point with index finger (other fingers curled): move mouse.
    Touch thumb to index finger and release: left-click.
    Hold thumb-to-index pinch for 0.75s: drag while pinched.
    Touch thumb to middle finger: right-click.
    Hold index + middle fingers up and move vertically: scroll.
    Press Q or Esc in webcam window: quit. Move physical mouse to the extreme
    upper-left corner to trigger PyAutoGUI's emergency failsafe.
"""

from __future__ import annotations

from collections import deque
import math
import os
from pathlib import Path
import sys
import time
from urllib.request import urlopen

MODEL_URL = (
    'https://storage.googleapis.com/mediapipe-models/'
    'hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'
)
MODEL_FILE = Path(__file__).with_name('hand_landmarker.task')
WINDOW_NAME = 'JARVIS | Hands + Face (Q or Esc to quit)'
FACE_MODEL_FILE = Path.home() / '.jarvis-face' / 'owner_face.yml'
FACE_MATCH_THRESHOLD = float(os.environ.get('JARVIS_FACE_DISTANCE', '68'))
FACE_INTERVAL_SECONDS = 0.65
CAMERA_INDEX = int(os.environ.get('JARVIS_HAND_CAMERA', '0'))
# Higher sensitivity requires less hand travel to reach the opposite edge.
# Change this number through the JARVIS_HAND_SPEED environment variable or
# press + / - while the camera preview is focused.
DEFAULT_SPEED = 1.5
MIN_SPEED = 0.8
MAX_SPEED = 2.5



def ensure_model() -> Path:
    if MODEL_FILE.is_file() and MODEL_FILE.stat().st_size > 100_000:
        return MODEL_FILE
    print('Downloading official MediaPipe Hand Landmarker model (one-time setup)...')
    temp = MODEL_FILE.with_suffix('.part')
    try:
        with urlopen(MODEL_URL, timeout=35) as response, temp.open('wb') as output:
            while True:
                chunk = response.read(1024 * 128)
                if not chunk:
                    break
                output.write(chunk)
        if temp.stat().st_size < 100_000:
            raise ValueError('Downloaded model is unexpectedly small')
        temp.replace(MODEL_FILE)
        print('Hand model saved to:', MODEL_FILE)
        return MODEL_FILE
    except Exception as exc:
        temp.unlink(missing_ok=True)
        raise RuntimeError(
            'Unable to download the hand-tracking model automatically.\n'
            f'Open this official link in a browser:\n{MODEL_URL}\n'
            f'Save it as: {MODEL_FILE}\n'
            f'Download error: {exc}'
        ) from exc


def distance(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def finger_up(points, tip: int, pip: int) -> bool:
    # Works best with fingers pointing toward the top of the camera image.
    return points[tip].y < points[pip].y - 0.018


def is_open_palm(points) -> bool:
    return all(finger_up(points, tip, pip) for tip, pip in (
        (8, 6), (12, 10), (16, 14), (20, 18)
    ))


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def screen_xy(point, width: int, height: int, speed: float = DEFAULT_SPEED) -> tuple[int, int]:
    # Shrink the tracked hand's active rectangle as speed increases, so a
    # smaller hand movement covers more of the screen. Preserve center point.
    # Always stay away from the top-left failsafe corner.
    speed = clamp(speed, MIN_SPEED, MAX_SPEED)
    active_width = 0.72 / speed
    active_height = 0.74 / speed
    x = clamp((point.x - (1 - active_width) / 2) / active_width, 0, 1)
    y = clamp((point.y - (1 - active_height) / 2) / active_height, 0, 1)
    return int(12 + x * max(1, width - 24)), int(12 + y * max(1, height - 24))


def accelerate_pointer(current_x: float, current_y: float, target_x: int, target_y: int, width: int, height: int) -> tuple[float, float]:
    # Adaptive smoothing: moves quickly across longer distances but retains
    # enough smoothing for short movements and accurate clicks.
    distance_px = math.hypot(target_x - current_x, target_y - current_y)
    alpha = clamp(0.67 + distance_px / max(1, min(width, height)) * 0.25, 0.67, 0.92)
    return current_x + alpha * (target_x - current_x), current_y + alpha * (target_y - current_y)


def prepare_face(cv2):
    """Use the EXISTING enrolled face template; no second camera opens.

    This checks for a possible enrolled-face match for display only. It does
    NOT authenticate users or authorize any mouse or voice command.
    """
    if not FACE_MODEL_FILE.is_file():
        print('[Face] No saved face template. Enroll first using the provided enrollment command.')
        return None, None
    if not hasattr(cv2, 'face') or not hasattr(cv2.face, 'LBPHFaceRecognizer_create'):
        print('[Face] cv2.face unavailable; install opencv-contrib-python 4.13.0.92.')
        return None, None
    path = Path(cv2.data.haarcascades) / 'haarcascade_frontalface_default.xml'
    if not path.is_file():
        print(f'[Face] Missing Haar cascade: {path}')
        return None, None
    detector = cv2.CascadeClassifier(str(path))
    if detector.empty():
        print('[Face] Could not load face detector.')
        return None, None
    recognizer = cv2.face.LBPHFaceRecognizer_create()
    try:
        recognizer.read(str(FACE_MODEL_FILE))
    except (OSError, cv2.error) as exc:
        print(f'[Face] Could not read enrolled template: {exc}')
        return None, None
    print('[Face] Recognition active on SAME webcam as hand tracking. Status is informational only.')
    return detector, recognizer


def update_face_status(cv2, frame, detector, recognizer, votes: deque[bool], previous: str) -> tuple[str, list[tuple[int,int,int,int]]]:
    """Periodic CPU-light face recognition; never saves images to disk."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    regions = detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(88, 88))
    rectangles = [tuple(int(v) for v in region) for region in regions]
    if len(rectangles) != 1:
        votes.clear()
        return ('FACE: SHOW FACE' if not rectangles else 'FACE: MULTIPLE PEOPLE'), rectangles
    x, y, w, h = rectangles[0]
    face = gray[y:y+h, x:x+w]
    if face.size == 0:
        votes.clear()
        return 'FACE: WAIT', rectangles
    face = cv2.resize(face, (160, 160), interpolation=cv2.INTER_AREA)
    face = cv2.equalizeHist(face)
    label, dist = recognizer.predict(face)
    votes.append(label == 1 and dist <= FACE_MATCH_THRESHOLD)
    if len(votes) >= 3 and sum(votes) >= 3:
        return 'FACE: ENROLLED FACE MATCH', rectangles
    return 'FACE: CHECKING / NO MATCH', rectangles


def run(should_stop=None, camera_index: int | None = None, enable_face: bool = True) -> int:
    try:
        import cv2
        import mediapipe as mp
        import numpy as np
        import pyautogui as gui
    except ImportError as exc:
        print('Missing dependency:', exc)
        print('Install: uv pip install --python "%USERPROFILE%\\jarvis-handsfree-env\\Scripts\\python.exe" mediapipe==0.10.32 pyautogui')
        return 1

    face_detector, face_recognizer = prepare_face(cv2) if enable_face else (None, None)

    try:
        model_path = ensure_model()
    except RuntimeError as exc:
        print(exc)
        return 1

    gui.FAILSAFE = True
    gui.PAUSE = 0.0
    width, height = gui.size()

    capture = cv2.VideoCapture(CAMERA_INDEX if camera_index is None else camera_index, cv2.CAP_DSHOW) if sys.platform == 'win32' else cv2.VideoCapture(CAMERA_INDEX if camera_index is None else camera_index)
    if not capture.isOpened():
        capture.release()
        capture = cv2.VideoCapture(CAMERA_INDEX if camera_index is None else camera_index)
    if not capture.isOpened():
        print('Cannot open webcam. Close any other app that is using the camera, then retry.')
        return 1
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    # Some Windows camera drivers ignore this, but where supported it prevents
    # a queue of old frames from making the pointer feel delayed.
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    options = mp.tasks.vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.60,
        min_hand_presence_confidence=0.60,
        min_tracking_confidence=0.60,
    )

    armed = False
    palm_since: float | None = None
    palm_latched = False
    pinching = False
    pinch_since = 0.0
    dragging = False
    right_pinching = False
    scroll_previous: float | None = None
    scroll_accumulator = 0.0
    last_time_ms = 0
    pointer_x, pointer_y = gui.position()
    last_gesture = 'HOLD OPEN PALM TO ENABLE'
    last_click_time = 0.0
    try:
        speed = clamp(float(os.environ.get('JARVIS_HAND_SPEED', str(DEFAULT_SPEED))), MIN_SPEED, MAX_SPEED)
    except ValueError:
        speed = DEFAULT_SPEED
    face_status = 'FACE: NOT ENROLLED' if enable_face and face_detector is None else ('FACE: SCANNING' if enable_face else 'FACE: DISABLED')
    last_face_check = 0.0
    face_boxes: list[tuple[int,int,int,int]] = []
    face_votes: deque[bool] = deque(maxlen=5)
    previously_matched = False
    frames = 0
    fps = 0.0
    fps_since = time.monotonic()

    print('\nJARVIS HAND MOUSE — LOCAL WEBCAM CONTROL')
    print('Show your OPEN PALM for ~1.2 seconds to enable/disable control.')
    print('Point index=move | thumb+index pinch=click | hold pinch=drag')
    print('Thumb+middle pinch=right click | two fingers vertical=scroll')
    print('Press + to increase cursor speed, - to slow down (in webcam window).')
    print('Q/Esc=quit BOTH hand + voice | Upper-left corner with physical mouse=emergency stop.')

    try:
        with mp.tasks.vision.HandLandmarker.create_from_options(options) as landmarker:
            while True:
                if should_stop is not None and should_stop():
                    print('Voice assistant stopped; stopping camera too.')
                    break
                ok, frame = capture.read()
                if not ok:
                    print('Webcam stopped supplying frames.')
                    break
                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
                stamp = max(time.monotonic_ns() // 1_000_000, last_time_ms + 1)
                last_time_ms = stamp
                result = landmarker.detect_for_video(mp_image, stamp)
                now = time.monotonic()
                if face_detector is not None and face_recognizer is not None and now - last_face_check >= FACE_INTERVAL_SECONDS:
                    try:
                        face_status, face_boxes = update_face_status(cv2, frame, face_detector, face_recognizer, face_votes, face_status)
                        if face_status == 'FACE: ENROLLED FACE MATCH' and not previously_matched:
                            print('[Face] Enrolled face recognized (not a secure identity check).', flush=True)
                        previously_matched = face_status == 'FACE: ENROLLED FACE MATCH'
                    except cv2.error as exc:
                        face_status = 'FACE: CHECK ERROR'
                        face_boxes = []
                        print('[Face] Camera face check error:', exc)
                    last_face_check = now
                for fx, fy, fw, fh in face_boxes:
                    cv2.rectangle(frame, (fx, fy), (fx + fw, fy + fh), (95, 225, 115) if previously_matched else (80, 160, 245), 2)
                frames += 1
                if now - fps_since >= 1:
                    fps = frames / (now - fps_since)
                    frames = 0
                    fps_since = now
                has_hand = bool(result.hand_landmarks)
                if has_hand:
                    points = result.hand_landmarks[0]
                    # Draw the finger/key-point overlay.
                    h, w = frame.shape[:2]
                    for point in points:
                        cv2.circle(frame, (int(point.x * w), int(point.y * h)), 3, (0, 225, 255), -1)
                    for i, j in ((0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),
                                 (5,9),(9,10),(10,11),(11,12),(9,13),(13,14),(14,15),
                                 (15,16),(13,17),(17,18),(18,19),(19,20),(0,17)):
                        pa, pb = points[i], points[j]
                        cv2.line(frame, (int(pa.x*w),int(pa.y*h)), (int(pb.x*w),int(pb.y*h)), (90,185,255), 1)

                    palm = is_open_palm(points)
                    if palm:
                        if palm_since is None:
                            palm_since = now
                        if not palm_latched and now - palm_since > 1.2:
                            armed = not armed
                            palm_latched = True
                            # Release any held click when toggling off.
                            if dragging:
                                gui.mouseUp(button='left')
                            pinching = dragging = right_pinching = False
                            scroll_previous = None
                        last_gesture = 'OPEN PALM - HOLD TO TOGGLE' if not palm_latched else 'OPEN PALM - TOGGLED'
                    else:
                        palm_since = None
                        palm_latched = False

                    if armed and not palm:
                        palm_width = max(distance(points[5], points[17]), 0.06)
                        idx_pinch = distance(points[4], points[8]) / palm_width < 0.38
                        mid_pinch = distance(points[4], points[12]) / palm_width < 0.32
                        index_up = finger_up(points, 8, 6)
                        middle_up = finger_up(points, 12, 10)
                        ring_up = finger_up(points, 16, 14)
                        pinky_up = finger_up(points, 20, 18)

                        if idx_pinch:
                            if not pinching:
                                pinching = True
                                pinch_since = now
                            if not dragging and now - pinch_since >= 0.75:
                                gui.mouseDown(button='left')
                                dragging = True
                            if dragging:
                                tx, ty = screen_xy(points[8], width, height, speed)
                                pointer_x, pointer_y = accelerate_pointer(pointer_x, pointer_y, tx, ty, width, height)
                                gui.moveTo(int(pointer_x), int(pointer_y))
                                last_gesture = 'DRAG'
                            else:
                                last_gesture = 'PINCH - RELEASE TO CLICK'
                            right_pinching = False
                            scroll_previous = None
                        else:
                            if pinching:
                                if dragging:
                                    gui.mouseUp(button='left')
                                elif now - last_click_time > 0.20:
                                    gui.click(button='left')
                                    last_click_time = now
                                pinching = dragging = False
                            if mid_pinch and not right_pinching and now - last_click_time > 0.35:
                                gui.click(button='right')
                                last_click_time = now
                                last_gesture = 'RIGHT CLICK'
                            right_pinching = mid_pinch

                            if not mid_pinch and index_up and middle_up and not ring_up and not pinky_up:
                                # Displacement-based scroll; small movements accumulate.
                                current_y = (points[8].y + points[12].y) / 2
                                if scroll_previous is not None:
                                    scroll_accumulator += (scroll_previous - current_y) * 32
                                    steps = int(scroll_accumulator)
                                    if steps:
                                        gui.scroll(max(-3, min(3, steps)))
                                        scroll_accumulator -= steps
                                scroll_previous = current_y
                                last_gesture = 'TWO FINGERS - SCROLL'
                            elif not mid_pinch and index_up and not middle_up:
                                scroll_previous = None
                                tx, ty = screen_xy(points[8], width, height, speed)
                                pointer_x, pointer_y = accelerate_pointer(pointer_x, pointer_y, tx, ty, width, height)
                                gui.moveTo(int(pointer_x), int(pointer_y))
                                last_gesture = 'INDEX POINT - MOVE'
                            else:
                                scroll_previous = None
                                if not mid_pinch:
                                    last_gesture = 'IDLE'
                    elif not armed:
                        last_gesture = 'PAUSED - OPEN PALM TO ENABLE'
                else:
                    palm_since = None
                    palm_latched = False
                    scroll_previous = None
                    if dragging:
                        gui.mouseUp(button='left')
                    dragging = pinching = right_pinching = False
                    last_gesture = 'NO HAND - PAUSED' if armed else 'PAUSED - SHOW HAND'

                status = 'ACTIVE' if armed else 'PAUSED'
                color = (40, 220, 40) if armed else (40, 180, 255)
                cv2.rectangle(frame, (0, 0), (frame.shape[1], 113), (23,23,23), -1)
                cv2.putText(frame, f'JARVIS HAND MOUSE - {status}', (12,27),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.68, color, 2)
                cv2.putText(frame, last_gesture, (12,54), cv2.FONT_HERSHEY_SIMPLEX, 0.50,
                            (235,235,235), 1)
                cv2.putText(frame, f'Speed: {speed:.1f}x (+/-) | FPS: {fps:.0f} | Q/Esc=quit', (12,76),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.44, (210,210,210), 1)
                cv2.putText(frame, face_status, (12,100), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (135,230,165), 1)
                cv2.imshow(WINDOW_NAME, frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord('q'), ord('Q'), 27):
                    break
                if key in (ord('+'), ord('=')):
                    speed = round(clamp(speed + 0.2, MIN_SPEED, MAX_SPEED), 2)
                    print(f'Cursor speed: {speed:.1f}x')
                elif key in (ord('-'), ord('_')):
                    speed = round(clamp(speed - 0.2, MIN_SPEED, MAX_SPEED), 2)
                    print(f'Cursor speed: {speed:.1f}x')
                try:
                    if cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                        break
                except cv2.error:
                    break
    except gui.FailSafeException:
        print('Emergency stop: physical mouse moved to top-left corner.')
    except KeyboardInterrupt:
        print('Stopped by user.')
    finally:
        if dragging:
            try:
                gui.mouseUp(button='left')
            except Exception:
                pass
        capture.release()
        cv2.destroyAllWindows()
        print('Hand/face camera stopped; webcam released.')
    return 0


if __name__ == '__main__':
    raise SystemExit(run())
