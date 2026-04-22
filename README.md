<h2 align="center">
    🎮 2D Hand-Controlled Platform Game
</h2>

<div align="center">

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](#)
[![Pygame](https://img.shields.io/badge/Pygame-green?style=for-the-badge)](#)
[![MediaPipe](https://img.shields.io/badge/MediaPipe-blue?style=for-the-badge)](#)
[![Computer Vision](https://img.shields.io/badge/Computer%20Vision-orange?style=for-the-badge)](#)

</div>

---

## 1. Giới thiệu

**2D Hand-Controlled Platform Game** là một trò chơi platformer được điều khiển hoàn toàn bằng **cử chỉ tay thông qua webcam**. Dự án kết hợp giữa **Computer Vision (MediaPipe)** và **game 2D (Pygame)** để tạo trải nghiệm điều khiển không chạm.

Hệ thống gồm:

- **Hand Tracking Module (`hand_tracking.py`)**  
  - Nhận diện bàn tay theo thời gian thực bằng MediaPipe  
  - Phân tích landmark để xác định cử chỉ  

- **Game Engine (`game.py`)**  
  - Xử lý gameplay, physics, map, enemy, coin  
  - Render UI, animation và hiệu ứng  

- **Main Controller (`main.py`)**  
  - Điều phối chương trình  
  - Quản lý đa luồng (threading)  

---

## 1.1 Điều khiển bằng cử chỉ

### 🎮 Mapping cử chỉ

- 👉 **Move Left**: giơ ngón cái (landmark 4)  
- 👉 **Move Right**: giơ ngón út (landmark 20)  
- 👉 **Jump**: giơ ngón trỏ (landmark 8)  
- 👉 **No hand detected**: đứng yên  

---

## 2. Các công nghệ được sử dụng

<div align="center">

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](#)
[![Pygame](https://img.shields.io/badge/Pygame-green?style=for-the-badge)](#)
[![MediaPipe](https://img.shields.io/badge/MediaPipe-blue?style=for-the-badge)](#)
[![Threading](https://img.shields.io/badge/Threading-lightgrey?style=for-the-badge)](#)

</div>

---

## 3. Tính năng nổi bật

- 🎮 Gameplay platformer 2D mượt  
- ✋ Điều khiển bằng cử chỉ (gesture control)  
- 🧠 Nhận diện tay realtime  
- 🧵 Xử lý đa luồng (game + camera)  
- 🎨 UI hiện đại (HUD, overlay, indicator)  
- 🌄 Hiệu ứng hình ảnh (parallax, vignette, progress bar)  
- 🏃 Animation nhân vật mượt  

---

## 4. Cấu trúc project

```bash
.
├── main.py
├── hand_tracking.py
├── game.py
├── assets/
│   ├── images/
│   │   ├── background.png
│   │   ├── tiles/
│   │   └── entities/player/
├── requirements.txt
└── README.md
```
---

## 5. Cài đặt và chạy

### 5.1. Cài đặt

```bash
pip install -r requirements.txt
```
### 5.2. Chạy game

```bash
python main.py
```
---

## 6. Assets (tùy chọn)

- assets/images/background.png
- assets/images/tiles/grass/0.png
- assets/images/tiles/stone/0.png
- assets/images/entities/player/idle/*.png
- assets/images/entities/player/run/*.png
- assets/images/entities/player/jump/*.png
- 👉 Nếu không có asset → game sẽ tự render bằng code.

---

## 7. Luồng hoạt động

- Camera khởi tạo
- Thread hand tracking chạy riêng
- Nhận diện landmark bàn tay
- Map sang hành động (left/right/jump)
- Game loop xử lý physics & render
- Hiển thị realtime
