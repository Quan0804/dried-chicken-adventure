# 2D Hand-Controlled Platform Game

This project contains:

- `main.py` - module-based entry point
- `hand_tracking.py` - webcam and MediaPipe hand detection thread
- `game.py` - pygame game loop, player, map, coins, enemies, menu

## Install

```bash
pip install -r requirements.txt
```

## Run

```bash
python main.py
```

## Controls

- Move left: raise thumb (landmark 4)
- Move right: raise pinky finger (landmark 20)
- Jump: raise index finger (landmark 8)
- No hand detected: the character stays still (hand-only mode; no keyboard control during gameplay)
- A live hand-recognition preview is shown in the top-right corner of the game window
- UI upgraded: modern HUD panel, gesture status chips (L/R/J), and polished game-over overlay
- Visual polish: parallax clouds/hills, progress bar, vignette effect, and richer platform shading
- Player animation upgraded: smoother running cycle and distinct jump-up/jump-down poses
- Menu flow: only Start/Quit; Start opens 3 map tiles and selecting Map 1 starts the game immediately
- Maps refined: cleaner platform spacing, better alignment to world grid, and tuned spawn/coin placement

## Assets

Optional assets can be placed in `assets/`:

- `assets/images/background.png` (full-screen background)
- `assets/images/tiles/grass/0.png` (ground tile)
- `assets/images/tiles/stone/0.png` (platform tile)
- `assets/images/entities/player/idle/*.png`, `run/*.png`, `jump/*.png` (player animation frames)

If they are missing, the game draws clean fallback graphics in code.

## Notes

- The game uses threading: one thread for webcam hand tracking, one thread for the pygame loop.
- If the camera cannot open, the game still runs with keyboard fallback.
- The menu lets you choose difficulty and map with the mouse.

## Stages

- Step 1: keyboard-only platformer with gravity, jumping, and smooth movement.
- Step 2: MediaPipe hand tracking mapped to left, right, and jump gestures.
- Step 3: scrolling map and camera follow.
- Step 4: coins and enemies.
- Step 5: mouse menu for difficulty and map selection.

## Common Issues

- Camera not working: close apps that use the webcam, then try another index in `VideoCapture`.
- MediaPipe import error: upgrade `pip` and reinstall `mediapipe`.
- Pygame lag: lower the camera resolution in `hand_tracking.py` and keep the preview window disabled.
