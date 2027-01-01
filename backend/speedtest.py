"""Internet speed test against public test servers.

Cloudflare is used first. It limits how much test data one connection may
download per hour, so downloads fall back to Hetzner's test file when it refuses.
"""
import http.client
import logging
import statistics
import threading
import time

log = logging.getLogger("uvicorn.error")

HOST = "speed.cloudflare.com"
BACKUP_HOST = "sin-speed.hetzner.com"  # Singapore
BACKUP_PATH = "/100MB.bin"
BACKUP_STREAMS = 2  # the most it allows per visitor
HEADERS = {"User-Agent": "Mozilla/5.0 laptop-monitor"}
STREAMS = 4
WARMUP_SECONDS = 1.5  # skipped, so TCP ramp-up does not drag the result down
MEASURE_SECONDS = 3
REQUEST_BYTES = 50_000_000
CHUNK = 64 * 1024


def _latency_ms() -> float:
    conn = http.client.HTTPSConnection(HOST, timeout=10)
    try:
        times = []
        for _ in range(7):
            start = time.perf_counter()
            conn.request("GET", "/__down?bytes=0", headers=HEADERS)
            response = conn.getresponse()
            response.read()
            _check(response)
            times.append((time.perf_counter() - start) * 1000)
        return statistics.median(times[1:])  # the first includes the handshake
    finally:
        conn.close()


class RateLimited(OSError):
    def __init__(self, host: str, retry_after: int):
        super().__init__(f"{host} is limiting this connection, try again later")
        self.retry_after = retry_after


def _check(response, host=HOST):
    if response.status == 429:
        retry_after = response.getheader("Retry-After") or ""
        raise RateLimited(host, int(retry_after) if retry_after.isdigit() else 600)
    if response.status != 200:
        raise OSError(f"{host} answered HTTP {response.status}")


def _download_from(host, path):
    def worker(count, stop):
        while not stop.is_set():
            conn = http.client.HTTPSConnection(host, timeout=10)
            try:
                conn.request("GET", path, headers=HEADERS)
                response = conn.getresponse()
                _check(response, host)
                while not stop.is_set() and (chunk := response.read(CHUNK)):
                    count(len(chunk))
            finally:
                conn.close()
    return worker


def _upload(count, stop):
    conn = http.client.HTTPSConnection(HOST, timeout=10)
    payload = bytes(CHUNK)
    chunks = REQUEST_BYTES // CHUNK
    try:
        while not stop.is_set():
            conn.putrequest("POST", "/__up")
            for key, value in HEADERS.items():
                conn.putheader(key, value)
            conn.putheader("Content-Type", "application/octet-stream")
            conn.putheader("Content-Length", str(chunks * CHUNK))
            conn.endheaders()
            for _ in range(chunks):
                conn.send(payload)
                count(CHUNK)
                if stop.is_set():
                    return
            response = conn.getresponse()
            response.read()
            _check(response)
    finally:
        conn.close()


def _measure_mbps(worker, streams=STREAMS) -> float:
    stop = threading.Event()
    failed = threading.Event()
    lock = threading.Lock()
    total = 0
    errors = []

    def count(size):
        nonlocal total
        with lock:
            total += size

    def run():
        try:
            worker(count, stop)
        except (OSError, http.client.HTTPException) as exc:
            errors.append(exc)
            failed.set()

    threads = [threading.Thread(target=run, daemon=True) for _ in range(streams)]
    for thread in threads:
        thread.start()
    failed.wait(WARMUP_SECONDS)
    start_total, start = total, time.perf_counter()
    failed.wait(MEASURE_SECONDS)
    transferred, elapsed = total - start_total, time.perf_counter() - start
    stop.set()
    for thread in threads:
        thread.join(timeout=10)
    # A stream that died early would make the connection look slower than it is.
    if errors:
        raise errors[0]
    return transferred * 8 / elapsed / 1e6


_cloudflare_blocked_until = 0.0


def _download_mbps() -> tuple[float, str]:
    """Download speed and the server it was measured against."""
    global _cloudflare_blocked_until
    if time.time() >= _cloudflare_blocked_until:
        try:
            return _measure_mbps(_download_from(HOST, f"/__down?bytes={REQUEST_BYTES}")), "Cloudflare"
        except RateLimited as exc:
            _cloudflare_blocked_until = time.time() + exc.retry_after
    return _measure_mbps(_download_from(BACKUP_HOST, BACKUP_PATH), BACKUP_STREAMS), "Hetzner Singapore"


def run_speed_test() -> dict:
    """Run every part. A part that fails is None and explained in "errors"."""
    result = {"latency_ms": None, "download_mbps": None, "upload_mbps": None,
              "download_server": None, "errors": []}

    def attempt(label, action):
        try:
            return action()
        except RateLimited as exc:
            result["errors"].append(f"{label}: {exc}")
        except (OSError, http.client.HTTPException) as exc:
            # Details go to the log only, not to the page.
            log.warning("%s test failed: %r", label, exc)
            result["errors"].append(f"{label}: could not reach the test server")

    latency = attempt("Latency", _latency_ms)
    download = attempt("Download", _download_mbps)
    upload = attempt("Upload", lambda: _measure_mbps(_upload))
    if latency is None and download is None and upload is None:
        raise OSError("Could not reach the test servers. Check your internet connection")
    if latency is not None:
        result["latency_ms"] = round(latency, 1)
    if download is not None:
        result["download_mbps"], result["download_server"] = round(download[0], 1), download[1]
    if upload is not None:
        result["upload_mbps"] = round(upload, 1)
    result["finished_at"] = time.time()
    return result
