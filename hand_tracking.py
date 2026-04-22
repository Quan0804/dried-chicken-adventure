from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import cv2
import mediapipe as mp


@dataclass
class ControlState:
    move_left: bool = False
    move_right: bool = False
    jump_signal: bool = False
    item_signal: bool = False
    shoot_signal: bool = False
    hand_detected: bool = False
    updated_at: float = 0.0
    camera_ready: bool = False
    camera_error: str = ""
    preview_rgb: bytes = b""
    preview_width: int = 0
    preview_height: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def update(
        self,
        *,
        move_left: bool,
        move_right: bool,
        jump_signal: bool,
        item_signal: bool,
        shoot_signal: bool,
        hand_detected: bool,
        camera_ready: bool,
        camera_error: str = "",
    ) -> None:
        with self._lock:
            self.move_left = move_left
            self.move_right = move_right
            self.jump_signal = jump_signal
            self.item_signal = item_signal
            self.shoot_signal = shoot_signal
            self.hand_detected = hand_detected
            self.camera_ready = camera_ready
            self.camera_error = camera_error
            self.updated_at = time.time()

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "move_left": self.move_left,
                "move_right": self.move_right,
                "jump_signal": self.jump_signal,
                "item_signal": self.item_signal,
                "shoot_signal": self.shoot_signal,
                "hand_detected": self.hand_detected,
                "updated_at": self.updated_at,
                "camera_ready": self.camera_ready,
                "camera_error": self.camera_error,
                "preview_rgb": self.preview_rgb,
                "preview_width": self.preview_width,
                "preview_height": self.preview_height,
            }

    def set_preview(self, rgb_bytes: bytes, width: int, height: int) -> None:
        with self._lock:
            self.preview_rgb = rgb_bytes
            self.preview_width = width
            self.preview_height = height

    def clear_preview(self) -> None:
        with self._lock:
            self.preview_rgb = b""
            self.preview_width = 0
            self.preview_height = 0


class HandTracker(threading.Thread):
    def __init__(self, controls: ControlState, stop_event: threading.Event, camera_index: int = 0, show_preview: bool = False) -> None:
        super().__init__(daemon=True)
        self.controls = controls
        self.stop_event = stop_event
        self.camera_index = camera_index
        self.show_preview = show_preview
        self._hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            model_complexity=0,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.6,
        )
        self._drawer = mp.solutions.drawing_utils
        self._camera = None
        self._jump_latched = False
        self._jump_on_frames = 0
        self._jump_off_frames = 0
        self._item_latched = False
        self._item_on_frames = 0
        self._item_off_frames = 0
        self._shoot_latched = False
        self._shoot_on_frames = 0
        self._shoot_off_frames = 0

    def _update_from_landmarks(self, landmarks) -> None:
        thumb_tip = landmarks[4]
        thumb_ip = landmarks[3]
        thumb_mcp = landmarks[2]
        index_tip = landmarks[8]
        index_pip = landmarks[6]
        pinky_tip = landmarks[20]
        pinky_pip = landmarks[18]
        middle_tip = landmarks[12]
        middle_pip = landmarks[10]
        ring_tip = landmarks[16]
        ring_pip = landmarks[14]

        finger_margin = 0.02
        thumb_vertical = thumb_tip.y < (thumb_ip.y - 0.03) and thumb_ip.y < (thumb_mcp.y - 0.01)
        thumb_spread = abs(thumb_tip.x - thumb_mcp.x) > 0.06
        thumb_active = thumb_vertical and thumb_spread
        index_raw = index_tip.y < (index_pip.y - finger_margin)
        if index_raw:
            self._jump_on_frames = min(self._jump_on_frames + 1, 6)
            self._jump_off_frames = 0
        else:
            self._jump_off_frames = min(self._jump_off_frames + 1, 6)
            self._jump_on_frames = 0
        if not self._jump_latched and self._jump_on_frames >= 2:
            self._jump_latched = True
        elif self._jump_latched and self._jump_off_frames >= 2:
            self._jump_latched = False

        index_active = self._jump_latched
        pinky_active = pinky_tip.y < (pinky_pip.y - finger_margin)
        middle_active = middle_tip.y < (middle_pip.y - finger_margin)
        ring_active = ring_tip.y < (ring_pip.y - finger_margin)
        thumb_open = abs(thumb_tip.x - thumb_ip.x) > 0.05 and abs(thumb_tip.x - thumb_mcp.x) > 0.07 and thumb_tip.y < (thumb_mcp.y + 0.08)
        item_raw = thumb_open and index_raw and middle_active and ring_active and pinky_active
        if item_raw:
            self._item_on_frames = min(self._item_on_frames + 1, 6)
            self._item_off_frames = 0
        else:
            self._item_off_frames = min(self._item_off_frames + 1, 6)
            self._item_on_frames = 0
        if not self._item_latched and self._item_on_frames >= 2:
            self._item_latched = True
        elif self._item_latched and self._item_off_frames >= 2:
            self._item_latched = False
        item_active = self._item_latched
        shoot_raw = middle_active and not index_raw and not ring_active and not pinky_active
        if shoot_raw:
            self._shoot_on_frames = min(self._shoot_on_frames + 1, 6)
            self._shoot_off_frames = 0
        else:
            self._shoot_off_frames = min(self._shoot_off_frames + 1, 6)
            self._shoot_on_frames = 0
        if not self._shoot_latched and self._shoot_on_frames >= 2:
            self._shoot_latched = True
        elif self._shoot_latched and self._shoot_off_frames >= 2:
            self._shoot_latched = False
        shoot_active = self._shoot_latched
        if item_active:
            thumb_active = False
            pinky_active = False
            index_active = False
            shoot_active = False
        if shoot_active:
            thumb_active = False
            pinky_active = False
            index_active = False
            item_active = False

        self.controls.update(
            move_left=thumb_active,
            move_right=pinky_active,
            jump_signal=index_active,
            item_signal=item_active,
            shoot_signal=shoot_active,
            hand_detected=True,
            camera_ready=True,
            camera_error="",
        )

    def run(self) -> None:
        self._camera = cv2.VideoCapture(self.camera_index)
        self._camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self._camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        if not self._camera.isOpened():
            self.controls.clear_preview()
            self.controls.update(
                move_left=False,
                move_right=False,
                jump_signal=False,
                item_signal=False,
                shoot_signal=False,
                hand_detected=False,
                camera_ready=False,
                camera_error="Could not open webcam",
            )
            return

        self.controls.update(
            move_left=False,
            move_right=False,
            jump_signal=False,
            item_signal=False,
            shoot_signal=False,
            hand_detected=False,
            camera_ready=True,
            camera_error="",
        )

        try:
            while not self.stop_event.is_set():
                ok, frame = self._camera.read()
                if not ok:
                    self.controls.clear_preview()
                    self.controls.update(
                        move_left=False,
                        move_right=False,
                        jump_signal=False,
                        item_signal=False,
                        shoot_signal=False,
                        hand_detected=False,
                        camera_ready=False,
                        camera_error="Webcam frame read failed",
                    )
                    time.sleep(0.02)
                    continue

                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                results = self._hands.process(rgb)

                if results.multi_hand_landmarks:
                    hand_landmarks = results.multi_hand_landmarks[0]
                    landmarks = hand_landmarks.landmark
                    self._update_from_landmarks(landmarks)
                    self._drawer.draw_landmarks(frame, hand_landmarks, mp.solutions.hands.HAND_CONNECTIONS)
                else:
                    self.controls.update(
                        move_left=False,
                        move_right=False,
                        jump_signal=False,
                        item_signal=False,
                        shoot_signal=False,
                        hand_detected=False,
                        camera_ready=True,
                        camera_error="",
                    )

                preview = cv2.resize(frame, (192, 144), interpolation=cv2.INTER_AREA)
                preview_rgb = cv2.cvtColor(preview, cv2.COLOR_BGR2RGB)
                self.controls.set_preview(preview_rgb.tobytes(), 192, 144)

                if self.show_preview:
                    cv2.imshow("Hand Tracker", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        self.stop_event.set()
                        break
                else:
                    cv2.waitKey(1)
        finally:
            self.controls.clear_preview()
            self.controls.update(
                move_left=False,
                move_right=False,
                jump_signal=False,
                item_signal=False,
                shoot_signal=False,
                hand_detected=False,
                camera_ready=False,
                camera_error="",
            )
            if self._camera is not None:
                self._camera.release()
            if self.show_preview:
                cv2.destroyAllWindows()
