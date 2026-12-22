#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_web.py —— Convierte uno o varios videos de flores en el paquete que usa la página.

Genera:
    web/assets/flores.png   (spritesheet: todos los fotogramas en braille)
    web/assets/flores.js    (metadatos: fps, tamaño de celda, nº de fotogramas)

Uso:
    python build_web.py flor.mp4
    python build_web.py flor.mp4 flor2.mp4 --cols 90 --fps 25 --dot 2 --bounce

Necesita estar en la misma carpeta que ascii_terminal.py (o en la carpeta padre).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

# --- localizar ascii_terminal.py ------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
for cand in (HERE, os.path.dirname(HERE), os.getcwd()):
    if os.path.exists(os.path.join(cand, "ascii_terminal.py")):
        sys.path.insert(0, cand)
        break
from ascii_terminal import Renderer  # noqa: E402

# pesos de los 8 puntos braille dentro de la celda (2 columnas x 4 filas)
WEIGHTS = np.array([[0x01, 0x08],
                    [0x02, 0x10],
                    [0x04, 0x20],
                    [0x40, 0x80]], dtype=np.uint16)


def leer_fotogramas(path, cols, rows, fps, max_seconds=None):
    """Devuelve fotogramas BGR reducidos a la rejilla braille (cols*2 x rows*4)."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        sys.exit(f"[ERROR] No puedo abrir el video: {path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if src_fps <= 0:
        src_fps = 25.0
    out = []
    t0 = 0.0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if max_seconds and len(out) / max(fps or src_fps, 1) > max_seconds:
            break
        small = cv2.resize(frame, (cols * 2, rows * 4), interpolation=cv2.INTER_AREA)
        out.append(small)
    cap.release()

    if fps and fps > 0:  # submuestreo simple a los fps pedidos
        step = max(int(round(src_fps / fps)), 1)
        out = out[::step]
    return out


def fotograma_a_imagen(chars, color, dot):
    """Dibuja un fotograma braille como imagen RGB (un cuadradito por punto)."""
    rows, cols = chars.shape
    codes = np.array([[ord(str(c)) - 0x2800 for c in row] for row in chars], dtype=np.uint16)
    bits = (codes[:, None, :, None] & WEIGHTS[None, :, None, :]) > 0     # rows,4,cols,2
    mask = bits.reshape(rows * 4, cols * 2)

    col = np.repeat(np.repeat(color[:, None, :, None, :], 4, axis=1), 2, axis=3)
    col = col.reshape(rows * 4, cols * 2, 3)
    img = np.where(mask[..., None], col, 0).astype(np.uint8)

    if dot > 1:
        img = np.repeat(np.repeat(img, dot, axis=0), dot, axis=1)
    return Image.fromarray(img)


def main():
    ap = argparse.ArgumentParser(description="Construye los fotogramas web de la flor (braille).")
    ap.add_argument("videos", nargs="+", help="Uno o varios videos de flores")
    ap.add_argument("--out", default=os.path.join(HERE, "assets"), help="Carpeta de salida")
    ap.add_argument("--cols", type=int, default=100, help="Columnas de celdas braille")
    ap.add_argument("--fps", type=float, default=25, help="Fotogramas por segundo de la animación")
    ap.add_argument("--dot", type=int, default=2, help="Píxeles por punto braille (1 = muy ligero, 2 = nítido)")
    ap.add_argument("--braille-sharpen", type=float, default=1.0, help="Enfoque de los puntos (como en la terminal)")
    ap.add_argument("--bounce", action="store_true", help="Añade la ida y la vuelta para que el bucle no se note")
    ap.add_argument("--max-seconds", type=float, default=None, help="Recorta cada video a estos segundos")
    ap.add_argument("--ramp", default="classic", help="Rampa de caracteres (solo afecta al braille-sharpen)")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)

    # geometría a partir del primer video
    cap = cv2.VideoCapture(args.videos[0])
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 16
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 9
    cap.release()
    cols = args.cols
    rows = max(int(round(cols * (h / w) * 0.5)), 3)
    print(f"Rejilla: {cols} x {rows} celdas braille -> {cols*2}x{rows*4} puntos -> {cols*2*args.dot}x{rows*4*args.dot} px por fotograma")

    renderer = Renderer("braille", args.ramp, "truecolor", braille_sharpen=args.braille_sharpen)

    # --- renderizar todos los fotogramas ---
    imagenes = []
    for path in args.videos:
        frames = leer_fotogramas(path, cols, rows, args.fps, args.max_seconds)
        print(f"  {os.path.basename(path)}: {len(frames)} fotogramas")
        for bgr in frames:
            chars, color, _ = renderer.cells(bgr)
            imagenes.append(fotograma_a_imagen(chars, color, args.dot))

    if args.bounce:
        imagenes = imagenes + imagenes[-2:0:-1]   # ida y vuelta, sin repetir los extremos

    n = len(imagenes)
    tile_w, tile_h = imagenes[0].size
    per_row = max(1, min(n, 4096 // tile_w))
    rows_sheet = (n + per_row - 1) // per_row
    sheet = Image.new("RGB", (per_row * tile_w, rows_sheet * tile_h), (0, 0, 0))
    for i, im in enumerate(imagenes):
        sheet.paste(im, ((i % per_row) * tile_w, (i // per_row) * tile_h))

    png_path = os.path.join(args.out, "flores.png")
    sheet.save(png_path, optimize=True)

    meta = {
        "file": "assets/flores.png",
        "frames": n,
        "fps": args.fps,
        "tileW": tile_w,
        "tileH": tile_h,
        "perRow": per_row,
        "cols": cols,
        "rows": rows,
        "dot": args.dot,
    }
    js_path = os.path.join(args.out, "flores.js")
    with open(js_path, "w", encoding="utf-8") as fh:
        fh.write("// Generado por build_web.py — no editar a mano\n")
        fh.write("window.FLORES = " + json.dumps(meta, ensure_ascii=False) + ";\n")

    mb = os.path.getsize(png_path) / 1e6
    print(f"\nOK  {n} fotogramas · spritesheet {sheet.size[0]}x{sheet.size[1]} px · {mb:.2f} MB")
    print(f"    {png_path}")
    print(f"    {js_path}")
    print(f"    memoria al decodificar en el móvil: {sheet.size[0]*sheet.size[1]*4/1e6:.0f} MB aprox.")
    if mb > 3:
        print("    [aviso] Pesa bastante: baja --cols, usa --dot 1 o menos fotogramas (--max-seconds).")


if __name__ == "__main__":
    main()
