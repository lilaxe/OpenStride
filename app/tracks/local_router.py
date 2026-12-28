"""BRouter running on this computer, over the squares of app.tracks.road_data: same program, data and profiles as brouter.de, so
the same ways, without connection and in a tenth of a second. Started at the first way asked for, stopped after IDLE_S without
any and with the application. It only listens to this computer."""

import contextlib
import math
import os
import socket
import subprocess
import threading
import time

import requests

from app.maps.zones import ZONE_DEG, zone_of
from app.tracks import road_data

IDLE_S = 600
THREADS = 3
START_S = 15
TIMEOUT_S = (2, 90)  # 10 s for 280 km on foot
MARGIN_M, MARGIN = 5_000, 0.1  # around the two ends, plus a share of the distance: a way seldom stays between them
METRES_PER_DEGREE = 111_195

_lock = threading.RLock()
_free = threading.Condition(_lock)  # no way being computed
_asking = 0  # ways being computed
_turn = threading.Semaphore(THREADS)  # those of the router: asked for more, it stops the oldest search
_process: subprocess.Popen | None = None
_port = 0
_job = None  # Windows: ends the router with the application, even killed
_idle: threading.Timer | None = None
_session = requests.Session()
_session.trust_env = False  # never through a proxy


def covers(start: tuple[float, float], end: tuple[float, float], around: bool = True) -> bool:
    """Whether the squares between two positions are on this computer; `around`: with what surrounds them."""
    have = road_data.kept()
    if not have or road_data.java() is None:
        return False
    (south, north), (west, east) = (sorted(v) for v in zip(start, end))
    if around:
        across = math.cos(math.radians((south + north) / 2)) or 1e-6
        metres = math.hypot(north - south, (east - west) * across) * METRES_PER_DEGREE
        lat = (MARGIN_M + MARGIN * metres) / METRES_PER_DEGREE
        south, north, west, east = south - lat, north + lat, west - lat / across, east + lat / across
    exists = road_data.known()
    rows, columns = (range(math.floor(a / ZONE_DEG), math.floor(b / ZONE_DEG) + 1) for a, b in ((south, north), (west, east)))
    needed = {zone_of(y * ZONE_DEG, x * ZONE_DEG) for y in rows for x in columns}
    ends = {zone_of(*start), zone_of(*end)}
    return ends <= have.keys() and all(name in have for name in needed if name in exists)  # not listed: the sea


def ask(query: str) -> requests.Response | None:
    """Answer of the router on this computer to the query of a way; None when it cannot start or stops meanwhile."""
    global _asking
    for last in (False, True):
        try:
            with _lock:
                address = _started()
                _asking += 1
        except OSError:
            return None
        try:
            with _turn:
                return _session.get(f"{address}?{query}", timeout=TIMEOUT_S)
        except requests.ConnectionError:  # it died since the last way: started again, once
            if not last:
                stop()
        except requests.RequestException:
            return None
        finally:
            with _free:
                _asking -= 1
                _free.notify_all()
    return None


@contextlib.contextmanager
def stopped():
    """The router stopped once the ways being computed are drawn, and not started again until the end of the block: its files can
    be replaced."""
    with _free:
        _free.wait_for(lambda: not _asking, timeout=TIMEOUT_S[1])
        stop()
        yield


road_data.released = stopped


def stop() -> None:
    global _process, _idle
    with _lock:
        if _idle:
            _idle.cancel()
        process, _process, _idle = _process, None, None
        if process:
            if process.stdin:
                process.stdin.close()
            if os.name == "nt":
                process.kill()
            process.wait(5)


def _started() -> str:
    """Address of the running router, started if needed. OSError when it cannot."""
    global _process, _port, _idle
    if _idle:
        _idle.cancel()
    _idle = threading.Timer(IDLE_S, stop)
    _idle.daemon = True
    _idle.start()
    address = f"http://127.0.0.1:{_port}/brouter"
    if _process and _process.poll() is None:
        return address
    java = road_data.java()
    if java is None:
        raise OSError("no router")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        _port = s.getsockname()[1]
    folder = road_data.router_dir()
    _process = _run([str(java), "-Xmx256M", "-DmaxRunningTime=85", "-cp", str(folder / "router.jar"), "btools.server.RouteServer",
                     str(road_data.squares_dir()), str(folder / "profiles"), str(folder / "none"),  # "none": no profile sent from outside
                     str(_port), str(THREADS), "127.0.0.1"])
    end = time.monotonic() + START_S
    while time.monotonic() < end and _process.poll() is None:
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", _port), timeout=0.5):
            return f"http://127.0.0.1:{_port}/brouter"
        time.sleep(0.05)
    stop()
    raise OSError("the router did not start")


def _run(command: list[str]) -> subprocess.Popen:
    """The router as a child that never outlives the application, even when that one is killed."""
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name != "nt":  # the shell waits for the end of the pipe, closed with the application
        return subprocess.Popen(["/bin/sh", "-c", '"$@" & router=$!; cat >/dev/null; kill $router', "sh", *command], stdin=subprocess.PIPE, **quiet)
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, **quiet)
    _end_with_us(process)
    return process


def _end_with_us(process: subprocess.Popen) -> None:
    """Puts the process in a job that Windows ends when its last handle closes, that is with this application."""
    global _job
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("sizes", ctypes.c_size_t * 2), ("count", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("classes", wintypes.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    if _job is None:
        _job = kernel.CreateJobObjectW(None, None)
        limits = Limits(flags=0x2000)  # KILL_ON_JOB_CLOSE
        kernel.SetInformationJobObject(_job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    kernel.AssignProcessToJobObject(_job, wintypes.HANDLE(int(process._handle)))
