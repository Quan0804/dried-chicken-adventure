from __future__ import annotations

import os
import math
import random
import threading
from dataclasses import dataclass, field
from typing import Callable, List, Tuple

import pygame

from hand_tracking import ControlState


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def load_surface(path: str, size: Tuple[int, int], painter: Callable[[pygame.Surface], None]) -> pygame.Surface:
    if os.path.exists(path):
        try:
            image = pygame.image.load(path).convert_alpha()
            return pygame.transform.scale(image, size)
        except pygame.error:
            pass

    surface = pygame.Surface(size, pygame.SRCALPHA)
    painter(surface)
    return surface


def load_ui_font(size: int, bold: bool = False) -> pygame.font.Font:
    for name in ("Segoe UI", "Arial", "Tahoma", "Verdana", "DejaVu Sans"):
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.SysFont(None, size, bold=bold)


def load_image_sequence(folder: str, size: Tuple[int, int]) -> List[pygame.Surface]:
    if not os.path.isdir(folder):
        return []

    def sort_key(name: str) -> tuple:
        stem = os.path.splitext(name)[0]
        return (0, int(stem)) if stem.isdigit() else (1, stem)

    frames: List[pygame.Surface] = []
    for filename in sorted(os.listdir(folder), key=sort_key):
        path = os.path.join(folder, filename)
        if not os.path.isfile(path):
            continue
        try:
            image = pygame.image.load(path).convert_alpha()
            canvas = pygame.Surface(size, pygame.SRCALPHA)
            scaled = pygame.transform.scale(image, (image.get_width() * 4, image.get_height() * 4))
            centered = scaled.get_rect(center=(size[0] // 2, size[1] // 2))
            canvas.blit(scaled, centered)
            frames.append(canvas)
        except pygame.error:
            continue
    return frames


def load_optional_image(path: str, size: Tuple[int, int]) -> pygame.Surface | None:
    if not os.path.isfile(path):
        return None
    try:
        image = pygame.image.load(path).convert_alpha()
        return pygame.transform.scale(image, size)
    except pygame.error:
        return None


def trim_dark_edge_columns(image: pygame.Surface, threshold: int = 16, max_scan: int = 24, min_dark_ratio: float = 0.9) -> pygame.Surface:
    width, height = image.get_size()
    if width <= 2 or height <= 2:
        return image

    scan_limit = min(max_scan, width - 1)
    crop_right = width

    # Remove right-edge dark stripe if most pixels in a column are near-black.
    for offset in range(scan_limit):
        x = width - 1 - offset
        dark_count = 0
        for y in range(height):
            r, g, b, a = image.get_at((x, y))
            if a > 0 and r <= threshold and g <= threshold and b <= threshold:
                dark_count += 1
        if dark_count / height >= min_dark_ratio:
            crop_right = x
        else:
            break

    if crop_right < width and crop_right > 1:
        image = image.subsurface((0, 0, crop_right, height)).copy()
    return image


def make_black_transparent(image: pygame.Surface, threshold: int = 18) -> pygame.Surface:
    cleaned = image.copy()
    width, height = cleaned.get_size()
    for y in range(height):
        for x in range(width):
            r, g, b, a = cleaned.get_at((x, y))
            if a > 0 and r <= threshold and g <= threshold and b <= threshold:
                cleaned.set_at((x, y), (r, g, b, 0))
    return cleaned


def make_border_dark_transparent(image: pygame.Surface, threshold: int = 20) -> pygame.Surface:
    cleaned = image.copy()
    width, height = cleaned.get_size()
    if width == 0 or height == 0:
        return cleaned

    visited = set()
    stack: List[Tuple[int, int]] = []

    def push_if_dark(x: int, y: int) -> None:
        if (x, y) in visited:
            return
        r, g, b, a = cleaned.get_at((x, y))
        if a > 0 and r <= threshold and g <= threshold and b <= threshold:
            visited.add((x, y))
            stack.append((x, y))

    for x in range(width):
        push_if_dark(x, 0)
        push_if_dark(x, height - 1)
    for y in range(height):
        push_if_dark(0, y)
        push_if_dark(width - 1, y)

    while stack:
        x, y = stack.pop()
        r, g, b, _ = cleaned.get_at((x, y))
        cleaned.set_at((x, y), (r, g, b, 0))
        if x > 0:
            push_if_dark(x - 1, y)
        if x < width - 1:
            push_if_dark(x + 1, y)
        if y > 0:
            push_if_dark(x, y - 1)
        if y < height - 1:
            push_if_dark(x, y + 1)

    return cleaned


def make_gray_background_transparent(image: pygame.Surface, min_gray: int = 95, max_gray: int = 205, channel_delta: int = 16) -> pygame.Surface:
    cleaned = image.copy()
    width, height = cleaned.get_size()
    for y in range(height):
        for x in range(width):
            r, g, b, a = cleaned.get_at((x, y))
            is_gray = (
                a > 0
                and min_gray <= r <= max_gray
                and min_gray <= g <= max_gray
                and min_gray <= b <= max_gray
                and abs(r - g) <= channel_delta
                and abs(g - b) <= channel_delta
                and abs(r - b) <= channel_delta
            )
            if is_gray:
                cleaned.set_at((x, y), (r, g, b, 0))
    return cleaned


def make_near_white_transparent(image: pygame.Surface, threshold: int = 238) -> pygame.Surface:
    cleaned = image.copy()
    width, height = cleaned.get_size()
    for y in range(height):
        for x in range(width):
            r, g, b, a = cleaned.get_at((x, y))
            if a > 0 and r >= threshold and g >= threshold and b >= threshold:
                cleaned.set_at((x, y), (r, g, b, 0))
    return cleaned


@dataclass
class GameSettings:
    difficulty: str = "Normal"
    map_name: str = "Sunny"


@dataclass
class LevelData:
    width: int
    ground_y: int
    platforms: List[pygame.Rect] = field(default_factory=list)
    crates: List[pygame.Rect] = field(default_factory=list)
    moving_platforms: List["MovingPlatform"] = field(default_factory=list)
    decor_spots: List[Tuple[int, int]] = field(default_factory=list)
    large_decor_spots: List[Tuple[int, int]] = field(default_factory=list)
    coins: List[Tuple[int, int]] = field(default_factory=list)
    enemies: List[Tuple[int, int]] = field(default_factory=list)


@dataclass
class Coin:
    x: int
    y: int
    radius: int = 10
    collected: bool = False

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(self.x - self.radius, self.y - self.radius, self.radius * 2, self.radius * 2)

    def draw(self, screen: pygame.Surface, camera_x: float) -> None:
        if self.collected:
            return
        pygame.draw.circle(screen, (248, 211, 66), (int(self.x - camera_x), self.y), self.radius)
        pygame.draw.circle(screen, (255, 244, 173), (int(self.x - camera_x - 3), self.y - 3), 3)


@dataclass
class ItemDrop:
    x: int
    y: int
    size: int = 28
    collected: bool = False

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(self.x - self.size // 2, self.y - self.size // 2, self.size, self.size)

    def draw(self, screen: pygame.Surface, camera_x: float, icon: pygame.Surface | None) -> None:
        if self.collected:
            return
        draw_rect = pygame.Rect(int(self.x - camera_x - self.size // 2), self.y - self.size // 2, self.size, self.size)
        if icon is not None:
            screen.blit(icon, draw_rect.topleft)
            return
        pygame.draw.rect(screen, (150, 208, 255), draw_rect, border_radius=8)
        pygame.draw.rect(screen, (24, 58, 94), draw_rect, 2, border_radius=8)


@dataclass
class MovingPlatform:
    x: int
    width: int
    height: int
    base_y: int
    amplitude: int
    speed: float
    phase: float = 0.0
    current_y: float = 0.0

    def __post_init__(self) -> None:
        self.current_y = float(self.base_y)

    def update(self, t_sec: float) -> None:
        self.current_y = self.base_y + math.sin(t_sec * self.speed + self.phase) * self.amplitude

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(self.x, int(self.current_y), self.width, self.height)


class Enemy:
    def __init__(self, x: int, y: int, left_bound: int, right_bound: int, speed: float) -> None:
        self.rect = pygame.Rect(x, y, 34, 30)
        self.left_bound = left_bound
        self.right_bound = right_bound
        self.speed = speed
        self.vx = speed
        self.alive = True

    def update(self, solids: List[pygame.Rect]) -> None:
        if not self.alive:
            return

        self.rect.x += int(self.vx)

        if self.rect.left <= self.left_bound:
            self.rect.left = self.left_bound
            self.vx = abs(self.speed)
        elif self.rect.right >= self.right_bound:
            self.rect.right = self.right_bound
            self.vx = -abs(self.speed)

        for solid in solids:
            if self.rect.colliderect(solid):
                if self.vx > 0:
                    self.rect.right = solid.left
                    self.vx = -abs(self.speed)
                else:
                    self.rect.left = solid.right
                    self.vx = abs(self.speed)

    def draw(self, screen: pygame.Surface, camera_x: float) -> None:
        if not self.alive:
            return

        x = int(self.rect.x - camera_x)
        y = self.rect.y
        body = pygame.Rect(x, y, self.rect.width, self.rect.height)
        pygame.draw.rect(screen, (193, 70, 60), body, border_radius=8)
        pygame.draw.rect(screen, (125, 34, 34), body, 2, border_radius=8)
        pygame.draw.circle(screen, (255, 255, 255), (x + 10, y + 11), 4)
        pygame.draw.circle(screen, (255, 255, 255), (x + 24, y + 11), 4)
        pygame.draw.circle(screen, (30, 30, 30), (x + 10, y + 11), 2)
        pygame.draw.circle(screen, (30, 30, 30), (x + 24, y + 11), 2)


@dataclass
class BossProjectile:
    x: float
    y: float
    vx: float
    radius: int = 10
    alive: bool = True

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius), self.radius * 2, self.radius * 2)

    def update(self, world_width: int, solids: List[pygame.Rect]) -> None:
        if not self.alive:
            return
        self.x += self.vx
        if self.x < -40 or self.x > world_width + 40:
            self.alive = False
            return
        projectile_rect = self.rect
        for solid in solids:
            if projectile_rect.colliderect(solid):
                self.alive = False
                return

    def draw(self, screen: pygame.Surface, camera_x: float) -> None:
        if not self.alive:
            return
        center = (int(self.x - camera_x), int(self.y))
        pygame.draw.circle(screen, (255, 154, 92), center, self.radius)
        pygame.draw.circle(screen, (255, 226, 168), center, self.radius - 4)
        pygame.draw.circle(screen, (255, 245, 220), (center[0] - 2, center[1] - 2), 2)


@dataclass
class PlayerProjectile:
    x: float
    y: float
    vx: float
    radius: int = 8
    alive: bool = True

    @property
    def rect(self) -> pygame.Rect:
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius), self.radius * 2, self.radius * 2)

    def update(self, world_width: int, solids: List[pygame.Rect]) -> None:
        if not self.alive:
            return
        self.x += self.vx
        if self.x < -40 or self.x > world_width + 40:
            self.alive = False
            return
        hit_rect = self.rect
        for solid in solids:
            if hit_rect.colliderect(solid):
                self.alive = False
                return

    def draw(self, screen: pygame.Surface, camera_x: float) -> None:
        if not self.alive:
            return
        center = (int(self.x - camera_x), int(self.y))
        pygame.draw.circle(screen, (107, 216, 255), center, self.radius)
        pygame.draw.circle(screen, (214, 247, 255), center, self.radius - 3)


class Boss:
    def __init__(self, x: int, y: int, left_bound: int, right_bound: int, sprite: pygame.Surface | None = None) -> None:
        self.rect = pygame.Rect(x, y, 88, 74)
        self.left_bound = left_bound
        self.right_bound = right_bound
        self.speed = 0.0
        self.vx = 0.0
        self.max_hp = 12
        self.hp = self.max_hp
        self.alive = True
        self.last_shot_ms = 0
        self.shot_interval_ms = 1300
        self.sprite = sprite

    def update(self, solids: List[pygame.Rect]) -> None:
        if not self.alive:
            return
        return

    def try_shoot(self, target: pygame.Rect, now_ms: int) -> BossProjectile | None:
        if not self.alive:
            return None
        if now_ms - self.last_shot_ms < self.shot_interval_ms:
            return None
        self.last_shot_ms = now_ms
        direction = 1 if target.centerx >= self.rect.centerx else -1
        spawn_x = self.rect.centerx + direction * 22
        spawn_y = self.rect.centery - 10
        return BossProjectile(float(spawn_x), float(spawn_y), float(direction * 5.2))

    def draw(self, screen: pygame.Surface, camera_x: float) -> None:
        if not self.alive:
            return
        x = int(self.rect.x - camera_x)
        y = self.rect.y
        if self.sprite is not None:
            screen.blit(self.sprite, (x, y))
            return
        body = pygame.Rect(x, y, self.rect.width, self.rect.height)
        pygame.draw.rect(screen, (129, 70, 171), body, border_radius=10)
        pygame.draw.rect(screen, (65, 31, 94), body, 3, border_radius=10)
        pygame.draw.rect(screen, (188, 142, 224), (body.x + 10, body.y + 12, body.width - 20, 14), border_radius=6)
        pygame.draw.circle(screen, (255, 255, 255), (x + 26, y + 30), 6)
        pygame.draw.circle(screen, (255, 255, 255), (x + 62, y + 30), 6)
        pygame.draw.circle(screen, (26, 18, 40), (x + 26, y + 30), 3)
        pygame.draw.circle(screen, (26, 18, 40), (x + 62, y + 30), 3)
        pygame.draw.line(screen, (250, 108, 98), (x + 24, y + 52), (x + 64, y + 52), 4)


class Player:
    def __init__(self, x: int, y: int) -> None:
        self.rect = pygame.Rect(x, y, 36, 52)
        self.spawn = (x, y)
        self.x = float(x)
        self.y = float(y)
        self.vel_y = 0.0
        self.speed = 4.0
        self.jump_strength = 11.5
        self.gravity = 0.65
        self.on_ground = False
        self.facing = 1
        self.run_tick = 0
        self.anim_tick = 0
        self.coyote_timer = 0

    def reset(self) -> None:
        self.x = float(self.spawn[0])
        self.y = float(self.spawn[1])
        self.vel_y = 0.0
        self.on_ground = False
        self.rect.topleft = self.spawn

    def update(self, axis: int, jump_pressed: bool, solids: List[pygame.Rect], world_width: int) -> None:
        if axis < 0:
            self.facing = -1
        elif axis > 0:
            self.facing = 1

        self.x += axis * self.speed
        self.rect.x = int(self.x)

        for solid in solids:
            if self.rect.colliderect(solid):
                if axis > 0:
                    self.rect.right = solid.left
                elif axis < 0:
                    self.rect.left = solid.right
                self.x = float(self.rect.x)

        can_jump = self.on_ground or self.coyote_timer > 0
        if jump_pressed and can_jump:
            self.vel_y = -self.jump_strength
            self.on_ground = False
            self.coyote_timer = 0

        self.vel_y += self.gravity
        self.y += self.vel_y
        self.rect.y = int(self.y)
        self.on_ground = False

        for solid in solids:
            if self.rect.colliderect(solid):
                if self.vel_y > 0:
                    self.rect.bottom = solid.top
                    self.y = float(self.rect.y)
                    self.vel_y = 0.0
                    self.on_ground = True
                    self.coyote_timer = 5
                elif self.vel_y < 0:
                    self.rect.top = solid.bottom
                    self.y = float(self.rect.y)
                    self.vel_y = 0.0

        self.rect.left = int(clamp(self.rect.left, 0, max(0, world_width - self.rect.width)))
        self.x = float(self.rect.x)
        self.anim_tick = (self.anim_tick + 1) % 1000000
        if not self.on_ground and self.coyote_timer > 0:
            self.coyote_timer -= 1

        if self.rect.bottom > 1200:
            self.reset()

        if axis != 0 and self.on_ground:
            self.run_tick = (self.run_tick + 2) % 32
        else:
            self.run_tick = 0

    def draw(self, screen: pygame.Surface, camera_x: float, frames: dict) -> None:
        screen_x = int(self.rect.x - camera_x)
        screen_y = self.rect.y
        y_offset = 0
        run_frames = frames.get("run_frames", [frames.get("run1")])
        jump_frames = frames.get("jump_frames", [frames.get("jump_up"), frames.get("jump_down")])
        run_frames = [f for f in run_frames if f is not None]
        jump_frames = [f for f in jump_frames if f is not None]

        if not self.on_ground:
            if jump_frames:
                frame = jump_frames[(self.anim_tick // 7) % len(jump_frames)]
            else:
                frame = frames["jump_up"] if self.vel_y < 0 else frames["jump_down"]
        elif abs(self.facing) == 1 and abs(self.vel_y) < 1 and self.run_tick:
            if run_frames:
                run_phase = (self.anim_tick // 9) % len(run_frames)
                frame = run_frames[run_phase]
                y_offset = -1 if run_phase % 2 else 0
            else:
                run_phase = (self.run_tick // 8) % 4
                frame = frames[f"run{run_phase + 1}"]
                y_offset = -1 if run_phase in (1, 3) else 0
        else:
            frame = run_frames[0] if run_frames else frames["run1"]

        if self.facing < 0:
            frame = pygame.transform.flip(frame, True, False)

        screen.blit(frame, (screen_x - 2, screen_y - 4 + y_offset))


class Game(threading.Thread):
    def __init__(self, controls: ControlState, stop_event: threading.Event, width: int = 1280, height: int = 720, fps: int = 60) -> None:
        super().__init__(daemon=True)
        self.controls = controls
        self.stop_event = stop_event
        self.width = width
        self.height = height
        self.fps = fps
        self.screen = None
        self.clock = None
        self.font_small = None
        self.font_big = None
        self._last_jump_signal = False
        self._background_image: pygame.Surface | None = None
        self._map1_background_image: pygame.Surface | None = None
        self._map2_background_image: pygame.Surface | None = None
        self._map3_background_image: pygame.Surface | None = None
        self._menu_background_image: pygame.Surface | None = None
        self._ground_tile: pygame.Surface | None = None
        self._map3_ground_tile: pygame.Surface | None = None
        self._platform_tile: pygame.Surface | None = None
        self._crate_tile: pygame.Surface | None = None
        self._decor_tiles: List[pygame.Surface] = []
        self._large_decor_tiles: List[pygame.Surface] = []
        self._boss_sprite: pygame.Surface | None = None
        self._victory_item_icon: pygame.Surface | None = None
        self._item_icon_world: pygame.Surface | None = None
        self._item_icon_hud: pygame.Surface | None = None
        self._cloud_layout: List[Tuple[int, int, pygame.Surface]] = []
        self._last_item_signal = False
        self._last_shoot_signal = False
        self._unlocked_map_index = 0
        self._carried_freeze_items = 0
        self._current_music_path = ""

    def run(self) -> None:
        pygame.init()
        pygame.display.set_caption("Hand Gesture Platform Game")
        self.screen = pygame.display.set_mode((self.width, self.height))
        self.clock = pygame.time.Clock()
        self.font_small = load_ui_font(22)
        self.font_big = load_ui_font(40, bold=True)
        background_path = os.path.join("assets", "images", "background.png")
        if os.path.isfile(background_path):
            try:
                background_loaded = pygame.image.load(background_path).convert_alpha()
                background_trimmed = trim_dark_edge_columns(background_loaded)
                self._background_image = pygame.transform.scale(background_trimmed, (self.width, self.height))
            except pygame.error:
                self._background_image = None
        else:
            self._background_image = None
        map1_background_path = os.path.join("assets", "images", "bgmap1.png")
        if os.path.isfile(map1_background_path):
            try:
                map1_background_loaded = pygame.image.load(map1_background_path).convert_alpha()
                map1_background_trimmed = trim_dark_edge_columns(map1_background_loaded)
                self._map1_background_image = pygame.transform.scale(map1_background_trimmed, (self.width, self.height))
            except pygame.error:
                self._map1_background_image = None
        else:
            self._map1_background_image = None
        map2_background_path = os.path.join("assets", "images", "bgmap2.png")
        if os.path.isfile(map2_background_path):
            try:
                map2_background_loaded = pygame.image.load(map2_background_path).convert_alpha()
                map2_background_trimmed = trim_dark_edge_columns(map2_background_loaded)
                self._map2_background_image = pygame.transform.scale(map2_background_trimmed, (self.width, self.height))
            except pygame.error:
                self._map2_background_image = None
        else:
            self._map2_background_image = None
        map3_background_path = os.path.join("assets", "images", "bgmap3.png")
        if os.path.isfile(map3_background_path):
            try:
                map3_background_loaded = pygame.image.load(map3_background_path).convert_alpha()
                map3_background_trimmed = trim_dark_edge_columns(map3_background_loaded)
                self._map3_background_image = pygame.transform.scale(map3_background_trimmed, (self.width, self.height))
            except pygame.error:
                self._map3_background_image = None
        else:
            self._map3_background_image = None
        self._menu_background_image = load_optional_image(os.path.join("assets", "backgroundmenu.png"), (self.width, self.height))
        self._ground_tile = load_optional_image(os.path.join("assets", "images", "tiles", "grass", "0.png"), (64, 64))
        self._map3_ground_tile = load_optional_image(os.path.join("assets", "images", "tiles", "stone", "1.png"), (64, 64))
        self._platform_tile = load_optional_image(os.path.join("assets", "images", "tiles", "stone", "0.png"), (64, 24))
        crate_path = os.path.join("assets", "images", "tiles", "decor", "3.png")
        if os.path.isfile(crate_path):
            try:
                crate_loaded = pygame.image.load(crate_path).convert_alpha()
                crate_cleaned = make_border_dark_transparent(crate_loaded)
                self._crate_tile = pygame.transform.scale(crate_cleaned, (40, 40))
            except pygame.error:
                self._crate_tile = None
        else:
            self._crate_tile = None
        self._decor_tiles = []
        for decor_name in ("0.png", "1.png", "2.png"):
            decor_path = os.path.join("assets", "images", "tiles", "decor", decor_name)
            if not os.path.isfile(decor_path):
                continue
            try:
                decor_loaded = pygame.image.load(decor_path).convert_alpha()
                decor_cleaned = make_border_dark_transparent(decor_loaded)
                self._decor_tiles.append(pygame.transform.scale(decor_cleaned, (34, 34)))
            except pygame.error:
                continue
        self._large_decor_tiles = []
        for decor_name in ("0.png", "1.png", "2.png"):
            large_decor_path = os.path.join("assets", "images", "tiles", "large_decor", decor_name)
            if not os.path.isfile(large_decor_path):
                continue
            try:
                large_decor_loaded = pygame.image.load(large_decor_path).convert_alpha()
                large_decor_cleaned = make_border_dark_transparent(large_decor_loaded)
                target_size = (125, 125) if decor_name == "2.png" else (72, 72)
                self._large_decor_tiles.append(
                    pygame.transform.scale(large_decor_cleaned, target_size)
                )
            except pygame.error:
                continue
        boss_sprite_path = os.path.join("assets", "images", "boss", "bossdra.png")
        if os.path.isfile(boss_sprite_path):
            try:
                boss_loaded = pygame.image.load(boss_sprite_path).convert_alpha()
                boss_cleaned = make_near_white_transparent(boss_loaded)
                self._boss_sprite = pygame.transform.scale(boss_cleaned, (88, 74))
            except pygame.error:
                self._boss_sprite = None
        else:
            self._boss_sprite = None
        victory_item_path = os.path.join("assets", "images", "item", "khoga.png")
        if os.path.isfile(victory_item_path):
            try:
                victory_item_loaded = pygame.image.load(victory_item_path).convert_alpha()
                victory_item_cleaned = make_black_transparent(victory_item_loaded, threshold=40)
                self._victory_item_icon = pygame.transform.scale(victory_item_cleaned, (46, 46))
            except pygame.error:
                self._victory_item_icon = None
        else:
            self._victory_item_icon = None
        item_path = os.path.join("assets", "images", "item", "item1.png")
        self._item_icon_world = load_optional_image(item_path, (34, 34))
        self._item_icon_hud = load_optional_image(item_path, (52, 52))
        cloud_images: List[pygame.Surface] = []
        for cloud_name in ("cloud_1.png", "cloud_2.png"):
            cloud_path = os.path.join("assets", "images", "clouds", cloud_name)
            if os.path.isfile(cloud_path):
                try:
                    cloud_loaded = pygame.image.load(cloud_path).convert_alpha()
                    cloud_images.append(make_black_transparent(cloud_loaded))
                except pygame.error:
                    continue
        self._cloud_layout = []
        if cloud_images:
            rng = random.Random(27)
            for world_x in range(120, 5600, 360):
                base = cloud_images[rng.randrange(len(cloud_images))]
                scale = rng.choice((1.6, 1.9, 2.2))
                cloud_surface = pygame.transform.scale(base, (int(base.get_width() * scale), int(base.get_height() * scale)))
                y = rng.randint(24, 210)
                self._cloud_layout.append((world_x, y, cloud_surface))

        try:
            while not self.stop_event.is_set():
                self._carried_freeze_items = 0
                self._play_music_loop(os.path.join("assets", "music.wav"), 0.45)
                settings = self._show_menu()
                if settings is None or self.stop_event.is_set():
                    break
                while not self.stop_event.is_set():
                    action = self._play_level(settings)
                    if action.startswith("next:"):
                        next_map = action.split(":", 1)[1]
                        map_order = ["Map 1", "Map 2", "Map 3"]
                        if next_map in map_order:
                            self._unlocked_map_index = max(self._unlocked_map_index, map_order.index(next_map))
                        settings.map_name = next_map
                        continue
                    if action == "menu":
                        break
                    break
                if action != "menu":
                    break
        finally:
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
            self._current_music_path = ""
            pygame.quit()
            self.stop_event.set()

    def _build_player_frames(self) -> dict:
        player_dir = os.path.join("assets", "images", "entities", "player")
        idle_frames = load_image_sequence(os.path.join(player_dir, "idle"), (40, 56))
        run_frames = load_image_sequence(os.path.join(player_dir, "run"), (40, 56))
        jump_frames = load_image_sequence(os.path.join(player_dir, "jump"), (40, 56))

        if run_frames:
            idle_base = idle_frames[0] if idle_frames else run_frames[0]
            jump_up = jump_frames[0] if jump_frames else idle_base
            jump_down = jump_frames[min(1, len(jump_frames) - 1)] if jump_frames else idle_base
            while len(run_frames) < 4:
                run_frames.append(run_frames[-1])
            return {
                "idle": idle_base,
                "run1": run_frames[0],
                "run2": run_frames[1],
                "run3": run_frames[2],
                "run4": run_frames[3],
                "jump_up": jump_up,
                "jump_down": jump_down,
                "run_frames": run_frames,
                "jump_frames": jump_frames if jump_frames else [jump_up, jump_down],
            }

        single_sprite = load_optional_image(os.path.join("assets", "images", "entities", "player.png"), (40, 56))
        if single_sprite is not None:
            return {
                "idle": single_sprite,
                "run1": single_sprite,
                "run2": single_sprite,
                "run3": single_sprite,
                "run4": single_sprite,
                "jump_up": single_sprite,
                "jump_down": single_sprite,
                "run_frames": [single_sprite],
                "jump_frames": [single_sprite],
            }

        base = load_surface(os.path.join("assets", "player.png"), (40, 56), self._paint_player_idle)
        run1 = self._paint_player_variant((74, 160, 112), leg_offset=-4, arm_offset=2, torso_shift=-1)
        run2 = self._paint_player_variant((74, 160, 112), leg_offset=-1, arm_offset=-2, torso_shift=0)
        run3 = self._paint_player_variant((74, 160, 112), leg_offset=4, arm_offset=-2, torso_shift=-1)
        run4 = self._paint_player_variant((74, 160, 112), leg_offset=1, arm_offset=2, torso_shift=0)
        jump_up = self._paint_player_variant((245, 163, 80), leg_offset=1, jump=True, arm_offset=3, torso_shift=-2)
        jump_down = self._paint_player_variant((235, 150, 76), leg_offset=-1, jump=True, arm_offset=-1, torso_shift=1)
        return {
            "idle": base,
            "run1": run1,
            "run2": run2,
            "run3": run3,
            "run4": run4,
            "jump_up": jump_up,
            "jump_down": jump_down,
            "run_frames": [run1, run2, run3, run4],
            "jump_frames": [jump_up, jump_down],
        }

    def _paint_player_idle(self, surface: pygame.Surface) -> None:
        self._paint_player_body(surface, body_color=(68, 125, 220), shirt_color=(248, 248, 248), jump=False, leg_offset=0)

    def _paint_player_variant(
        self,
        body_color: Tuple[int, int, int],
        leg_offset: int = 0,
        jump: bool = False,
        arm_offset: int = 0,
        torso_shift: int = 0,
    ) -> pygame.Surface:
        surface = pygame.Surface((40, 56), pygame.SRCALPHA)
        self._paint_player_body(
            surface,
            body_color=body_color,
            shirt_color=(245, 236, 144),
            jump=jump,
            leg_offset=leg_offset,
            arm_offset=arm_offset,
            torso_shift=torso_shift,
        )
        return surface

    def _paint_player_body(
        self,
        surface: pygame.Surface,
        body_color: Tuple[int, int, int],
        shirt_color: Tuple[int, int, int],
        jump: bool,
        leg_offset: int,
        arm_offset: int = 0,
        torso_shift: int = 0,
    ) -> None:
        pygame.draw.ellipse(surface, (235, 205, 170), (13, 2 + torso_shift, 14, 14))
        pygame.draw.rect(surface, body_color, (10, 14 + torso_shift, 20, 22), border_radius=6)
        pygame.draw.rect(surface, shirt_color, (11, 17 + torso_shift, 18, 10), border_radius=4)
        if jump:
            pygame.draw.line(surface, (90, 60, 30), (14, 34 + torso_shift), (8 + leg_offset, 48), 4)
            pygame.draw.line(surface, (90, 60, 30), (26, 34 + torso_shift), (32 - leg_offset, 48), 4)
        else:
            pygame.draw.line(surface, (90, 60, 30), (14, 34 + torso_shift), (10 + leg_offset, 46), 4)
            pygame.draw.line(surface, (90, 60, 30), (26, 34 + torso_shift), (30 - leg_offset, 46), 4)
        pygame.draw.line(surface, (90, 60, 30), (10, 20 + torso_shift), (2 + arm_offset, 28 + torso_shift), 4)
        pygame.draw.line(surface, (90, 60, 30), (30, 20 + torso_shift), (38 - arm_offset, 28 + torso_shift), 4)
        pygame.draw.circle(surface, (35, 35, 35), (18, 8 + torso_shift), 1)
        pygame.draw.circle(surface, (35, 35, 35), (22, 8 + torso_shift), 1)

    def _build_level(self, settings: GameSettings) -> Tuple[LevelData, List[Coin], List[Enemy], int, int]:
        width = 5600
        if settings.map_name == "Map 3":
            width = 1800
        ground_y = 560
        crates: List[pygame.Rect] = []
        moving_platforms: List[MovingPlatform] = []

        if settings.map_name == "Map 2":
            platforms = [
                pygame.Rect(240, 500, 190, 24),
                pygame.Rect(520, 460, 170, 24),
                pygame.Rect(770, 420, 160, 24),
                pygame.Rect(1010, 380, 150, 24),
                pygame.Rect(1240, 340, 150, 24),
                pygame.Rect(1480, 370, 170, 24),
                pygame.Rect(1740, 410, 180, 24),
                pygame.Rect(2010, 450, 180, 24),
                pygame.Rect(2280, 390, 160, 24),
                pygame.Rect(2520, 350, 160, 24),
                pygame.Rect(2760, 320, 150, 24),
                pygame.Rect(3000, 360, 170, 24),
                pygame.Rect(3260, 400, 180, 24),
                pygame.Rect(3540, 440, 180, 24),
                pygame.Rect(3820, 400, 170, 24),
                pygame.Rect(4060, 360, 160, 24),
                pygame.Rect(4300, 330, 150, 24),
                pygame.Rect(4540, 370, 170, 24),
                pygame.Rect(4800, 410, 180, 24),
                pygame.Rect(5070, 450, 180, 24),
                pygame.Rect(5320, 400, 180, 24),
            ]
            moving_platforms = []
            crates = [
                pygame.Rect(1340, ground_y - 40, 40, 40),
                pygame.Rect(2860, ground_y - 40, 40, 40),
                pygame.Rect(4380, ground_y - 40, 40, 40),
            ]
        elif settings.map_name == "Map 3":
            platforms = []
            moving_platforms = []
            crates = []
        else:
            platforms = []
            moving_platforms = []
            crates = [
                pygame.Rect(1160, ground_y - 40, 40, 40),
                pygame.Rect(1960, ground_y - 40, 40, 40),
                pygame.Rect(2760, ground_y - 40, 40, 40),
                pygame.Rect(3560, ground_y - 40, 40, 40),
                pygame.Rect(4360, ground_y - 40, 40, 40),
            ]

        # Keep crates separated from moving platforms so jump paths do not get blocked.
        adjusted_crates: List[pygame.Rect] = []
        for crate in crates:
            new_x = crate.x
            for _ in range(20):
                overlap = False
                for moving in moving_platforms:
                    if new_x + crate.width > moving.x - 20 and new_x < moving.x + moving.width + 20:
                        overlap = True
                        break
                if not overlap:
                    break
                new_x += 140
            new_x = int(clamp(new_x, 80, width - crate.width - 20))
            adjusted_crates.append(pygame.Rect(new_x, crate.y, crate.width, crate.height))
        crates = adjusted_crates

        decor_spots: List[Tuple[int, int]] = []
        if self._decor_tiles:
            seed_map = {"Map 1": 101, "Map 2": 202, "Map 3": 303}
            rng = random.Random(seed_map.get(settings.map_name, 404))
            for x in range(220, width - 120, 220):
                if rng.random() > 0.58:
                    continue
                too_close_to_crate = any(abs(x - crate.centerx) < 72 for crate in crates)
                if too_close_to_crate:
                    continue
                decor_index = rng.randrange(len(self._decor_tiles))
                decor_spots.append((x, decor_index))
        if settings.map_name == "Map 3":
            decor_spots = []

        large_decor_spots: List[Tuple[int, int]] = []
        if self._large_decor_tiles:
            seed_map = {"Map 1": 111, "Map 2": 222, "Map 3": 333}
            rng = random.Random(seed_map.get(settings.map_name, 444))
            for x in range(320, width - 220, 360):
                if rng.random() > 0.48:
                    continue
                too_close_to_crate = any(abs(x - crate.centerx) < 96 for crate in crates)
                if too_close_to_crate:
                    continue
                too_close_to_moving = any(abs(x - (moving.x + moving.width // 2)) < 120 for moving in moving_platforms)
                if too_close_to_moving:
                    continue
                decor_index = rng.randrange(len(self._large_decor_tiles))
                large_decor_spots.append((x, decor_index))
        if settings.map_name == "Map 3":
            large_decor_spots = []

        coins = [(rect.centerx, rect.top - 24) for i, rect in enumerate(platforms) if i % 3 == 0]
        coins.extend([(crate.centerx, crate.top - 20) for i, crate in enumerate(crates) if i % 2 == 0])
        coins.extend([(mp.x + mp.width // 2, mp.base_y - mp.amplitude - 20) for mp in moving_platforms])
        if settings.map_name == "Map 1":
            coins.extend([(x, ground_y - 26) for x in range(260, width - 140, 240)])
        elif settings.map_name == "Map 2":
            coins.extend([(rect.centerx, rect.top - 30) for rect in platforms])
            coins.extend([(x, ground_y - 28) for x in range(340, width - 180, 420)])
        coins = sorted(set(coins), key=lambda c: c[0])

        enemy_count = 2 if settings.difficulty == "Easy" else 3 if settings.difficulty == "Normal" else 4
        enemy_speed = 1.6 if settings.difficulty == "Easy" else 2.1 if settings.difficulty == "Normal" else 2.8
        if settings.map_name == "Map 1":
            enemy_starts = [(900, ground_y - 30), (2350, ground_y - 30), (3900, ground_y - 30), (5200, ground_y - 30)][
                :enemy_count
            ]
        elif settings.map_name == "Map 2":
            enemy_starts = [(760, ground_y - 30), (1880, ground_y - 30), (3320, ground_y - 30), (4860, ground_y - 30)][
                :enemy_count
            ]
        else:
            enemy_starts = []
        enemies = [Enemy(x, y, x - 110, x + 110, enemy_speed) for x, y in enemy_starts]

        level = LevelData(
            width=width,
            ground_y=ground_y,
            platforms=platforms,
            crates=crates,
            moving_platforms=moving_platforms,
            decor_spots=decor_spots,
            large_decor_spots=large_decor_spots,
            coins=coins,
            enemies=enemy_starts,
        )
        spawn_x = 70
        spawn_y = ground_y - 80
        return level, [Coin(x, y) for x, y in coins], enemies, spawn_x, spawn_y

    def _show_menu(self) -> GameSettings | None:
        settings = GameSettings()
        settings.map_name = "Map 1"
        entries = [("start", "[ BẮT ĐẦU ]"), ("quit", "[ THOÁT ]")]
        selected = 0
        show_map_select = False
        map_choices = [("Map 1", "MAP 1"), ("Map 2", "MAP 2"), ("Map 3", "MAP 3")]

        while not self.stop_event.is_set():
            button_rects = self._menu_button_rects()
            map_rects = self._map_select_rects()

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.stop_event.set()
                    return None
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        if show_map_select:
                            show_map_select = False
                        else:
                            self.stop_event.set()
                            return None
                    elif not show_map_select and event.key in (pygame.K_UP, pygame.K_w):
                        selected = (selected - 1) % len(entries)
                    elif not show_map_select and event.key in (pygame.K_DOWN, pygame.K_s):
                        selected = (selected + 1) % len(entries)
                    elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                        action = entries[selected][0]
                        if action == "start":
                            show_map_select = True
                        if action == "quit":
                            self.stop_event.set()
                            return None
                if event.type == pygame.MOUSEMOTION and not show_map_select:
                    for i, rect in enumerate(button_rects):
                        if rect.collidepoint(event.pos):
                            selected = i
                            break
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if show_map_select:
                        for i, rect in enumerate(map_rects):
                            if rect.collidepoint(event.pos) and i <= self._unlocked_map_index:
                                settings.map_name = map_choices[i][0]
                                return settings
                    else:
                        for i, rect in enumerate(button_rects):
                            if rect.collidepoint(event.pos):
                                action = entries[i][0]
                                if action == "start":
                                    show_map_select = True
                                if action == "quit":
                                    self.stop_event.set()
                                    return None

            self._draw_menu(settings, entries, selected, show_map_select, button_rects, map_rects, map_choices)
            self.clock.tick(30)

        return None

    def _menu_button_rects(self) -> List[pygame.Rect]:
        width = 320
        height = 54
        x = self.width // 2 - width // 2
        total_height = height * 2 + 12
        start_y = (self.height - total_height) // 2 + 84
        gap = 12
        return [pygame.Rect(x, start_y + i * (height + gap), width, height) for i in range(2)]

    def _map_select_rects(self) -> List[pygame.Rect]:
        side_margin = 78
        size = 156
        slot = (self.width - side_margin * 2) // 3
        y = self.height // 2 - size // 2 + 46
        rects: List[pygame.Rect] = []
        for i in range(3):
            center_x = side_margin + i * slot + slot // 2
            rects.append(pygame.Rect(center_x - size // 2, y, size, size))
        return rects

    def _draw_menu(
        self,
        settings: GameSettings,
        entries: list,
        selected: int,
        show_map_select: bool,
        button_rects: List[pygame.Rect],
        map_rects: List[pygame.Rect],
        map_choices: List[Tuple[str, str]],
    ) -> None:
        self._draw_menu_scene()

        title_font = load_ui_font(68, bold=True)
        subtitle_font = load_ui_font(26, bold=True)
        self._draw_title_words(title_font, [("HÀNH", (244, 74, 69)), ("TRÌNH", (255, 208, 56))], 246, 44)
        self._draw_title_words(
            title_font,
            [("CHẠM", (80, 196, 255)), ("TAY", (255, 255, 255)), ("ĐẾN", (255, 198, 58)), ("KHÔ", (255, 90, 83)), ("GÀ", (85, 208, 110))],
            140,
            116,
        )
        subtitle = subtitle_font.render("DỰA TRÊN CẢM HỨNG TỪ NỀN TẢNG PLATFORM RETRO", True, (255, 255, 255))
        self.screen.blit(subtitle, (self.width // 2 - subtitle.get_width() // 2, 184))

        for i, rect in enumerate(button_rects):
            is_selected = i == selected and not show_map_select
            bg = (24, 24, 24, 170) if is_selected else (22, 22, 22, 140)
            panel = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
            panel.fill(bg)
            self.screen.blit(panel, rect.topleft)
            pygame.draw.rect(self.screen, (255, 255, 255), rect, 3, border_radius=8)
            text = self.font_big.render(entries[i][1], True, (250, 250, 250))
            self.screen.blit(text, (rect.centerx - text.get_width() // 2, rect.centery - text.get_height() // 2))
            if is_selected:
                pygame.draw.circle(self.screen, (245, 52, 52), (rect.x - 16, rect.centery), 7)
                pygame.draw.circle(self.screen, (255, 255, 255), (rect.x - 16, rect.centery), 7, 2)

        if show_map_select:
            if self._background_image is not None:
                self.screen.blit(self._background_image, (0, 0))
            else:
                self.screen.fill((24, 36, 56))
            overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            overlay.fill((5, 14, 28, 96))
            self.screen.blit(overlay, (0, 0))
            title = self.font_big.render("CHỌN MAP", True, (255, 251, 238))
            title_shadow = self.font_big.render("CHỌN MAP", True, (16, 34, 58))
            title_x = self.width // 2 - title.get_width() // 2
            self.screen.blit(title_shadow, (title_x + 2, self.height // 2 - 138))
            self.screen.blit(title, (title_x, self.height // 2 - 141))

            map_previews = [self._map1_background_image, self._map2_background_image, self._map3_background_image]
            mouse_pos = pygame.mouse.get_pos()
            for i, rect in enumerate(map_rects):
                unlocked = i <= self._unlocked_map_index
                selected_map = settings.map_name == map_choices[i][0]
                hovered = rect.collidepoint(mouse_pos) and unlocked
                card = rect.inflate(14, 18) if hovered else rect.inflate(10, 14)

                shadow = pygame.Surface((card.width + 16, card.height + 16), pygame.SRCALPHA)
                pygame.draw.rect(shadow, (0, 0, 0, 90), pygame.Rect(8, 8, card.width, card.height), border_radius=18)
                self.screen.blit(shadow, (card.x - 8, card.y - 8))

                if unlocked:
                    frame_color = (125, 207, 255) if selected_map else (222, 233, 246)
                    border_color = (34, 58, 88)
                else:
                    frame_color = (116, 126, 138)
                    border_color = (68, 78, 92)
                pygame.draw.rect(self.screen, frame_color, card, border_radius=16)
                pygame.draw.rect(self.screen, border_color, card, 3, border_radius=16)

                inner = card.inflate(-18, -18)
                preview = map_previews[i]
                if preview is not None and unlocked:
                    src_w, src_h = preview.get_size()
                    if i == 1:
                        crop_w = max(1, int(src_w * 0.72))
                        crop_h = max(1, int(src_h * 0.72))
                    else:
                        target_ratio = inner.width / max(1, inner.height)
                        src_ratio = src_w / max(1, src_h)
                        if src_ratio > target_ratio:
                            crop_h = src_h
                            crop_w = max(1, int(crop_h * target_ratio))
                        else:
                            crop_w = src_w
                            crop_h = max(1, int(crop_w / target_ratio))
                    crop_x = max(0, (src_w - crop_w) // 2)
                    crop_y = max(0, (src_h - crop_h) // 2)
                    preview_crop = preview.subsurface((crop_x, crop_y, crop_w, crop_h)).copy()
                    cropped = pygame.transform.smoothscale(preview_crop, (inner.width, inner.height))
                    self.screen.blit(cropped, inner.topleft)
                else:
                    locked_fill = (70, 78, 92) if not unlocked else (126, 194, 110)
                    pygame.draw.rect(self.screen, locked_fill, inner, border_radius=11)
                    if not unlocked:
                        lock_text = self.font_small.render("LOCK", True, (224, 232, 240))
                        self.screen.blit(lock_text, (inner.centerx - lock_text.get_width() // 2, inner.centery - lock_text.get_height() // 2))

                gloss = pygame.Surface((inner.width, inner.height), pygame.SRCALPHA)
                pygame.draw.rect(gloss, (255, 255, 255, 28), pygame.Rect(0, 0, inner.width, inner.height // 3), border_radius=11)
                self.screen.blit(gloss, inner.topleft)

                if unlocked:
                    label_color = (244, 252, 255) if selected_map else (214, 230, 246)
                else:
                    label_color = (180, 194, 210)
                label_shadow = self.font_small.render(map_choices[i][1], True, (10, 22, 38))
                label = self.font_small.render(map_choices[i][1], True, label_color)
                label_x = card.centerx - label.get_width() // 2
                label_y = card.bottom + 10
                self.screen.blit(label_shadow, (label_x + 1, label_y + 1))
                self.screen.blit(label, (label_x, label_y))

        pygame.draw.rect(self.screen, (15, 15, 15), pygame.Rect(8, 8, self.width - 16, self.height - 16), 6, border_radius=16)
        pygame.display.flip()

    def _draw_title_words(self, font: pygame.font.Font, items: List[Tuple[str, Tuple[int, int, int]]], x: int, y: int) -> None:
        cursor_x = x
        for word, color in items:
            shadow = font.render(word, True, (0, 0, 0))
            text = font.render(word, True, color)
            self.screen.blit(shadow, (cursor_x + 3, y + 3))
            self.screen.blit(text, (cursor_x, y))
            cursor_x += text.get_width() + 18

    def _draw_menu_scene(self) -> None:
        if self._menu_background_image is not None:
            self.screen.blit(self._menu_background_image, (0, 0))
            return

        sky_top = (82, 189, 255)
        sky_bottom = (184, 233, 255)
        for y in range(self.height):
            t = y / max(1, self.height - 1)
            color = (
                int(sky_top[0] * (1 - t) + sky_bottom[0] * t),
                int(sky_top[1] * (1 - t) + sky_bottom[1] * t),
                int(sky_top[2] * (1 - t) + sky_bottom[2] * t),
            )
            pygame.draw.line(self.screen, color, (0, y), (self.width, y))

        for cx, cy, r in ((110, 86, 52), (230, 78, 42), (760, 85, 56), (854, 80, 40)):
            pygame.draw.circle(self.screen, (252, 252, 252), (cx, cy), r)

        pygame.draw.circle(self.screen, (146, 229, 108), (190, 220), 132)
        pygame.draw.circle(self.screen, (255, 226, 169), (288, 248), 68)
        pygame.draw.circle(self.screen, (255, 165, 148), (108, 250), 86)
        pygame.draw.rect(self.screen, (92, 210, 122), (0, 300, self.width, 240))

        for x in range(0, self.width, 64):
            top_rect = pygame.Rect(x, 446, 64, 18)
            soil_rect = pygame.Rect(x, 464, 64, 76)
            pygame.draw.rect(self.screen, (92, 176, 92), top_rect)
            pygame.draw.rect(self.screen, (187, 128, 82), soil_rect)
            pygame.draw.line(self.screen, (116, 80, 56), (x, 486), (x + 64, 486), 2)

        for i in range(6):
            x = 470 + i * 55
            y = 348 - i * 16
            pygame.draw.circle(self.screen, (255, 210, 48), (x, y), 16)
            pygame.draw.circle(self.screen, (249, 237, 142), (x - 4, y - 4), 4)

        chicken_x = 330
        chicken_y = 368
        pygame.draw.ellipse(self.screen, (252, 235, 198), (chicken_x, chicken_y - 52, 100, 64))
        pygame.draw.circle(self.screen, (239, 226, 190), (chicken_x + 78, chicken_y - 44), 20)
        pygame.draw.polygon(self.screen, (221, 84, 56), [(chicken_x + 98, chicken_y - 44), (chicken_x + 117, chicken_y - 40), (chicken_x + 98, chicken_y - 34)])
        pygame.draw.line(self.screen, (200, 130, 38), (chicken_x + 48, chicken_y + 8), (chicken_x + 45, chicken_y + 28), 4)
        pygame.draw.line(self.screen, (200, 130, 38), (chicken_x + 70, chicken_y + 8), (chicken_x + 73, chicken_y + 28), 4)

    def _play_level(self, settings: GameSettings) -> str:
        self._play_music_loop(os.path.join("assets", "sfx", "ambience.wav"), 0.45)
        level, coins, enemies, spawn_x, spawn_y = self._build_level(settings)
        player = Player(spawn_x, spawn_y)
        player_frames = self._build_player_frames()
        score = 0
        lives = 3
        camera_x = 0.0
        game_over = False
        boss: Boss | None = None
        boss_projectiles: List[BossProjectile] = []
        player_projectiles: List[PlayerProjectile] = []
        item_drops: List[ItemDrop] = []
        victory_item_drop: ItemDrop | None = None
        freeze_item_count = self._carried_freeze_items
        enemies_frozen_until = 0
        victory_animating = False
        victory_start_ms = 0
        victory_done = False
        if settings.map_name == "Map 3":
            boss = Boss(level.width - 520, level.ground_y - 74, level.width - 980, level.width - 130, self._boss_sprite)
        while not self.stop_event.is_set():
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.stop_event.set()
                    return "quit"
                if (game_over or victory_done) and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self._restart_button_rect().collidepoint(event.pos):
                        return "menu"

            controls = self.controls.snapshot()
            hand_active = controls["hand_detected"] and controls["camera_ready"] and not controls["camera_error"]
            if hand_active:
                axis = -1 if controls["move_left"] else 1 if controls["move_right"] else 0
                jump_signal = controls["jump_signal"]
                item_signal = controls.get("item_signal", False)
                shoot_signal = controls.get("shoot_signal", False)
                jump_pressed = jump_signal and not self._last_jump_signal
                item_pressed = item_signal and not self._last_item_signal
                shoot_pressed = shoot_signal and not self._last_shoot_signal
                self._last_jump_signal = jump_signal
                self._last_item_signal = item_signal
                self._last_shoot_signal = shoot_signal
            else:
                axis = 0
                jump_pressed = False
                item_pressed = False
                shoot_pressed = False
                self._last_jump_signal = False
                self._last_item_signal = False
                self._last_shoot_signal = False

            if not game_over and not victory_done and not victory_animating:
                time_sec = pygame.time.get_ticks() / 1000.0
                for moving in level.moving_platforms:
                    moving.update(time_sec)
                moving_solids = [moving.rect for moving in level.moving_platforms]
                solids = level.platforms + level.crates + moving_solids + [pygame.Rect(x, level.ground_y, 64, 80) for x in range(0, level.width, 64)]
                player.update(axis, jump_pressed, solids, level.width)
                if shoot_pressed:
                    shot_dir = player.facing if player.facing != 0 else 1
                    player_projectiles.append(
                        PlayerProjectile(float(player.rect.centerx + shot_dir * 18), float(player.rect.centery - 10), float(shot_dir * 7.0))
                    )
                if item_pressed and freeze_item_count > 0:
                    freeze_item_count -= 1
                    enemies_frozen_until = pygame.time.get_ticks() + 5000
                enemies_frozen = pygame.time.get_ticks() < enemies_frozen_until
                for enemy in enemies:
                    if not enemies_frozen:
                        enemy.update(level.platforms + level.crates)
                if boss is not None and boss.alive:
                    if not enemies_frozen:
                        boss.update(level.platforms + level.crates)
                        shot = boss.try_shoot(player.rect, pygame.time.get_ticks())
                        if shot is not None:
                            boss_projectiles.append(shot)
                for coin in coins:
                    if not coin.collected and player.rect.colliderect(coin.rect):
                        coin.collected = True
                        score += 1
                for item in item_drops:
                    if not item.collected and player.rect.colliderect(item.rect):
                        item.collected = True
                        freeze_item_count += 1
                if victory_item_drop is not None and not victory_item_drop.collected and player.rect.colliderect(victory_item_drop.rect):
                    victory_item_drop.collected = True
                    victory_animating = True
                    victory_start_ms = pygame.time.get_ticks()
                active_player_projectiles: List[PlayerProjectile] = []
                for projectile in player_projectiles:
                    projectile.update(level.width, solids)
                    if not projectile.alive:
                        continue
                    hit_target = False
                    for enemy in enemies:
                        if enemy.alive and projectile.rect.colliderect(enemy.rect):
                            enemy.alive = False
                            projectile.alive = False
                            score += 2
                            if random.random() < 0.75:
                                item_drops.append(ItemDrop(enemy.rect.centerx, enemy.rect.y - 14))
                            hit_target = True
                            break
                    if not hit_target and boss is not None and boss.alive and projectile.rect.colliderect(boss.rect):
                        boss.hp -= 1
                        projectile.alive = False
                        score += 1
                        hit_target = True
                        if boss.hp <= 0:
                            boss.alive = False
                            score += 30
                            if settings.map_name == "Map 3":
                                victory_item_drop = ItemDrop(boss.rect.centerx, level.ground_y - 46, size=34)
                    if projectile.alive:
                        active_player_projectiles.append(projectile)
                player_projectiles = active_player_projectiles
                for enemy in enemies:
                    if not enemy.alive:
                        continue
                    if player.rect.colliderect(enemy.rect):
                        stomp = player.vel_y > 0 and player.rect.bottom - enemy.rect.top < 18
                        if stomp:
                            enemy.alive = False
                            player.vel_y = -8.0
                            score += 2
                            if random.random() < 0.75:
                                item_drops.append(ItemDrop(enemy.rect.centerx, enemy.rect.y - 14))
                        else:
                            lives -= 1
                            player.reset()
                            if lives <= 0:
                                game_over = True
                        break
                if boss is not None and boss.alive and player.rect.colliderect(boss.rect):
                    stomp_boss = player.vel_y > 0 and player.rect.bottom - boss.rect.top < 20
                    if stomp_boss:
                        boss.hp -= 1
                        player.vel_y = -8.5
                        score += 3
                        if boss.hp <= 0:
                            boss.alive = False
                            score += 30
                            if settings.map_name == "Map 3":
                                victory_item_drop = ItemDrop(boss.rect.centerx, level.ground_y - 46, size=34)
                    else:
                        lives -= 1
                        player.reset()
                        if lives <= 0:
                            game_over = True
                alive_projectiles: List[BossProjectile] = []
                for projectile in boss_projectiles:
                    if not enemies_frozen:
                        projectile.update(level.width, solids)
                    if projectile.alive and projectile.rect.colliderect(player.rect):
                        projectile.alive = False
                        lives -= 1
                        player.reset()
                        if lives <= 0:
                            game_over = True
                    if projectile.alive:
                        alive_projectiles.append(projectile)
                boss_projectiles = alive_projectiles
                camera_x = clamp(player.rect.centerx - self.width / 2, 0, level.width - self.width)
                if settings.map_name in ("Map 1", "Map 2") and player.rect.right >= level.width - 36:
                    self._carried_freeze_items = freeze_item_count
                    next_map = "Map 2" if settings.map_name == "Map 1" else "Map 3"
                    return f"next:{next_map}"

            if victory_animating:
                elapsed = pygame.time.get_ticks() - victory_start_ms
                if elapsed >= 2200:
                    victory_animating = False
                    victory_done = True
            freeze_seconds_left = max(0.0, (enemies_frozen_until - pygame.time.get_ticks()) / 1000.0)
            self._draw_level(
                settings,
                level,
                player,
                coins,
                enemies,
                boss,
                boss_projectiles,
                player_projectiles,
                item_drops,
                victory_item_drop,
                camera_x,
                score,
                lives,
                game_over,
                player_frames,
                controls,
                freeze_item_count,
                freeze_seconds_left,
                victory_animating,
                victory_start_ms,
                victory_done,
            )
            self.clock.tick(60)

        return "quit"

    def _play_music_loop(self, path: str, volume: float) -> None:
        if not pygame.mixer.get_init() or not os.path.isfile(path):
            return
        try:
            if self._current_music_path == path and pygame.mixer.music.get_busy():
                return
            pygame.mixer.music.load(path)
            pygame.mixer.music.set_volume(volume)
            pygame.mixer.music.play(-1)
            self._current_music_path = path
        except pygame.error:
            return

    def _draw_level(
        self,
        settings: GameSettings,
        level: LevelData,
        player: Player,
        coins: List[Coin],
        enemies: List[Enemy],
        boss: Boss | None,
        boss_projectiles: List[BossProjectile],
        player_projectiles: List[PlayerProjectile],
        item_drops: List[ItemDrop],
        victory_item_drop: ItemDrop | None,
        camera_x: float,
        score: int,
        lives: int,
        game_over: bool,
        player_frames: dict,
        controls: dict,
        freeze_item_count: int,
        freeze_seconds_left: float,
        victory_animating: bool,
        victory_start_ms: int,
        victory_done: bool,
    ) -> None:
        self._draw_background(settings, camera_x)
        self._draw_platforms(settings, level, camera_x)
        for coin in coins:
            coin.draw(self.screen, camera_x)
        for item in item_drops:
            item.draw(self.screen, camera_x, self._item_icon_world)
        if victory_item_drop is not None and not victory_item_drop.collected:
            victory_item_drop.draw(self.screen, camera_x, self._victory_item_icon)
        for enemy in enemies:
            enemy.draw(self.screen, camera_x)
        if boss is not None and boss.alive:
            boss.draw(self.screen, camera_x)
        for projectile in boss_projectiles:
            projectile.draw(self.screen, camera_x)
        for projectile in player_projectiles:
            projectile.draw(self.screen, camera_x)
        player.draw(self.screen, camera_x, player_frames)

        progress = clamp(player.rect.centerx / max(1, level.width), 0.0, 1.0)
        track_rect = pygame.Rect(self.width // 2 - 190, 16, 380, 16)
        pygame.draw.rect(self.screen, (18, 28, 44), track_rect, border_radius=8)
        pygame.draw.rect(self.screen, (220, 236, 252), track_rect, 2, border_radius=8)
        fill_rect = pygame.Rect(track_rect.x + 2, track_rect.y + 2, int((track_rect.width - 4) * progress), track_rect.height - 4)
        pygame.draw.rect(self.screen, (109, 209, 141), fill_rect, border_radius=6)

        hud_panel = pygame.Rect(14, 12, 390, 78)
        pygame.draw.rect(self.screen, (14, 22, 36), hud_panel, border_radius=12)
        pygame.draw.rect(self.screen, (236, 246, 255), hud_panel, 2, border_radius=12)
        headline = self.font_small.render(f"Score {score}    Lives {lives}", True, (246, 252, 255))
        subline = self.font_small.render(f"Difficulty: {settings.difficulty}    Map: {settings.map_name}", True, (198, 220, 242))
        self.screen.blit(headline, (hud_panel.x + 14, hud_panel.y + 10))
        self.screen.blit(subline, (hud_panel.x + 14, hud_panel.y + 42))
        if freeze_seconds_left > 0:
            freeze_text = self.font_small.render(f"Freeze: {freeze_seconds_left:.1f}s", True, (167, 224, 255))
            self.screen.blit(freeze_text, (hud_panel.right + 14, hud_panel.y + 10))
        if settings.map_name == "Map 3" and boss is not None:
            boss_track = pygame.Rect(self.width // 2 - 180, 74, 360, 14)
            pygame.draw.rect(self.screen, (34, 24, 47), boss_track, border_radius=7)
            pygame.draw.rect(self.screen, (242, 230, 248), boss_track, 2, border_radius=7)
            hp_ratio = 0.0 if not boss.alive else clamp(boss.hp / max(1, boss.max_hp), 0.0, 1.0)
            boss_fill = pygame.Rect(boss_track.x + 2, boss_track.y + 2, int((boss_track.width - 4) * hp_ratio), boss_track.height - 4)
            pygame.draw.rect(self.screen, (223, 93, 126), boss_fill, border_radius=6)
            boss_text = self.font_small.render("BOSS", True, (255, 236, 244))
            self.screen.blit(boss_text, (boss_track.centerx - boss_text.get_width() // 2, boss_track.y - 20))

        item_panel = pygame.Rect(self.width - 348, 12, 100, 100)
        pygame.draw.rect(self.screen, (14, 22, 36), item_panel, border_radius=12)
        pygame.draw.rect(self.screen, (236, 246, 255), item_panel, 2, border_radius=12)
        if freeze_item_count > 0 and self._item_icon_hud is not None:
            self.screen.blit(self._item_icon_hud, (item_panel.x + 24, item_panel.y + 12))
        elif freeze_item_count > 0:
            pygame.draw.rect(self.screen, (150, 208, 255), pygame.Rect(item_panel.x + 24, item_panel.y + 12, 52, 52), border_radius=8)
        count_text = self.font_small.render(f"x{freeze_item_count}", True, (236, 246, 255))
        self.screen.blit(count_text, (item_panel.centerx - count_text.get_width() // 2, item_panel.bottom - 34))

        self._draw_hand_preview(controls)
        if victory_animating:
            self._draw_victory_effect(victory_start_ms)
        if victory_done:
            self._draw_victory_banner()
        if game_over:
            overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 145))
            self.screen.blit(overlay, (0, 0))
            card = pygame.Rect(self.width // 2 - 250, 165, 500, 190)
            pygame.draw.rect(self.screen, (24, 37, 58), card, border_radius=14)
            pygame.draw.rect(self.screen, (255, 245, 226), card, 3, border_radius=14)
            title = self.font_big.render("Game Over", True, (255, 247, 235))
            hint = self.font_small.render("Click to return to main menu", True, (228, 236, 247))
            self.screen.blit(title, (card.centerx - title.get_width() // 2, card.y + 42))
            self.screen.blit(hint, (card.centerx - hint.get_width() // 2, card.y + 88))
            restart_rect = self._restart_button_rect()
            hovered = restart_rect.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(self.screen, (255, 198, 94) if hovered else (241, 177, 74), restart_rect, border_radius=10)
            pygame.draw.rect(self.screen, (88, 56, 18), restart_rect, 2, border_radius=10)
            restart_text = self.font_small.render("MENU CHINH", True, (44, 31, 18))
            self.screen.blit(restart_text, (restart_rect.centerx - restart_text.get_width() // 2, restart_rect.y + 7))
        pygame.display.flip()

    def _draw_victory_effect(self, start_ms: int) -> None:
        elapsed = max(0, pygame.time.get_ticks() - start_ms)
        t = clamp(elapsed / 2200.0, 0.0, 1.0)
        cx = self.width // 2
        cy = self.height // 2 - 30

        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((255, 238, 165, int(70 * t)))
        self.screen.blit(overlay, (0, 0))

        glow_radius = int(54 + 110 * t)
        pygame.draw.circle(self.screen, (255, 228, 126, int(35 + 75 * t)), (cx, cy), glow_radius)
        pygame.draw.circle(self.screen, (255, 244, 198), (cx, cy), max(28, glow_radius // 2), 2)

        if self._victory_item_icon is not None:
            base = self._victory_item_icon
            scale = 1.0 + 2.2 * t
            size = (max(24, int(base.get_width() * scale)), max(24, int(base.get_height() * scale)))
            item_scaled = pygame.transform.scale(base, size)
            self.screen.blit(item_scaled, (cx - size[0] // 2, cy - size[1] // 2))

    def _draw_victory_banner(self) -> None:
        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 120))
        self.screen.blit(overlay, (0, 0))
        card = pygame.Rect(self.width // 2 - 260, 170, 520, 210)
        pygame.draw.rect(self.screen, (24, 43, 62), card, border_radius=16)
        pygame.draw.rect(self.screen, (255, 240, 194), card, 3, border_radius=16)
        title = self.font_big.render("CHIẾN THẮNG!", True, (255, 240, 194))
        line1 = self.font_small.render("Bạn đã đánh bại boss và nhận được kho báu", True, (232, 241, 252))
        line2 = self.font_small.render("Nhấn chuột vào MENU CHINH để quay về menu", True, (200, 222, 245))
        self.screen.blit(title, (card.centerx - title.get_width() // 2, card.y + 42))
        self.screen.blit(line1, (card.centerx - line1.get_width() // 2, card.y + 98))
        self.screen.blit(line2, (card.centerx - line2.get_width() // 2, card.y + 130))

    def _restart_button_rect(self) -> pygame.Rect:
        return pygame.Rect(self.width // 2 - 95, 286, 190, 42)

    def _draw_hand_preview(self, controls: dict) -> None:
        preview_w = controls.get("preview_width", 0)
        preview_h = controls.get("preview_height", 0)
        preview_rgb = controls.get("preview_rgb", b"")
        panel_margin = 14
        frame_rect = pygame.Rect(self.width - 192 - panel_margin, panel_margin + 32, 192, 144)
        chip_w = 58
        chip_h = 28
        chip_gap_x = 10
        chip_gap_y = 8
        chips_top = frame_rect.bottom + 10
        chips_bottom = chips_top + chip_h * 2 + chip_gap_y
        panel_top = frame_rect.y - 34
        panel_bottom = chips_bottom + 12
        panel_rect = pygame.Rect(frame_rect.x - 12, panel_top, frame_rect.width + 24, panel_bottom - panel_top)
        glow = pygame.Surface((panel_rect.width + 12, panel_rect.height + 12), pygame.SRCALPHA)
        glow.fill((66, 123, 196, 44))
        self.screen.blit(glow, (panel_rect.x - 6, panel_rect.y - 6))
        pygame.draw.rect(self.screen, (16, 26, 40), panel_rect, border_radius=12)
        pygame.draw.rect(self.screen, (234, 244, 255), panel_rect, 2, border_radius=12)
        header_rect = pygame.Rect(panel_rect.x + 2, panel_rect.y + 2, panel_rect.width - 4, 28)
        pygame.draw.rect(self.screen, (34, 55, 84), header_rect, border_radius=10)

        title = self.font_small.render("Hand Tracker", True, (240, 248, 255))
        self.screen.blit(title, (panel_rect.centerx - title.get_width() // 2, panel_rect.y + 4))

        if preview_w and preview_h and preview_rgb:
            frame = pygame.image.frombuffer(preview_rgb, (preview_w, preview_h), "RGB")
            self.screen.blit(frame, frame_rect)
            pygame.draw.rect(self.screen, (235, 235, 235), frame_rect, 2, border_radius=6)
        else:
            pygame.draw.rect(self.screen, (32, 44, 62), frame_rect, border_radius=6)
            no_cam = self.font_small.render("No camera", True, (221, 230, 241))
            self.screen.blit(no_cam, (frame_rect.centerx - no_cam.get_width() // 2, frame_rect.centery - 12))

        chips_left = frame_rect.x + (frame_rect.width - (chip_w * 2 + chip_gap_x)) // 2
        self._draw_gesture_chip(chips_left, chips_top, "L", controls.get("move_left", False), (85, 182, 255), chip_w, chip_h)
        self._draw_gesture_chip(chips_left + chip_w + chip_gap_x, chips_top, "R", controls.get("move_right", False), (108, 224, 134), chip_w, chip_h)
        self._draw_gesture_chip(chips_left, chips_top + chip_h + chip_gap_y, "J", controls.get("jump_signal", False), (255, 205, 95), chip_w, chip_h)
        self._draw_gesture_chip(
            chips_left + chip_w + chip_gap_x, chips_top + chip_h + chip_gap_y, "S", controls.get("shoot_signal", False), (130, 230, 255), chip_w, chip_h
        )

    def _draw_gesture_chip(
        self, x: int, y: int, label: str, active: bool, color: Tuple[int, int, int], width: int = 54, height: int = 26
    ) -> None:
        rect = pygame.Rect(x, y, width, height)
        base = color if active else (66, 78, 94)
        text_color = (24, 24, 24) if active else (220, 230, 245)
        pygame.draw.rect(self.screen, base, rect, border_radius=6)
        pygame.draw.rect(self.screen, (235, 242, 255), rect, 2, border_radius=6)
        text = self.font_small.render(label, True, text_color)
        self.screen.blit(text, (rect.centerx - text.get_width() // 2, rect.y - 1))

    def _draw_background(self, settings: GameSettings, camera_x: float) -> None:
        if settings.map_name == "Map 1" and self._map1_background_image is not None:
            self.screen.blit(self._map1_background_image, (0, 0))
            self._draw_clouds(camera_x)
            return
        if settings.map_name == "Map 2" and self._map2_background_image is not None:
            self.screen.blit(self._map2_background_image, (0, 0))
            self._draw_clouds(camera_x)
            return
        if settings.map_name == "Map 3" and self._map3_background_image is not None:
            self.screen.blit(self._map3_background_image, (0, 0))
            self._draw_clouds(camera_x)
            return
        if self._background_image is not None:
            self.screen.blit(self._background_image, (0, 0))
        else:
            if settings.map_name == "Map 2":
                sky_top = (88, 119, 168)
                sky_bottom = (206, 225, 255)
                hill_color = (101, 131, 170)
                mountain_color = (69, 90, 124)
            elif settings.map_name == "Map 3":
                sky_top = (146, 164, 219)
                sky_bottom = (240, 228, 255)
                hill_color = (164, 172, 204)
                mountain_color = (119, 108, 166)
            else:
                sky_top = (120, 205, 255)
                sky_bottom = (224, 247, 255)
                hill_color = (111, 189, 121)
                mountain_color = (79, 149, 100)

            for y in range(self.height):
                t = y / max(1, self.height - 1)
                color = (
                    int(sky_top[0] * (1 - t) + sky_bottom[0] * t),
                    int(sky_top[1] * (1 - t) + sky_bottom[1] * t),
                    int(sky_top[2] * (1 - t) + sky_bottom[2] * t),
                )
                pygame.draw.line(self.screen, color, (0, y), (self.width, y))

            for i in range(-2, 6):
                cx = i * 240 + 80
                pygame.draw.circle(self.screen, (248, 252, 255), (cx, 96), 30)
                pygame.draw.circle(self.screen, (248, 252, 255), (cx + 34, 86), 24)
                pygame.draw.circle(self.screen, (248, 252, 255), (cx + 60, 98), 26)

            for i in range(-2, 6):
                bx = i * 320
                pygame.draw.ellipse(self.screen, (95, 125, 170), (bx, 260, 320, 170))

            for i in range(-2, 6):
                base_x = i * 260
                pygame.draw.circle(self.screen, mountain_color, (base_x + 40, 410), 120)
                pygame.draw.circle(self.screen, hill_color, (base_x + 170, 430), 100)
            pygame.draw.circle(self.screen, (255, 228, 132), (820, 90), 34)
            pygame.draw.circle(self.screen, (255, 240, 170), (820, 90), 48, 3)

        self._draw_clouds(camera_x)

    def _draw_clouds(self, camera_x: float) -> None:
        if not self._cloud_layout:
            return
        for world_x, y, cloud_surface in self._cloud_layout:
            screen_x = int(world_x - camera_x * 0.28)
            if screen_x > self.width + 80 or screen_x + cloud_surface.get_width() < -80:
                continue
            self.screen.blit(cloud_surface, (screen_x, y))

    def _draw_platforms(self, settings: GameSettings, level: LevelData, camera_x: float) -> None:
        ground_color = (118, 87, 53)
        grass_color = (86, 170, 92)
        ground_y = level.ground_y
        tile_width = 64
        ground_tile = self._map3_ground_tile if settings.map_name == "Map 3" and self._map3_ground_tile is not None else self._ground_tile

        for x in range(0, level.width, tile_width):
            screen_x = int(x - camera_x)
            tile_rect = pygame.Rect(screen_x, ground_y, tile_width, self.height - ground_y)
            if ground_tile is not None:
                y = ground_y
                while y < self.height:
                    self.screen.blit(ground_tile, (screen_x, y))
                    y += ground_tile.get_height()
            else:
                pygame.draw.rect(self.screen, ground_color, tile_rect)
                pygame.draw.rect(self.screen, grass_color, (screen_x, ground_y, tile_width, 14))
                pygame.draw.line(self.screen, (132, 198, 112), (screen_x, ground_y + 3), (screen_x + tile_width, ground_y + 3), 2)
                pygame.draw.line(self.screen, (96, 69, 38), (screen_x, ground_y + 22), (screen_x + tile_width, ground_y + 22), 2)

        for platform in level.platforms:
            rect = pygame.Rect(platform.x - int(camera_x), platform.y, platform.width, platform.height)
            if self._platform_tile is not None:
                tile = pygame.transform.scale(self._platform_tile, (rect.width, rect.height))
                self.screen.blit(tile, rect)
            else:
                pygame.draw.rect(self.screen, (186, 142, 90), rect, border_radius=6)
                pygame.draw.rect(self.screen, (122, 90, 53), rect, 2, border_radius=6)
                pygame.draw.rect(self.screen, (226, 193, 136), (rect.x, rect.y, rect.width, 6), border_radius=4)
                shadow = pygame.Surface((rect.width, 6), pygame.SRCALPHA)
                shadow.fill((0, 0, 0, 35))
                self.screen.blit(shadow, (rect.x, rect.bottom - 6))

        for moving in level.moving_platforms:
            platform = moving.rect
            rect = pygame.Rect(platform.x - int(camera_x), platform.y, platform.width, platform.height)
            pygame.draw.rect(self.screen, (112, 176, 232), rect, border_radius=6)
            pygame.draw.rect(self.screen, (36, 78, 122), rect, 2, border_radius=6)
            pygame.draw.rect(self.screen, (186, 226, 255), (rect.x, rect.y, rect.width, 5), border_radius=4)

        for crate in level.crates:
            rect = pygame.Rect(crate.x - int(camera_x), crate.y, crate.width, crate.height)
            if self._crate_tile is not None:
                self.screen.blit(self._crate_tile, rect)
            else:
                pygame.draw.rect(self.screen, (173, 117, 68), rect, border_radius=4)
                pygame.draw.rect(self.screen, (102, 66, 38), rect, 2, border_radius=4)
                pygame.draw.line(self.screen, (214, 160, 106), (rect.x + 4, rect.y + 6), (rect.right - 4, rect.bottom - 6), 2)
                pygame.draw.line(self.screen, (214, 160, 106), (rect.right - 4, rect.y + 6), (rect.x + 4, rect.bottom - 6), 2)

        if self._decor_tiles:
            for x, decor_index in level.decor_spots:
                if decor_index < 0 or decor_index >= len(self._decor_tiles):
                    continue
                tile = self._decor_tiles[decor_index]
                draw_x = int(x - camera_x)
                if draw_x > self.width + 40 or draw_x + tile.get_width() < -40:
                    continue
                draw_y = level.ground_y - tile.get_height() + 6
                self.screen.blit(tile, (draw_x, draw_y))

        if self._large_decor_tiles:
            for x, decor_index in level.large_decor_spots:
                if decor_index < 0 or decor_index >= len(self._large_decor_tiles):
                    continue
                tile = self._large_decor_tiles[decor_index]
                draw_x = int(x - camera_x)
                if draw_x > self.width + 60 or draw_x + tile.get_width() < -60:
                    continue
                draw_y = level.ground_y - tile.get_height() + 8
                self.screen.blit(tile, (draw_x, draw_y))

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
