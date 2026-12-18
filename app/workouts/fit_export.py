"""Structured workout in the FIT "workout" format (file read by Garmin watches).

Copied onto the watch (GARMIN/NewFiles folder via USB), the file appears under "Workouts"
with its steps: warm-up, repetitions, recoveries, cool-down, target paces
(speed range), or a heart-rate zone for trail climbs and hikes, which have no pace. Minimal encoder written by hand (FIT profile: file_id, workout,
workout_step messages), without dependency; read back by fitparse in the tests.

Input: rendered blocks of a workout (app.workouts.render.render_block: distance or duration,
repetitions, sets, recovery, min / max pace), as stored in the plan (`fit`).
"""

import struct
import time

FIT_EPOCH_OFFSET = 631065600  # 1989-12-31T00:00:00Z en temps Unix
MAX_STEPS = 50  # limite courante des montres Garmin

# FIT profile enumerations
SPORT_RUNNING = 1
DUR_TIME, DUR_DISTANCE, DUR_OPEN, DUR_REPEAT = 0, 1, 5, 6
TARGET_SPEED, TARGET_HEART_RATE, TARGET_OPEN = 0, 1, 2
INT_ACTIVE, INT_REST, INT_WARMUP, INT_COOLDOWN, INT_RECOVERY = 0, 1, 2, 3, 4

# Trail efforts (V2-3.5): heart-rate zone of the watch (target_value 1-5, no custom range) for climbs and hikes;
# stairs and descents run by feel (open target); the step name carries the effort hint
HR_ZONES = {"uphill_z3": 3, "uphill_z4": 4, "power_hike": 2}
STEP_HINTS = {"uphill_z3": "Z3", "uphill_z4": "Z4-5", "power_hike": "Z2-3", "stairs": "RPE 7-8",
              "downhill": "relaxed", "downhill_slow": "slow"}

# FIT base types
ENUM, UINT16, UINT32, STRING, UINT32Z = 0x00, 0x84, 0x86, 0x07, 0x8C

# Fields of a rendered block useful for the export (kept in the plan under `fit`)
FIT_BLOCK_KEYS = ("label", "sets", "reps", "distance_m", "duration_s", "intensity", "pace_fast_s", "pace_slow_s",
                  "recovery_s", "recovery_m", "recovery_kind", "set_recovery_s")


def fit_blocks(workout: dict) -> list[dict]:
    """Structure of a rendered workout (render_workout) reduced to the watch export fields."""
    return [{k: blk[k] for k in FIT_BLOCK_KEYS if blk.get(k) is not None} for blk in workout.get("blocks", [])]


NAME_BYTES = 40  # workout name
STEP_NAME_BYTES = 24  # step name

_CRC_TABLE = (0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
              0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400)


def _crc(data: bytes, crc: int = 0) -> int:
    for byte in data:
        for nibble in (byte & 0x0F, byte >> 4):
            tmp = _CRC_TABLE[crc & 0x0F]
            crc = ((crc >> 4) & 0x0FFF) ^ tmp ^ _CRC_TABLE[nibble]
    return crc


def _text(value: str, size: int) -> bytes:
    """UTF-8 string truncated without cutting a character, terminated and padded with zeros."""
    raw = (value or "").encode("utf-8")[: size - 1]
    while raw:
        try:
            raw.decode("utf-8")
            break
        except UnicodeDecodeError:
            raw = raw[:-1]
    return raw.ljust(size, b"\x00")


class _Writer:
    """FIT messages: one definition per local type, then the data."""

    def __init__(self):
        self.data = bytearray()

    def define(self, local: int, global_num: int, fields: list[tuple[int, int, int]]) -> None:
        self.data += struct.pack("<BBBHB", 0x40 | local, 0, 0, global_num, len(fields))
        for num, size, base in fields:
            self.data += struct.pack("<BBB", num, size, base)

    def record(self, local: int, payload: bytes) -> None:
        self.data += struct.pack("<B", local) + payload

    def file(self) -> bytes:
        header = struct.pack("<BBHI4s", 14, 0x20, 2132, len(self.data), b".FIT")
        header += struct.pack("<H", _crc(header))
        body = header + bytes(self.data)
        return body + struct.pack("<H", _crc(body))


def _speed_target(block: dict) -> tuple[int, int, int]:
    """(target type, low speed, high speed) in mm/s, from the min / max pace (s/km)."""
    fast, slow = block.get("pace_fast_s"), block.get("pace_slow_s")
    if not fast or not slow or block.get("intensity") == "recovery":
        return TARGET_OPEN, 0, 0
    return TARGET_SPEED, round(1_000_000 / slow), round(1_000_000 / fast)


def _duration(distance_m: float | None, duration_s: float | None) -> tuple[int, int]:
    if distance_m:
        return DUR_DISTANCE, round(distance_m * 100)  # cm
    if duration_s:
        return DUR_TIME, round(duration_s * 1000)  # ms
    return DUR_OPEN, 0


def _intensity(block: dict) -> int:
    label = block.get("label") or ""
    if label.startswith("Warm-up"):
        return INT_WARMUP
    if label.startswith("Cool-down"):
        return INT_COOLDOWN
    if block.get("intensity") == "recovery":
        return INT_RECOVERY
    return INT_ACTIVE


def _effort_step(block: dict) -> dict:
    dtype, dvalue = _duration(block.get("distance_m"), block.get("duration_s"))
    ttype, low, high = _speed_target(block)
    key, name, zone = block.get("intensity"), block.get("label") or "", 0
    if key in HR_ZONES:
        ttype, zone, low, high = TARGET_HEART_RATE, HR_ZONES[key], 0, 0
    if key in STEP_HINTS:
        name = f"{name} {STEP_HINTS[key]}".strip()
    return {"name": name, "dtype": dtype, "dvalue": dvalue, "ttype": ttype, "zone": zone,
            "low": low, "high": high, "intensity": _intensity(block)}


def _recovery_step(seconds: float | None, meters: float | None, kind: str | None = None) -> dict:
    dtype, dvalue = _duration(meters, seconds)
    return {"name": "Recovery", "dtype": dtype, "dvalue": dvalue, "ttype": TARGET_OPEN, "low": 0, "high": 0,
            "intensity": INT_REST if kind == "static" else INT_RECOVERY}


def _repeat(back_to: int, count: int) -> dict:
    return {"repeat": True, "dtype": DUR_REPEAT, "dvalue": back_to, "count": count}


def _block_key(block: dict) -> tuple:
    return tuple(block.get(k) for k in ("label", "distance_m", "duration_s", "intensity", "pace_fast_s", "pace_slow_s"))


def _single(block: dict) -> bool:
    return (block.get("reps") or 1) == 1 and (block.get("sets") or 1) == 1


def build_steps(blocks: list[dict]) -> list[dict]:
    """FIT steps of a workout: a repeated block becomes effort + recovery + "repeat N times";
    a sequence of simple blocks that repeats (alternations, 1'30 / 1'30…) is grouped the same way."""
    steps: list[dict] = []
    i = 0
    while i < len(blocks):
        block = blocks[i]
        reps, sets = block.get("reps") or 1, block.get("sets") or 1
        if not _single(block):
            if reps == 1:  # sets without repetitions: the sets become the repetitions
                reps, sets = sets, 1
            for s in range(sets):
                start = len(steps)
                steps.append(_effort_step(block))
                if block.get("recovery_s") or block.get("recovery_m"):
                    steps.append(_recovery_step(block.get("recovery_s"), block.get("recovery_m"), block.get("recovery_kind")))
                steps.append(_repeat(start, reps))
                if s < sets - 1 and block.get("set_recovery_s"):
                    steps.append(_recovery_step(block["set_recovery_s"], None))
            i += 1
            continue
        # repeated sequence of simple blocks (period 1 to 4)
        best = (1, 1)
        for p in range(1, 5):
            pattern = blocks[i:i + p]
            if len(pattern) < p or not all(_single(b) for b in pattern):
                break
            keys = [_block_key(b) for b in pattern]
            k = 1
            while [_block_key(b) for b in blocks[i + k * p:i + (k + 1) * p]] == keys:
                k += 1
            if k > 1 and p * k > best[0] * best[1]:
                best = (p, k)
        p, k = best
        if k > 1:
            start = len(steps)
            steps.extend(_effort_step(b) for b in blocks[i:i + p])
            steps.append(_repeat(start, k))
            i += p * k
        else:
            steps.append(_effort_step(block))
            i += 1
    return steps


def workout_fit(name: str, blocks: list[dict], created: float | None = None) -> bytes | None:
    """FIT file of a running workout; None without a block or beyond MAX_STEPS steps."""
    steps = build_steps(blocks or [])
    if not steps or len(steps) > MAX_STEPS:
        return None
    w = _Writer()
    created = int((created or time.time()) - FIT_EPOCH_OFFSET)
    # file_id: "workout" type file (5), "development" manufacturer (255)
    w.define(0, 0, [(0, 1, ENUM), (1, 2, UINT16), (2, 2, UINT16), (3, 4, UINT32Z), (4, 4, UINT32)])
    w.record(0, struct.pack("<BHHII", 5, 255, 0, created & 0xFFFFFFFF or 1, created & 0xFFFFFFFF))
    # workout: sport, number of steps, name
    w.define(1, 26, [(4, 1, ENUM), (6, 2, UINT16), (8, NAME_BYTES, STRING)])
    w.record(1, struct.pack("<BH", SPORT_RUNNING, len(steps)) + _text(name, NAME_BYTES))
    # workout_step: index, name, duration, target, intensity
    w.define(2, 27, [(254, 2, UINT16), (0, STEP_NAME_BYTES, STRING), (1, 1, ENUM), (2, 4, UINT32), (3, 1, ENUM),
                     (4, 4, UINT32), (5, 4, UINT32), (6, 4, UINT32), (7, 1, ENUM)])
    for index, st in enumerate(steps):
        if st.get("repeat"):
            payload = struct.pack("<H", index) + _text("", STEP_NAME_BYTES) + struct.pack(
                "<BIBIIIB", DUR_REPEAT, st["dvalue"], TARGET_OPEN, st["count"], 0, 0, INT_ACTIVE)
        else:
            payload = struct.pack("<H", index) + _text(st["name"], STEP_NAME_BYTES) + struct.pack(
                "<BIBIIIB", st["dtype"], st["dvalue"], st["ttype"], st.get("zone", 0), st["low"], st["high"],
                st["intensity"])
        w.record(2, payload)
    return w.file()
