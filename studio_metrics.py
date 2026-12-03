"""Small, read-only host counters for the local studio dashboard."""
import ctypes
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path


def mac_cpu():
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    ticks = (ctypes.c_uint32 * 4)()
    count = ctypes.c_uint32(4)
    if lib.host_statistics(lib.mach_host_self(), 3, ticks, ctypes.byref(count)) == 0:
        return sum(ticks), ticks[2]


def host_counters():
    cpu = network = None
    try:
        if platform.system() == "Darwin":
            cpu = mac_cpu()
            result = subprocess.run(["/usr/sbin/netstat", "-ibn"], capture_output=True,
                                    text=True, timeout=2, check=True)
            rows = [line.split() for line in result.stdout.splitlines()]
            rx, tx = rows[0].index("Ibytes"), rows[0].index("Obytes")
            links = [r for r in rows[1:] if len(r) > tx and r[0].startswith("en")
                     and r[2].startswith("<Link") and r[rx].isdigit() and r[tx].isdigit()]
            if links:
                network = [sum(int(r[i]) for r in links) for i in (rx, tx)]
        elif platform.system() == "Linux":
            ticks = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
            cpu = sum(ticks), sum(ticks[3:5])
            links = [r.split(":")[1].split() for r in Path("/proc/net/dev").read_text().splitlines()[2:]
                     if r.split(":")[0].strip() != "lo"]
            network = [sum(int(r[i]) for r in links) for i in (0, 8)]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass
    return {"time": time.monotonic(), "cpu": cpu, "network": network}


def models_root():
    return Path(os.getenv("OLLAMA_MODELS") or Path.home() / ".ollama/models")


def manifest_inventory():
    manifests = models_root() / "manifests"
    if not manifests.is_dir():
        return None
    models = []
    for path in sorted(manifests.glob("*/*/*/*")):
        registry, namespace, model, tag = path.relative_to(manifests).parts
        try:
            manifest = json.loads(path.read_text())
            size = sum(layer["size"] for layer in [manifest["config"], *manifest["layers"]])
        except (OSError, KeyError, TypeError, ValueError):
            continue
        prefix = "" if registry == "registry.ollama.ai" else registry + "/"
        if namespace != "library":
            prefix += namespace + "/"
        models.append({"name": f"{prefix}{model}:{tag}", "size": size})
    return models


def model_storage():
    root = models_root()
    try:
        blobs = root / "blobs"
        return sum(p.stat().st_size for p in blobs.iterdir() if p.is_file())
    except OSError:
        return None


def storage_metrics():
    return {"model_bytes": model_storage(), "disk_free": shutil.disk_usage(Path.home()).free}
