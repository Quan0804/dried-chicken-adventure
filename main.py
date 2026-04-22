from __future__ import annotations

import threading

from game import Game
from hand_tracking import ControlState, HandTracker


def main() -> None:
    controls = ControlState()
    stop_event = threading.Event()

    tracker = HandTracker(controls, stop_event, camera_index=0, show_preview=False)
    game = Game(controls, stop_event)

    tracker.start()
    game.start()

    try:
        game.join()
    except KeyboardInterrupt:
        stop_event.set()
    finally:
        stop_event.set()
        tracker.join(timeout=2.0)
        game.join(timeout=2.0)


if __name__ == "__main__":
    main()
