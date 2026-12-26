"""Genera los vídeos verticales del lote 1 de CocheIA en local (gratis).

- Capturas reales de la web (marketing/video/lote1/capturas).
- Voz con edge-tts (voces neuronales de Microsoft Edge; gratis, sin clave).
- Montaje fotograma a fotograma con Pillow y codificación con ffmpeg (H.264 + AAC).

Uso:
    python marketing/video/generar.py            # los 3 vídeos
    python marketing/video/generar.py v3         # solo uno
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
CAP = ROOT / "lote1" / "capturas"
TTS = ROOT / "lote1" / "tts"
OUT = ROOT.parent / "assets"
W, H, FPS = 1080, 1920, 30
SR = 44100

# Paleta de la marca
DARK = (15, 36, 28)
DARK2 = (24, 54, 43)
CREAM = (246, 242, 231)
LIME = (217, 255, 59)
ORANGE = (255, 181, 46)
RED = (232, 93, 58)
MUTED = (170, 186, 176)

C = {"cream": CREAM, "lime": LIME, "orange": ORANGE, "red": RED, "dark": DARK,
     "white": (255, 255, 255), "muted": MUTED}

FONTS = {
    "black": "C:/Windows/Fonts/seguibl.ttf",
    "bold": "C:/Windows/Fonts/segoeuib.ttf",
    "reg": "C:/Windows/Fonts/segoeui.ttf",
    "mono": "C:/Windows/Fonts/consolab.ttf",
}
_fcache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = (kind, size)
    if key not in _fcache:
        _fcache[key] = ImageFont.truetype(FONTS[kind], size)
    return _fcache[key]


# ----------------------------------------------------------------- utilidades
def ease_out(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        probe = (cur + " " + w).strip()
        if draw.textlength(probe, font=fnt) <= max_w or not cur:
            cur = probe
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


_img_cache: dict[str, Image.Image] = {}


def load_cap(name: str) -> Image.Image:
    if name not in _img_cache:
        _img_cache[name] = Image.open(CAP / name).convert("RGB")
    return _img_cache[name]


def frame_shot(name: str, p: float, z0: float, z1: float, f0, f1) -> Image.Image:
    img = load_cap(name)
    z = z0 + (z1 - z0) * ease_out(p) if z1 != z0 else z0
    cw, ch = W / z, H / z
    cx = (f0[0] + (f1[0] - f0[0]) * p) * img.width
    cy = (f0[1] + (f1[1] - f0[1]) * p) * img.height
    x0 = min(max(cx - cw / 2, 0), img.width - cw)
    y0 = min(max(cy - ch / 2, 0), img.height - ch)
    crop = img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
    return crop.resize((W, H), Image.LANCZOS)


def frame_panel(name: str, p: float, top: int = 330, bottom: int = 1480) -> Image.Image:
    img = load_cap(name)
    # Fondo: la misma captura ampliada, desenfocada y oscurecida.
    bw = 360
    bh = int(bw * H / W)
    bg = img.resize((bw, bh)).resize((W, H)).filter(ImageFilter.GaussianBlur(26))
    bg = Image.eval(bg, lambda v: int(v * 0.34))
    canvas = bg.convert("RGBA")
    max_w = W - 120
    max_h = bottom - top
    scale = min(max_w / img.width, max_h / img.height)
    scale *= 0.97 + 0.05 * ease_out(p)
    tw, th = int(img.width * scale), int(img.height * scale)
    pane = img.resize((tw, th), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tw - 1, th - 1), radius=34, fill=255)
    x = (W - tw) // 2
    y = top + (max_h - th) // 2
    canvas.paste(pane, (x, y), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle((x - 3, y - 3, x + tw + 3, y + th + 3), radius=36,
                        outline=CREAM + (120,), width=3)
    return canvas.convert("RGB")


def frame_card(bg: str = "lime") -> Image.Image:
    col = LIME if bg == "lime" else (DARK2 if bg == "dark" else CREAM)
    return Image.new("RGB", (W, H), col)


# --------------------------------------------------------------- superposiciones
def draw_overlay(base: Image.Image, ov: dict, p: float) -> None:
    if p <= 0:
        return
    alpha = int(255 * ease_out(p))
    dy = int((1 - ease_out(p)) * 42)
    items = ov["items"]
    x = ov.get("x", 60)
    max_w = ov.get("w", 900)
    pad_x, pad_y = ov.get("pad_x", 30), ov.get("pad_y", 24)

    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    laid = []
    total = 0
    for it in items:
        fnt = font(it.get("font", "bold"), it["size"])
        for ln in wrap(probe, it["text"], fnt, max_w - 2 * pad_x):
            asc, desc = fnt.getmetrics()
            lh = it.get("lh", int(it["size"] * 1.12))
            laid.append((ln, fnt, it.get("color", "cream"), total, lh))
            total += lh
        total += it.get("gap", 0)

    bg = ov.get("bg", "dark")
    box_w = 0
    for ln, fnt, _c, _y, _lh in laid:
        box_w = max(box_w, int(probe.textlength(ln, font=fnt)))
    box_w += 2 * pad_x
    box_h = total + 2 * pad_y
    bx = x
    by = ov["y"] + dy

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    if bg == "dark":
        fill = DARK + (236,)
    elif bg == "lime":
        fill = LIME + (244,)
    elif bg == "orange":
        fill = ORANGE + (244,)
    elif bg == "cream":
        fill = CREAM + (244,)
    else:
        fill = None
    if fill:
        ld.rounded_rectangle((bx, by, bx + box_w, by + box_h), radius=28, fill=fill)
    for ln, fnt, colname, oy, lh in laid:
        col = C[colname] if isinstance(colname, str) else colname
        if bg == "lime":
            col = C["dark"]
        ld.text((bx + pad_x, by + pad_y + oy), ln, font=fnt, fill=col + (255,))
    if alpha < 255:
        a = layer.getchannel("A").point(lambda v: int(v * alpha / 255))
        layer.putalpha(a)
    base.paste(layer, (0, 0), layer)


def draw_chrome(base: Image.Image, progress: float, meta: str, dark: bool = False) -> None:
    d = ImageDraw.Draw(base, "RGBA")
    mf = font("mono", 27)
    mw = d.textlength(meta, font=mf)
    bar = LIME if dark else DARK
    d.rectangle((0, 0, W, 160), fill=bar)
    fg = DARK if dark else LIME
    d.text((56, 58), "CocheIA", font=font("black", 46), fill=fg)
    d.text((W - 56 - mw, 68), meta, font=mf,
           fill=(DARK + (215,)) if dark else (CREAM + (235,)))
    d.rectangle((0, 152, W, 160), fill=(DARK + (45,)) if dark else (CREAM + (45,)))
    d.rectangle((0, 152, int(W * progress), 160), fill=DARK if dark else LIME)


# ------------------------------------------------------------------------- audio
def tts(text: str, rate: str = "+6%", pitch: str = "-2Hz", voice: str = "es-ES-AlvaroNeural") -> Path:
    TTS.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{voice}|{rate}|{pitch}|{text}".encode("utf-8")).hexdigest()[:16]
    mp3 = TTS / f"{key}.mp3"
    if mp3.exists() and mp3.stat().st_size > 1000:
        return mp3

    async def go():
        import edge_tts
        com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        await com.save(str(mp3))

    for attempt in range(3):
        try:
            asyncio.run(go())
            if mp3.exists() and mp3.stat().st_size > 1000:
                return mp3
        except Exception as exc:  # noqa: BLE001
            print("  tts reintento:", exc, flush=True)
    raise RuntimeError("TTS falló: " + text[:60])


def decode(mp3: Path) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR),
         "-f", "f32le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.float32).copy()
    # recorta silencio inicial y final
    thr = 0.006
    nz = np.where(np.abs(a) > thr)[0]
    if len(nz):
        a = a[max(0, nz[0] - int(0.02 * SR)): min(len(a), nz[-1] + int(0.05 * SR))]
    peak = float(np.max(np.abs(a))) or 1.0
    return (a / peak * 0.89).astype(np.float32)


def tick() -> np.ndarray:
    t = np.arange(int(0.045 * SR)) / SR
    env = np.exp(-t * 95)
    return (np.sin(2 * np.pi * 1250 * t) * 0.55 + np.sin(2 * np.pi * 640 * t) * 0.45) * env * 0.16


def build_audio(timeline: list[tuple[float, dict]]) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """timeline: lista (inicio_global, linea_dict). Devuelve mezcla y tiempos."""
    total = timeline[-1][0] + timeline[-1][1]["dur"] + 0.6 if timeline else 1.0
    mix = np.zeros(int((total + 0.5) * SR), dtype=np.float32)
    for start, line in timeline:
        s = int(start * SR)
        a = line["wave"]
        end = min(len(mix), s + len(a))
        mix[s:end] += a[: end - s]
    return mix, []


# ------------------------------------------------------------------------ render
def build_scene(scene: dict, dur: float, lines_pos: list[tuple[dict, float]]) -> list[np.ndarray]:
    n = max(1, int(round(dur * FPS)))
    out = []
    for i in range(n):
        t = i / FPS
        p = t / dur if dur else 0
        kind = scene.get("kind", "shot")
        if kind == "shot":
            base = frame_shot(scene["img"], p, scene.get("z0", 1.0), scene.get("z1", 1.08),
                              scene.get("f0", (0.5, 0.5)), scene.get("f1", (0.5, 0.5)))
        elif kind == "panel":
            base = frame_panel(scene["img"], p, scene.get("top", 330), scene.get("bottom", 1440))
        else:
            base = frame_card(scene.get("bg", "lime"))
        for ov in scene.get("overlays", []):
            if ov.get("line") is not None:
                start_t = scene["_line_t_local"].get(ov["line"], 0.0)
            else:
                start_t = ov.get("t", 0.0)
            draw_overlay(base, ov, (t - start_t) / 0.26)
        dark_meta = scene.get("meta_dark") or (kind == "card" and scene.get("bg") == "lime")
        draw_chrome(base, scene["_progress0"] + (i / max(1, n)) * scene["_progress_span"],
                    scene.get("meta", "26 dic 2026 · precio oficial"), dark=bool(dark_meta))
        out.append(np.asarray(base, dtype=np.uint8))
    return out


def make_video(vid: str, spec: dict) -> Path:
    print(f"· {vid}: {spec['titulo']}", flush=True)
    # 1) generar voces y medir
    scenes = spec["scenes"]
    timeline: list[tuple[float, dict]] = []
    for sc in scenes:
        t = 0.0
        sc["_line_t_local"] = {}
        for idx, ln in enumerate(sc.get("voice", [])):
            mp3 = tts(ln["text"], ln.get("rate", "+6%"), ln.get("pitch", "-2Hz"))
            wave_ = decode(mp3)
            dur = len(wave_) / SR
            sc["_line_t_local"][idx] = t
            t += dur + ln.get("gap", 0.16)
        sc["_dur_voice"] = t
    # 2) duraciones y tiempos globales
    g = 0.0
    for sc in scenes:
        dur = max(sc.get("min_dur", 0.0), sc["_dur_voice"] + sc.get("tail", 0.28))
        sc["_dur"] = dur
        sc["_start"] = g
        sc["_progress0"] = g
        g += dur
    total = g
    for sc in scenes:
        sc["_progress_span"] = sc["_dur"] / total
    # 3) mezcla de audio
    mix = np.zeros(int((total + 0.4) * SR), dtype=np.float32)
    for sc in scenes:
        t_local = 0.0
        for idx, ln in enumerate(sc.get("voice", [])):
            mp3 = TTS / (hashlib.sha1(f"{'es-ES-AlvaroNeural'}|{ln.get('rate','+6%')}|{ln.get('pitch','-2Hz')}|{ln['text']}".encode("utf-8")).hexdigest()[:16] + ".mp3")
            a = decode(mp3)
            s = int((sc["_start"] + t_local) * SR)
            end = min(len(mix), s + len(a))
            mix[s:end] += a[: end - s]
            t_local += len(a) / SR + ln.get("gap", 0.16)
    tk = tick()
    for sc in scenes:
        s = int(sc["_start"] * SR)
        end = min(len(mix), s + len(tk))
        mix[s:end] += tk[: end - s]
    mix = np.clip(mix / max(1.0, float(np.max(np.abs(mix))) / 0.95), -1, 1)
    # 4) wav
    work = ROOT / "lote1"
    work.mkdir(parents=True, exist_ok=True)
    wav = work / f"{vid}.wav"
    with wave.open(str(wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((mix * 32767).astype(np.int16).tobytes())
    # 5) vídeo
    OUT.mkdir(parents=True, exist_ok=True)
    mp4 = OUT / f"{vid}-{spec['slug']}.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav),
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart",
           "-shortest", str(mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for sc in scenes:
        for arr in build_scene(sc, sc["_dur"], []):
            proc.stdin.write(arr.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError("ffmpeg falló")
    print(f"  ok {mp4.name} · {total:.1f} s", flush=True)
    return mp4


# -------------------------------------------------------------------- guiones
from guiones import VIDS  # noqa: E402


def main() -> int:
    want = sys.argv[1:] or list(VIDS)
    intro = None  # sin vídeo de prueba
    for key in want:
        if key not in VIDS:
            print("desconocido:", key)
            return 2
        make_video(key, VIDS[key])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
