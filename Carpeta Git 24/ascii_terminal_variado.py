#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ascii_terminal.py —— Un MP4 convertido en animación ASCII que se reproduce SOLO en la terminal.

Tres formas de dibujar (--render)
---------------------------------
  chars    ASCII clásico: un carácter por celda. El look "Matrix".
  half     Semi-bloques '▀': cada celda lleva DOS colores (arriba/abajo) -> el doble de
           detalle vertical y color real. Se ve casi como una imagen.
  braille  Patrones braille: 2x4 puntos por celda con tramado ordenado (semitono).
           Mucho detalle en contornos y texturas; el color se promedia por celda.

Cómo se gana nitidez (--sharpen, --clahe, --contrast, --dither, --resample, --chars)
-----------------------------------------------------------------------------------
  * --sharpen  máscara de enfoque (unsharp mask): recupera el borde que se pierde al reducir.
  * --clahe    contraste local adaptativo: revela detalle en zonas planas u oscuras.
  * --contrast contraste global.
  * --dither   tramado ordenado (Bayer 8x8): rompe las bandas de tono y añade textura fina.
  * --resample área / bilineal / cúbica / Lanczos: cómo se promedia el bloque de píxeles.
  * --chars    rampa de caracteres (presets: classic, dense, blocks, minimal) -> más niveles.

Mezclar braille con caracteres ASCII (--ascii-mix)
--------------------------------------------------
  El braille aporta precisión en bordes y texturas; las zonas planas no necesitan 8 puntos para
  describirse. Con --ascii-mix se dibuja una fracción de las celdas como carácter ASCII y el resto
  sigue en braille. Con el criterio por defecto (--mix-by detail) se convierten las celdas MÁS
  PLANAS, así que todos los contornos y detalles finos permanecen en braille.

    python ascii_terminal.py video.mp4 --render braille --braille-sharpen 1.0 --ascii-mix 0.2
    python ascii_terminal.py video.mp4 --render braille --ascii-mix 0.35 --mix-by random

Requisitos
----------
    pip install opencv-python numpy

Uso
---
    python ascii_terminal.py video.mp4                        # ASCII clásico a color
    python ascii_terminal.py video.mp4 --render half          # máxima nitidez "fotográfica"
    python ascii_terminal.py video.mp4 --render braille       # máximo detalle en puntos
    python ascii_terminal.py video.mp4 --sharpen 0.8 --clahe 2 --dither
    python ascii_terminal.py video.mp4 --chars dense --clahe 1.5
    python ascii_terminal.py video.mp4 --gamma 0.7 --render half -w 120

Color (--color)
---------------
    auto (por defecto)  COLORTERM=truecolor -> 24 bits | TERM con 256color -> 256
                        Windows -> 24 bits tras activar el modo VT | resto -> 256
    truecolor | 256 | none

Teclas
------
    Ctrl+C  salir (restaura pantalla y cursor)
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import sys
import time
from typing import Callable, Iterator, Optional, Tuple

import cv2
import numpy as np

# ----------------------------------------------------------------------------------
# Rampas de caracteres (de más oscuro a más claro)
# ----------------------------------------------------------------------------------
RAMPS = {
    "classic": " .:-=+*#%@",
    "dense": " .'`^\",:;Il!i~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$",
    "blocks": " ░▒▓█",
    "minimal": " .oO@",
}
DEFAULT_RAMP = "classic"

# Matriz de Bayer 8x8 normalizada (0-1) para el tramado ordenado
BAYER8 = np.array([
    [0, 32, 8, 40, 2, 34, 10, 42],
    [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38],
    [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41],
    [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37],
    [63, 31, 55, 23, 61, 29, 53, 21],
], dtype=np.float32) / 64.0

# Matriz de Bayer 4x4 (0-1) para el tramado del braille: convierte el brillo en densidad de puntos
BAYER4 = np.array([
    [0, 8, 2, 10],
    [12, 4, 14, 6],
    [3, 11, 1, 9],
    [15, 7, 13, 5],
], dtype=np.float32) / 16.0

# Puntos braille: pesos de cada uno de los 8 puntos dentro de la celda (2 x 4)
BRAILLE_WEIGHTS = np.array([[0x01, 0x08],
                            [0x02, 0x10],
                            [0x04, 0x20],
                            [0x40, 0x80]], dtype=np.uint16)
BRAILLE_CHARS = np.array([chr(0x2800 + i) for i in range(256)], dtype=object)

RESAMPLE = {
    "area": cv2.INTER_AREA,
    "linear": cv2.INTER_LINEAR,
    "cubic": cv2.INTER_CUBIC,
    "lanczos": cv2.INTER_LANCZOS4,
}


# ----------------------------------------------------------------------------------
# 0. Compatibilidad de la terminal
# ----------------------------------------------------------------------------------


def setup_stdout_utf8() -> bool:
    """Fuerza UTF-8 en la salida (los bloques '▀' y el braille son Unicode)."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        return True
    except Exception:
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace",
                                          line_buffering=True)
            return True
        except Exception:
            return False


def enable_windows_ansi() -> bool:
    """Activa el modo VT de la consola de Windows (sin esto los códigos ANSI salen como texto)."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        flag = 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        if mode.value & flag:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | flag))
    except Exception:
        return False


def detect_color_mode(requested: str) -> str:
    """Profundidad de color real disponible, para que el color siempre se vea."""
    if requested != "auto":
        return requested
    colorterm = os.environ.get("COLORTERM", "").lower()
    term = os.environ.get("TERM", "").lower()
    if colorterm in ("truecolor", "24bit"):
        return "truecolor"
    if os.name == "nt":
        return "truecolor" if enable_windows_ansi() else "256"
    if "256color" in term:
        return "256"
    return "256"


def fit_grid(term_cols: int, term_lines: int, src_w: int, src_h: int,
             aspect: float, width_override: int = 0) -> Tuple[int, int]:
    """Celdas (columnas, filas) que caben en la ventana sin deformar la imagen."""
    cols = width_override if width_override > 0 else term_cols - 1
    cols = max(cols, 8)
    rows = max(int(round(cols * (src_h / max(src_w, 1)) * aspect)), 3)

    max_rows = max(term_lines - 2, 6)
    if rows > max_rows:
        cols = max(int(cols * max_rows / rows), 8)
        rows = max(int(round(cols * (src_h / max(src_w, 1)) * aspect)), 3)
    return cols, rows


# ----------------------------------------------------------------------------------
# 1. Lectura del video
# ----------------------------------------------------------------------------------


def probe_video(path: str) -> dict:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        sys.exit(f"[ERROR] OpenCV no puede abrir el video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    nb = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    if fps <= 0 or fps != fps:
        fps = 25.0
    return {"width": width, "height": height, "fps": fps,
            "nb_frames": nb, "duration": nb / fps if nb else 0.0}


def rotate_frame(frame: np.ndarray, angle: int) -> np.ndarray:
    if angle == 90:
        return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    if angle == 180:
        return cv2.rotate(frame, cv2.ROTATE_180)
    if angle == 270:
        return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return frame


def make_enhancer(clahe_clip: float, sharpen: float, contrast: float, brightness: float):
    """Devuelve la función que prepara cada fotograma ANTES de reducirlo a la rejilla.

    El orden importa: primero contraste local (CLAHE) para que las sombras muestren detalle,
    luego contraste/brillo globales y por último el enfoque (unsharp mask), que compensa el
    suavizado que produce el promedio de píxeles al reducir.
    """
    clahe = cv2.createCLAHE(clipLimit=clahe_clip, tileGridSize=(8, 8)) if clahe_clip > 0 else None

    def enhance(frame: np.ndarray) -> np.ndarray:
        out = frame
        if clahe is not None:
            lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
            l, a, b = cv2.split(lab)
            out = cv2.cvtColor(cv2.merge([clahe.apply(l), a, b]), cv2.COLOR_LAB2BGR)
        if contrast != 1.0 or brightness != 0.0:
            f = out.astype(np.float32) * contrast + brightness * 255.0
            out = np.clip(f, 0, 255).astype(np.uint8)
        if sharpen > 0:
            blur = cv2.GaussianBlur(out, (0, 0), 1.2)
            out = cv2.addWeighted(out, 1.0 + sharpen, blur, -sharpen, 0)
            out = np.clip(out, 0, 255).astype(np.uint8)
        return out

    return enhance


def iter_frames(
    path: str, cols: int, rows: int, fps: Optional[float] = None,
    start: Optional[float] = None, end: Optional[float] = None, rotate: int = 0,
    pre: Optional[Callable[[np.ndarray], np.ndarray]] = None,
    interp: int = cv2.INTER_AREA,
) -> Iterator[np.ndarray]:
    """Genera fotogramas ya reducidos a la rejilla de píxeles (rows, cols, 3) en BGR."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        sys.exit(f"[ERROR] OpenCV no puede abrir el video: {path}")

    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if src_fps <= 0:
        src_fps = 25.0
    frame_dur = 1.0 / src_fps

    if start:
        cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000.0)

    next_target: Optional[float] = None
    read_count = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            read_count += 1

            pos = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            t = pos - frame_dur if pos and pos > 0 else read_count * frame_dur

            if start is not None and t < start - 1e-3:
                continue
            if end is not None and t > end + 1e-3:
                break
            if fps and fps > 0:
                if next_target is None:
                    next_target = t
                if t + 1e-3 < next_target:
                    continue
                next_target += 1.0 / fps
                if next_target < t:
                    next_target = t + 1.0 / fps

            frame = rotate_frame(frame, rotate)
            if pre is not None:            # filtros a resolución original (más información)
                frame = pre(frame)
            yield cv2.resize(frame, (cols, rows), interpolation=interp)
    finally:
        cap.release()


# ----------------------------------------------------------------------------------
# 2. Fotograma BGR -> celdas (carácter + colores) -> texto ANSI
# ----------------------------------------------------------------------------------


def _rgb_to_256(rgb: np.ndarray) -> np.ndarray:
    """Aproxima RGB a la paleta de 256 colores (cubo 6x6x6 + rampa de grises)."""
    r = rgb[..., 0].astype(np.int32)
    g = rgb[..., 1].astype(np.int32)
    b = rgb[..., 2].astype(np.int32)

    ri = np.clip((r * 5 + 127) // 255, 0, 5)
    gi = np.clip((g * 5 + 127) // 255, 0, 5)
    bi = np.clip((b * 5 + 127) // 255, 0, 5)
    cube = 16 + 36 * ri + 6 * gi + bi
    cube_rgb = np.stack([ri * 51, gi * 51, bi * 51], axis=-1)

    gray_level = np.clip(((r + g + b) // 3 - 8) // 10, 0, 23)
    gray = 232 + gray_level
    gray_rgb = np.repeat((8 + 10 * gray_level)[..., None], 3, axis=-1)

    d_cube = ((rgb.astype(np.int32) - cube_rgb) ** 2).sum(axis=-1)
    d_gray = ((rgb.astype(np.int32) - gray_rgb) ** 2).sum(axis=-1)
    return np.where(d_gray < d_cube, gray, cube).astype(np.int32)


class Renderer:
    """Convierte un fotograma en celdas (carácter + color/es) y luego en texto ANSI.

    La serialización agrupa celdas contiguas del mismo color en *tramos*: un solo código ANSI
    pinta varios caracteres. Los códigos se guardan en caché, así un color repetido no se
    reconstruye y el tráfico a la terminal se mantiene bajo.
    """

    def __init__(self, mode: str, ramp: str, color_mode: str, gamma: float = 1.0,
                 invert: bool = False, dither: bool = False, braille_bias: float = 0.0,
                 braille_sharpen: float = 0.8, ascii_mix: float = 0.0, mix_by: str = "detail"):
        self.mode = mode
        self.ramp = ramp
        self.color_mode = color_mode if (color_mode != "none" or mode == "chars") else "256"
        self.invert = invert
        self.dither = dither and mode == "chars"
        self.braille_bias = braille_bias
        self.braille_sharpen = braille_sharpen
        self.ascii_mix = min(max(ascii_mix, 0.0), 1.0)
        self.mix_by = mix_by
        self.n = len(ramp)
        self.ascii_ramp = ramp.isascii()
        self.codes = np.frombuffer(ramp.encode("ascii"), dtype=np.uint8) if self.ascii_ramp else None
        self.table = np.array(list(ramp), dtype=object)
        self._cache: dict[int, str] = {}
        if gamma != 1.0:
            lut = np.clip(255.0 * np.power(np.linspace(0.0, 1.0, 256), gamma), 0, 255)
            self.lut = lut.astype(np.uint8)
        else:
            self.lut = None

    # ---------- celdas ------------------------------------------------------------
    def cells(self, bgr: np.ndarray):
        """Devuelve (chars, fg, bg): matriz de caracteres, color frontal y de fondo (o None)."""
        if self.mode == "chars":
            return self._cells_chars(bgr)
        if self.mode == "half":
            return self._cells_half(bgr)
        return self._cells_braille(bgr)

    def _gray(self, bgr: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        if self.lut is not None:
            gray = cv2.LUT(gray, self.lut)
        return gray

    def _cells_chars(self, bgr: np.ndarray):
        gray = self._gray(bgr)
        if self.dither:
            h, w = gray.shape
            tile = np.tile(BAYER8, (h // 8 + 1, w // 8 + 1))[:h, :w]
            step = 256.0 / self.n
            gray = np.clip(gray.astype(np.float32) + (tile - 0.5) * step, 0, 255).astype(np.uint8)

        idx = ((gray.astype(np.uint16) * self.n) >> 8).astype(np.int16)
        idx = np.clip(idx, 0, self.n - 1)
        if self.invert:
            idx = (self.n - 1) - idx

        if self.ascii_ramp:
            chars = np.take(self.codes, idx).view(np.uint8)
            chars_str = np.array([chr(c) for c in range(256)], dtype=object)[chars]
        else:
            chars_str = self.table[idx]
        return chars_str, bgr[:, :, ::-1], None   # BGR -> RGB

    def _cells_half(self, bgr: np.ndarray):
        """Semi-bloques: color de arriba como frontal y de abajo como fondo de la celda."""
        if self.invert:
            bgr = 255 - bgr
        top = bgr[0::2][:, :, ::-1]
        bot = bgr[1::2][:, :, ::-1]
        rows, cols = top.shape[:2]
        chars = np.full((rows, cols), "\u2580", dtype=object)  # '▀' mitad superior
        return chars, top, bot

    def _cells_braille(self, bgr: np.ndarray):
        """2x4 puntos por celda, con tramado ordenado: más brillo -> más puntos encendidos.

        El umbral no es un valor fijo ni la media de la celda (eso produce ruido en zonas
        planas): se compara el brillo de cada punto con la matriz de Bayer 4x4, de modo que
        cada celda reproduce su tono mediante densidad de puntos, como un semitono de imprenta.
        """
        gray = self._gray(bgr)
        h, w = gray.shape
        rows, cols = h // 4, w // 2
        gray = gray[:rows * 4, :cols * 2]
        rgb = bgr[:rows * 4, :cols * 2][:, :, ::-1]

        lum = gray.astype(np.float32)
        if self.braille_sharpen > 0:
            # enfoque a resolución de punto: las zonas planas quedan lisas y los bordes nítidos
            blur = cv2.GaussianBlur(lum, (0, 0), 1.1)
            lum = np.clip(lum + self.braille_sharpen * (lum - blur), 0, 255)
        lum /= 255.0
        tile = np.tile(BAYER4, (rows * 4 // 4 + 1, cols * 2 // 4 + 1))[:rows * 4, :cols * 2]
        threshold = np.clip(tile + self.braille_bias, -0.5, 1.5)
        mask = lum > threshold
        if self.invert:
            mask = ~mask
        mask = mask.reshape(rows, 4, cols, 2)

        code = (mask * BRAILLE_WEIGHTS[None, :, None, :]).sum(axis=(1, 3)).astype(np.uint16)
        chars = BRAILLE_CHARS[code]

        # color = media de los puntos encendidos de la celda (si no hay, media de la celda)
        weights = mask.astype(np.float32)
        counts = weights.sum(axis=(1, 3))[:, :, None]
        rgb_cells = rgb.reshape(rows, 4, cols, 2, 3).astype(np.float32)
        sums = (rgb_cells * weights[:, :, :, :, None]).sum(axis=(1, 3))
        color = np.where(counts > 0, sums / np.maximum(counts, 1),
                         rgb_cells.mean(axis=(1, 3))).astype(np.uint8)

        if self.ascii_mix > 0:
            chars, color = self._mix_ascii(bgr, chars, color, rgb_cells, gray.reshape(rows, 4, cols, 2))
        return chars, color, None

    def _mix_ascii(self, bgr, braille_chars, braille_color, rgb_cells, gray_cells):
        """Sustituye una fracción de celdas braille por caracteres ASCII, sin tocar el resto.

        La idea: el braille aporta precisión en bordes y texturas; las zonas planas no necesitan
        8 puntos para describirse, así que ahí caben los caracteres ASCII y el resultado gana
        "aspecto de ASCII art" sin perder resolución en el detalle.
        """
        rows, cols = braille_chars.shape

        # color y carácter ASCII por celda (promediando el bloque 4x2 del braille)
        cell_bgr = cv2.resize(bgr, (cols, rows), interpolation=cv2.INTER_AREA)
        chars_c, fg_c, _ = self._cells_chars(cell_bgr)

        if self.mix_by == "detail":          # celdas más planas -> ASCII
            score = gray_cells.std(axis=(1, 3))
            thr = np.quantile(score, self.ascii_mix)
            use_chars = score <= thr
        elif self.mix_by == "bright":        # celdas más claras -> ASCII
            score = gray_cells.mean(axis=(1, 3))
            use_chars = score >= np.quantile(score, 1.0 - self.ascii_mix)
        elif self.mix_by == "dark":          # celdas más oscuras -> ASCII
            score = gray_cells.mean(axis=(1, 3))
            use_chars = score <= np.quantile(score, self.ascii_mix)
        else:                                # "random": patrón fijo (Bayer), no parpadea
            mask = np.tile(BAYER4, (rows // 4 + 1, cols // 4 + 1))[:rows, :cols]
            use_chars = mask < self.ascii_mix

        chars = np.where(use_chars, chars_c, braille_chars)
        color = np.where(use_chars[:, :, None], fg_c, braille_color)
        return chars, color.astype(np.uint8)

    # ---------- serialización a ANSI ---------------------------------------------
    def _prefix(self, key: int, fg_rgb, bg_rgb) -> str:
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if self.color_mode == "truecolor":
            code = f"\x1b[38;2;{int(fg_rgb[0])};{int(fg_rgb[1])};{int(fg_rgb[2])}m"
            if bg_rgb is not None:
                code += f"\x1b[48;2;{int(bg_rgb[0])};{int(bg_rgb[1])};{int(bg_rgb[2])}m"
        else:
            code = f"\x1b[38;5;{key & 0xFF}m"
            if bg_rgb is not None:
                code += f"\x1b[48;5;{(key >> 8) & 0xFF}m"
        self._cache[key] = code
        return code

    def _color_keys(self, fg: np.ndarray, bg: Optional[np.ndarray]) -> np.ndarray:
        if self.color_mode == "256":
            key = _rgb_to_256(fg)
            if bg is not None:
                key = key | (_rgb_to_256(bg) << 8)
            return key
        q = (fg >> 3).astype(np.int64)
        key = (q[..., 0] << 10) | (q[..., 1] << 5) | q[..., 2]
        if bg is not None:
            qb = (bg >> 3).astype(np.int64)
            key = (key << 15) | ((qb[..., 0] << 10) | (qb[..., 1] << 5) | qb[..., 2])
        return key

    def serialize(self, chars: np.ndarray, fg: np.ndarray, bg: Optional[np.ndarray]) -> str:
        rows, cols = chars.shape
        if self.color_mode == "none":
            return "\n".join("".join(row) for row in chars)

        keys = self._color_keys(fg, bg)
        lines = []
        for y in range(rows):
            row_key = keys[y]
            changes = np.flatnonzero(row_key[1:] != row_key[:-1]) + 1
            starts = np.concatenate(([0], changes))
            ends = np.concatenate((changes, [cols]))
            parts = []
            for s, e in zip(starts, ends):
                k = int(row_key[s])
                parts.append(self._prefix(k, fg[y, s], None if bg is None else bg[y, s]))
                parts.append("".join(chars[y, s:e]))
            parts.append("\x1b[0m")
            lines.append("".join(parts))
        return "\n".join(lines)

    def render(self, bgr: np.ndarray) -> str:
        chars, fg, bg = self.cells(bgr)
        return self.serialize(chars, fg, bg)


# ----------------------------------------------------------------------------------
# 3. Reproducción en la terminal
# ----------------------------------------------------------------------------------


def play(frames: Iterator[str], fps: float, altscreen: bool = True) -> int:
    out = sys.stdout
    enter = "\x1b[?1049h" if altscreen else ""
    leave = "\x1b[?1049l" if altscreen else ""
    interval = 1.0 / fps if fps > 0 else 0.04

    shown, behind = 0, 0.0
    out.write(enter + "\x1b[2J\x1b[?25l")
    out.flush()
    t0 = time.perf_counter()
    try:
        for text in frames:
            out.write("\x1b[H" + text + "\x1b[J")
            out.flush()
            shown += 1
            delay = t0 + shown * interval - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                behind += -delay
    except KeyboardInterrupt:
        pass
    finally:
        out.write(leave + "\x1b[?25h")
        out.flush()
        if behind > 0.25:
            sys.stderr.write(
                f"\n[nota] La terminal no llega a {fps:.0f} fps (atraso acumulado {behind:.1f} s).\n"
                "       Prueba con menos columnas (-w), menos fps (--fps) o --color 256.\n"
            )
    return shown


# ----------------------------------------------------------------------------------
# 4. Interfaz de línea de comandos
# ----------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Reproduce un video MP4 como animación de caracteres en la terminal.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("video", help="Ruta del video (.mp4, .mov, .avi, .mkv...)")

    p.add_argument("-w", "--width", type=int, default=0,
                   help="Columnas de caracteres (0 = ancho de la ventana)")
    p.add_argument("--aspect", type=float, default=0.5,
                   help="Alto/ancho del carácter (0.5 compensa que sea el doble de alto)")
    p.add_argument("--render", default="chars", choices=["chars", "half", "braille"],
                   help="chars = ASCII clásico | half = semi-bloques 2x vertical | braille = 2x4 puntos")
    p.add_argument("--chars", default=DEFAULT_RAMP,
                   help="Rampa: preset (classic, dense, blocks, minimal) o cadena propia")

    # --- nitidez ---
    p.add_argument("--sharpen", type=float, default=0.0,
                   help="Enfoque (unsharp mask). 0 = sin enfoque; 0.5-1.2 = nítido")
    p.add_argument("--clahe", type=float, default=0.0,
                   help="Contraste local adaptativo (0 = off; 1-3 revela detalle en sombras)")
    p.add_argument("--contrast", type=float, default=1.0, help="Contraste global (1.0 = original)")
    p.add_argument("--brightness", type=float, default=0.0,
                   help="Brillo global en tanto por uno (-0.2 a 0.2)")
    p.add_argument("--gamma", type=float, default=1.0, help="Brillo: <1 aclara sombras, >1 las oscurece")
    p.add_argument("--dither", action="store_true", help="Tramado ordenado Bayer 8x8 (solo --render chars)")
    p.add_argument("--resample", default="area", choices=list(RESAMPLE),
                   help="Filtro al reducir: area (promedio) | linear | cubic | lanczos (más nítido)")
    p.add_argument("--invert", action="store_true", help="Invertir la imagen/rampa")
    p.add_argument("--ascii-mix", type=float, default=0.0,
                   help="Fracción de celdas que se dibujan como carácter ASCII en braille (0-1)")
    p.add_argument("--mix-by", default="detail", choices=["detail", "random", "bright", "dark"],
                   help="Qué celdas pasan a ASCII: detail (zonas planas) | random | bright | dark")
    p.add_argument("--braille-sharpen", type=float, default=0.8,
                   help="Enfoque de los puntos braille (0 = sin enfoque; 0.5-1.5 más definición)")
    p.add_argument("--braille-bias", type=float, default=0.0,
                   help="Desplaza el umbral del braille: >0 = menos puntos (más limpio), <0 = más puntos")

    # --- color y reproducción ---
    p.add_argument("--color", default="auto", choices=["auto", "truecolor", "256", "none"],
                   help="Profundidad de color de la salida")
    p.add_argument("--fps", type=float, default=None,
                   help="Fotogramas por segundo (None = los del video, máximo 30)")
    p.add_argument("--start", type=float, default=None, help="Segundo inicial")
    p.add_argument("--end", type=float, default=None, help="Segundo final")
    p.add_argument("--rotate", type=int, default=0, choices=[0, 90, 180, 270],
                   help="Rotar el video (algunos móviles lo guardan tumbado)")
    p.add_argument("--loop", action="store_true", help="Repetir en bucle (Ctrl+C para salir)")
    p.add_argument("--no-altscreen", action="store_true",
                   help="No usar la pantalla alternativa (deja los fotogramas en el historial)")
    return p


def main() -> None:
    args = build_parser().parse_args()

    if not os.path.exists(args.video):
        sys.exit(f"[ERROR] No existe el archivo: {args.video}")

    ramp = RAMPS.get(args.chars, args.chars)
    if len(ramp) < 2:
        sys.exit("[ERROR] --chars necesita al menos 2 caracteres (o un preset válido).")

    setup_stdout_utf8()
    info = probe_video(args.video)

    video_fps = info["fps"]
    play_fps = args.fps if args.fps and args.fps > 0 else min(video_fps, 30.0)

    # --- rejilla de celdas ajustada a la ventana ---
    term = shutil.get_terminal_size((100, 40))
    src_w, src_h = info["width"] or 16, info["height"] or 9
    if args.rotate in (90, 270):
        src_w, src_h = src_h, src_w
    cols, rows_cells = fit_grid(term.columns, term.lines, src_w, src_h, args.aspect, args.width)

    # --- resolución real de muestreo según el modo ---
    if args.render == "half":
        px_cols, px_rows = cols, rows_cells * 2
    elif args.render == "braille":
        px_cols, px_rows = cols * 2, rows_cells * 4
    else:
        px_cols, px_rows = cols, rows_cells

    mode = detect_color_mode(args.color)
    if args.render in ("half", "braille") and mode == "none":
        sys.stderr.write("[aviso] --render half/braille usa dos colores por celda: se activa color 256.\n")
        mode = "256"

    if args.ascii_mix > 0 and args.render != "braille":
        sys.stderr.write("[aviso] --ascii-mix solo aplica a --render braille; se ignora.\n")

    renderer = Renderer(args.render, ramp, mode, args.gamma, args.invert,
                        args.dither, args.braille_bias, args.braille_sharpen,
                        args.ascii_mix, args.mix_by)
    enhance = make_enhancer(args.clahe, args.sharpen, args.contrast, args.brightness)

    if not sys.stdout.isatty():
        sys.stderr.write("[aviso] La salida no es una terminal interactiva; se imprimirán igual los fotogramas.\n")

    mix_line = (f"Mezcla   : {args.ascii_mix*100:.0f}% de celdas ASCII · criterio {args.mix_by}\n"
                if args.render == "braille" and args.ascii_mix > 0 else "")

    sys.stderr.write(
        f"Video    : {info['width']}x{info['height']} · {video_fps:.2f} fps · {info['duration']:.1f} s\n"
        f"Modo     : {args.render} · rampa '{args.chars}' ({len(ramp)} niveles) · color {mode}\n"
        + mix_line +
        f"Rejilla  : {cols}x{rows_cells} celdas -> muestreo {px_cols}x{px_rows} puntos\n"
        f"Nitidez  : sharpen {args.sharpen} · clahe {args.clahe} · contraste {args.contrast}"
        f"{' · dither' if args.dither else ''} · {args.resample}\n"
        f"Reproducción: {play_fps:.2f} fps · salir con Ctrl+C\n"
    )

    def frames() -> Iterator[str]:
        for bgr in iter_frames(args.video, px_cols, px_rows, args.fps, args.start, args.end,
                               args.rotate, enhance, RESAMPLE[args.resample]):
            yield renderer.render(bgr)

    while True:
        play(frames(), play_fps, altscreen=not args.no_altscreen)
        if not args.loop:
            break


if __name__ == "__main__":
    main()
