from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter, ImageOps


MAX_ANALYSIS_SIZE = 1600


SEGMENTS = {
    "0": {"a", "b", "c", "d", "e", "f"},
    "1": {"b", "c"},
    "2": {"a", "b", "d", "e", "g"},
    "3": {"a", "b", "c", "d", "g"},
    "4": {"b", "c", "f", "g"},
    "5": {"a", "c", "d", "f", "g"},
    "6": {"a", "c", "d", "e", "f", "g"},
    "7": {"a", "b", "c"},
    "8": {"a", "b", "c", "d", "e", "f", "g"},
    "9": {"a", "b", "c", "d", "f", "g"},
}


SEGMENT_BOXES = {
    "a": (0.25, 0.04, 0.78, 0.20),
    "b": (0.64, 0.12, 0.95, 0.46),
    "c": (0.64, 0.54, 0.95, 0.88),
    "d": (0.24, 0.80, 0.78, 0.97),
    "e": (0.05, 0.54, 0.36, 0.88),
    "f": (0.05, 0.12, 0.36, 0.46),
    "g": (0.23, 0.42, 0.78, 0.60),
}


@dataclass
class DigitGuess:
    value: str
    confidence: float


@dataclass
class NumberGuess:
    value: int | None
    text: str
    confidence: float


def analyze_photo(content: bytes, filename: str, measurement_date: str, content_type: str | None) -> dict[str, Any]:
    image = Image.open(BytesIO(content)).convert("RGB")
    image.thumbnail((MAX_ANALYSIS_SIZE, MAX_ANALYSIS_SIZE), Image.Resampling.LANCZOS)
    screen_box = _detect_screen_box(image)
    screen = image.crop(screen_box)

    time_guess = _read_time(_rel_crop(screen, (0.42, 0.02, 0.86, 0.18)))
    sys_guess = _read_number(_rel_crop(screen, (0.30, 0.16, 0.95, 0.40)), expected_digits=3)
    dia_guess = _read_number(_rel_crop(screen, (0.34, 0.40, 0.95, 0.64)), expected_digits=None)
    pulse_guess = _read_number(_rel_crop(screen, (0.42, 0.62, 0.95, 0.88)), expected_digits=None)
    afib = _flag_present(screen, (0.02, 0.38, 0.24, 0.50), threshold=0.050)
    arrhythmia = _flag_present(screen, (0.02, 0.49, 0.24, 0.61), threshold=0.045)

    warnings = _warnings(time_guess, sys_guess, dia_guess, pulse_guess)
    confidence_values = [
        time_guess.get("confidence", 0.0),
        sys_guess.confidence,
        dia_guess.confidence,
        pulse_guess.confidence,
    ]
    confidence = round(sum(confidence_values) / len(confidence_values), 2)

    time_value = time_guess.get("time") or "00:00"
    return {
        "filename": filename,
        "date": measurement_date,
        "time": time_value,
        "measured_at": f"{measurement_date}T{time_value}",
        "sys": sys_guess.value,
        "dia": dia_guess.value,
        "pulse": pulse_guess.value,
        "afib": afib,
        "arrhythmia": arrhythmia,
        "notes": "Imported from device photo",
        "confidence": confidence,
        "warnings": warnings,
        "image_data": _data_url(content, content_type, filename),
    }


def photo_review_draft(
    content: bytes,
    filename: str,
    measurement_date: str,
    content_type: str | None,
    warning: str,
) -> dict[str, Any]:
    return {
        "filename": filename,
        "date": measurement_date,
        "time": "00:00",
        "measured_at": f"{measurement_date}T00:00",
        "sys": None,
        "dia": None,
        "pulse": None,
        "afib": False,
        "arrhythmia": False,
        "notes": "Imported from device photo",
        "confidence": 0.0,
        "warnings": [warning],
        "image_data": _data_url(content, content_type, filename),
    }


def _data_url(content: bytes, content_type: str | None, filename: str) -> str:
    if not content_type or content_type == "application/octet-stream":
        suffix = Path(filename).suffix.lower()
        content_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }.get(suffix, "image/jpeg")
    return f"data:{content_type};base64,{base64.b64encode(content).decode('ascii')}"


def _detect_screen_box(image: Image.Image) -> tuple[int, int, int, int]:
    width, height = image.size
    probe_width = 320
    scale = probe_width / width
    probe = image.resize((probe_width, max(1, int(height * scale))), Image.Resampling.BILINEAR)
    pixels = probe.convert("RGB").load()
    pw, ph = probe.size
    mask = [[False] * pw for _ in range(ph)]
    for y in range(ph):
        for x in range(pw):
            r, g, b = pixels[x, y]
            gray = (r + g + b) / 3
            saturation = max(r, g, b) - min(r, g, b)
            mask[y][x] = 45 <= gray <= 175 and saturation <= 55

    seen = [[False] * pw for _ in range(ph)]
    best: tuple[int, int, int, int, int] | None = None
    for y in range(ph):
        for x in range(pw):
            if seen[y][x] or not mask[y][x]:
                continue
            area, box = _component(mask, seen, x, y)
            x1, y1, x2, y2 = box
            bw, bh = x2 - x1 + 1, y2 - y1 + 1
            if area < pw * ph * 0.015:
                continue
            aspect = bw / max(1, bh)
            center_x = (x1 + x2) / 2 / pw
            center_y = (y1 + y2) / 2 / ph
            if not (0.45 <= aspect <= 1.15 and 0.20 <= center_x <= 0.80 and 0.20 <= center_y <= 0.72):
                continue
            if best is None or area > best[0]:
                best = (area, x1, y1, x2, y2)

    if best:
        _, x1, y1, x2, y2 = best
        pad_x = int((x2 - x1) * 0.03)
        pad_y = int((y2 - y1) * 0.03)
        return (
            max(0, int((x1 - pad_x) / scale)),
            max(0, int((y1 - pad_y) / scale)),
            min(width, int((x2 + pad_x) / scale)),
            min(height, int((y2 + pad_y) / scale)),
        )

    return (
        int(width * 0.22),
        int(height * 0.25),
        int(width * 0.74),
        int(height * 0.76),
    )


def _component(mask: list[list[bool]], seen: list[list[bool]], start_x: int, start_y: int) -> tuple[int, tuple[int, int, int, int]]:
    h, w = len(mask), len(mask[0])
    queue: deque[tuple[int, int]] = deque([(start_x, start_y)])
    seen[start_y][start_x] = True
    area = 0
    x1 = x2 = start_x
    y1 = y2 = start_y
    while queue:
        x, y = queue.popleft()
        area += 1
        x1, x2 = min(x1, x), max(x2, x)
        y1, y2 = min(y1, y), max(y2, y)
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and mask[ny][nx]:
                seen[ny][nx] = True
                queue.append((nx, ny))
    return area, (x1, y1, x2, y2)


def _rel_crop(image: Image.Image, box: tuple[float, float, float, float]) -> Image.Image:
    w, h = image.size
    x1, y1, x2, y2 = box
    return image.crop((int(w * x1), int(h * y1), int(w * x2), int(h * y2)))


def _read_time(roi: Image.Image) -> dict[str, Any]:
    guess = _read_digits(roi, expected_digits=4)
    if len(guess["text"]) != 4:
        return {"time": None, "confidence": 0.0}
    hour = int(guess["text"][:2])
    minute = int(guess["text"][2:])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return {"time": None, "confidence": guess["confidence"] * 0.4}
    return {"time": f"{hour:02d}:{minute:02d}", "confidence": guess["confidence"]}


def _read_number(roi: Image.Image, expected_digits: int | None) -> NumberGuess:
    guess = _read_digits(roi, expected_digits=expected_digits)
    if not guess["text"]:
        return NumberGuess(None, "", 0.0)
    try:
        return NumberGuess(int(guess["text"]), guess["text"], guess["confidence"])
    except ValueError:
        return NumberGuess(None, guess["text"], 0.0)


def _read_digits(roi: Image.Image, expected_digits: int | None) -> dict[str, Any]:
    mask = _digit_mask(roi)
    groups = _digit_groups(mask)
    if expected_digits and len(groups) != expected_digits:
        groups = _best_groups(groups, expected_digits, mask.size[0])
    if not groups:
        return {"text": "", "confidence": 0.0}

    widths = [x2 - x1 + 1 for x1, _, x2, _ in groups]
    slot_width = max(widths) if widths else 1
    guesses = [_classify_digit(mask.crop(box), slot_width) for box in groups]
    text = "".join(guess.value for guess in guesses)
    confidence = sum(guess.confidence for guess in guesses) / len(guesses)
    return {"text": text, "confidence": round(confidence, 2)}


def _digit_mask(roi: Image.Image) -> Image.Image:
    target_height = 180
    width, height = roi.size
    if height != target_height:
        roi = roi.resize((max(1, int(width * target_height / height)), target_height), Image.Resampling.LANCZOS)
    gray = ImageOps.autocontrast(ImageOps.grayscale(roi))
    threshold = max(35, min(150, _otsu_threshold(gray) - 8))
    mask = gray.point(lambda px: 255 if px < threshold else 0, mode="L")
    return mask.filter(ImageFilter.MaxFilter(3))


def _otsu_threshold(gray: Image.Image) -> int:
    hist = gray.histogram()
    total = sum(hist)
    sum_total = sum(i * count for i, count in enumerate(hist))
    sum_bg = 0.0
    weight_bg = 0
    best_threshold = 100
    best_variance = -1.0
    for threshold, count in enumerate(hist):
        weight_bg += count
        if weight_bg == 0:
            continue
        weight_fg = total - weight_bg
        if weight_fg == 0:
            break
        sum_bg += threshold * count
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_total - sum_bg) / weight_fg
        variance = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2
        if variance > best_variance:
            best_variance = variance
            best_threshold = threshold
    return best_threshold


def _digit_groups(mask: Image.Image) -> list[tuple[int, int, int, int]]:
    w, h = mask.size
    pixels = mask.load()
    counts = [sum(1 for y in range(h) if pixels[x, y] > 0) for x in range(w)]
    min_count = max(3, int(h * 0.035))
    active = [count >= min_count for count in counts]
    groups: list[tuple[int, int]] = []
    start: int | None = None
    for x, is_active in enumerate(active):
        if is_active and start is None:
            start = x
        elif not is_active and start is not None:
            groups.append((start, x - 1))
            start = None
    if start is not None:
        groups.append((start, w - 1))

    merged: list[tuple[int, int]] = []
    max_gap = max(4, int(w * 0.025))
    for group in groups:
        if merged and group[0] - merged[-1][1] <= max_gap:
            merged[-1] = (merged[-1][0], group[1])
        else:
            merged.append(group)

    boxes: list[tuple[int, int, int, int]] = []
    for x1, x2 in merged:
        if x2 - x1 < max(4, int(w * 0.025)):
            continue
        y_values = [y for x in range(x1, x2 + 1) for y in range(h) if pixels[x, y] > 0]
        if not y_values:
            continue
        y1, y2 = min(y_values), max(y_values)
        if y2 - y1 < h * 0.25:
            continue
        boxes.append((x1, y1, x2 + 1, y2 + 1))
    return boxes


def _best_groups(groups: list[tuple[int, int, int, int]], expected: int, width: int) -> list[tuple[int, int, int, int]]:
    if len(groups) > expected:
        ranked = sorted(groups, key=lambda box: (box[2] - box[0]) * (box[3] - box[1]), reverse=True)
        return sorted(ranked[:expected], key=lambda box: box[0])
    if len(groups) < expected:
        slot = width / expected
        return [(int(i * slot), 0, int((i + 1) * slot), 180) for i in range(expected)]
    return groups


def _classify_digit(digit_mask: Image.Image, slot_width: int) -> DigitGuess:
    dw, dh = digit_mask.size
    canvas_width = max(slot_width, dw)
    canvas = Image.new("L", (canvas_width, dh), 0)
    if dw < canvas_width * 0.55:
        left = max(0, canvas_width - dw - int(canvas_width * 0.08))
    else:
        left = max(0, (canvas_width - dw) // 2)
    canvas.paste(digit_mask, (left, 0))
    normalized = canvas.resize((70, 120), Image.Resampling.NEAREST)
    active = _active_segments(normalized)
    best_digit = "?"
    best_score = -1.0
    for digit, segments in SEGMENTS.items():
        score = _segment_score(active, segments)
        if score > best_score:
            best_digit = digit
            best_score = score
    return DigitGuess(best_digit, max(0.0, min(1.0, best_score)))


def _active_segments(mask: Image.Image) -> dict[str, float]:
    w, h = mask.size
    pixels = mask.load()
    active: dict[str, float] = {}
    for name, rel in SEGMENT_BOXES.items():
        x1, y1, x2, y2 = rel
        box = (int(w * x1), int(h * y1), int(w * x2), int(h * y2))
        total = max(1, (box[2] - box[0]) * (box[3] - box[1]))
        dark = sum(1 for x in range(box[0], box[2]) for y in range(box[1], box[3]) if pixels[x, y] > 0)
        active[name] = dark / total
    return active


def _segment_score(active: dict[str, float], expected: set[str]) -> float:
    score = 0.0
    for name, density in active.items():
        is_on = density >= 0.10
        if name in expected:
            score += min(1.0, density / 0.22)
        else:
            score += 1.0 if not is_on else max(0.0, 1.0 - density / 0.18)
    return score / len(active)


def _flag_present(screen: Image.Image, rel_box: tuple[float, float, float, float], threshold: float) -> bool:
    roi = _rel_crop(screen, rel_box)
    gray = ImageOps.autocontrast(ImageOps.grayscale(roi))
    cutoff = max(35, min(120, _otsu_threshold(gray) - 5))
    pixels = list(gray.getdata())
    density = sum(1 for px in pixels if px < cutoff) / max(1, len(pixels))
    return density >= threshold


def _warnings(
    time_guess: dict[str, Any],
    sys_guess: NumberGuess,
    dia_guess: NumberGuess,
    pulse_guess: NumberGuess,
) -> list[str]:
    warnings: list[str] = []
    if not time_guess.get("time"):
        warnings.append("Time was not detected; review the time field.")
    if sys_guess.value is None or not 70 <= sys_guess.value <= 240:
        warnings.append("SYS looks uncertain.")
    if dia_guess.value is None or not 40 <= dia_guess.value <= 140:
        warnings.append("DIA looks uncertain.")
    if pulse_guess.value is None or not 35 <= pulse_guess.value <= 180:
        warnings.append("Pulse looks uncertain.")
    if sys_guess.value and dia_guess.value and dia_guess.value >= sys_guess.value:
        warnings.append("DIA is not lower than SYS.")
    return warnings
