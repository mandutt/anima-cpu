#!/usr/bin/env python3
"""Benchmark sd-cli (anima-cpu) on Muse VM: wall time, memory, steal, pixel hash.

Standard library only. Runs conditions alternately, one at a time.

Usage:
  python3 tools/bench_muse.py --anima-home ~/anima --trials 3 --rest 8 \
      --conditions 512_t2i,512_snapref_cold,512_snapref_warm,832_fast_noface,832_fast_face,832_fast_full_noface,832_fast_full_face \
      --ref refs/reference.png --json bench.json --md bench.md
"""
import argparse, hashlib, json, os, platform, resource, statistics, struct
import subprocess, sys, time, zlib

PROMPT = "1girl, solo, upper body, smiling, looking at viewer, indoors"
PROMPT_FULL = "1girl, solo, full body, standing, smiling, looking at viewer, indoors"

def read(path):
    try:
        with open(path) as f: return f.read()
    except OSError:
        return None

def cpu_stat():
    line = (read("/proc/stat") or "").splitlines()[0].split()[1:]
    vals = list(map(int, line))
    return {"total": sum(vals), "steal": vals[7] if len(vals) > 7 else 0}

def loadavg():
    s = read("/proc/loadavg")
    return list(map(float, s.split()[:3])) if s else None

def cgroup():
    out = {}
    for p in ("/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cpu.stat"):
        v = read(p)
        out[os.path.basename(p)] = v.strip() if v else None
    return out

def pressure():
    return (read("/proc/pressure/memory") or "N/A").strip()

def proc_mem(pid):
    d = {}
    for line in (read(f"/proc/{pid}/status") or "").splitlines():
        k, _, v = line.partition(":")
        if k in ("VmHWM", "RssAnon", "RssFile"):
            d[k] = int(v.split()[0])  # kB
    return d

def png_pixel_sha256(path):
    """SHA256 of raw pixel data (IDAT decompressed, filters kept), metadata excluded."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat = 8, b""
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos+4])[0]
        typ = data[pos+4:pos+8]
        if typ == b"IDAT":
            idat += data[pos+8:pos+8+ln]
        pos += 12 + ln
    return hashlib.sha256(zlib.decompress(idat)).hexdigest()

def sha8(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:8]

def env_info(anima):
    ver = subprocess.run([f"{anima}/bin-lowmem/sd-cli", "--version"],
                         capture_output=True, text=True).stdout.strip()
    cpu = next((l.split(":",1)[1].strip() for l in (read("/proc/cpuinfo") or "").splitlines()
                if l.startswith("model name")), "unknown")
    models = {}
    for name in ("anima-q4.gguf", "qwen3-q4.gguf", "vae.safetensors", "taew.safetensors", "snapref_v3.safetensors", "steppe-wan21.safetensors"):
        p = os.path.join(anima, name)
        if os.path.exists(p):
            models[name] = {"size": os.path.getsize(p), "sha256_8": sha8(p)}
    return {"os": platform.platform(), "kernel": platform.release(), "cpu": cpu,
            "sd_cli_version": ver, "models": models}

def mem_available_mb():
    for line in (read("/proc/meminfo") or "").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    return None

def run_once(anima, cond, ref, out_png, seed=42):
    base = [f"{anima}/bin-lowmem/sd-cli", "--diffusion-model", "anima-q4.gguf",
            "--llm", "qwen3-q4.gguf", "--vae", "vae.safetensors",
            "--taesd", "taew.safetensors", "--lora-model-dir", "loras",
            "--mmap", "--attn-type", "flash", "-p", PROMPT,
            "--steps", "4", "--cfg-scale", "1", "--sampling-method", "euler",
            "--scheduler", "beta", "-t", "2", "-s", str(seed), "-o", out_png]
    env = dict(os.environ)
    cold_dir = None
    if cond == "512_t2i":
        cmd = base + ["-W", "512", "-H", "512"]
    elif cond in ("512_snapref", "512_snapref_warm"):
        env["SD_SNAPREF_CACHE"] = "refs/cache"
        cmd = base + ["-W", "512", "-H", "512", "-r", ref,
                      "--snapref", "snapref_v3.safetensors"]
    elif cond == "512_snapref_cold":
        import shutil, tempfile
        cold_dir = tempfile.mkdtemp(prefix="snapref_cold_", dir=os.path.join(anima, "refs"))
        env["SD_SNAPREF_CACHE"] = os.path.relpath(cold_dir, anima)
        cmd = base + ["-W", "512", "-H", "512", "-r", ref,
                      "--snapref", "snapref_v3.safetensors"]
    elif cond == "832_fast_noface":
        cmd = base + ["-W", "832", "-H", "1216", "--fast", "--no-face-fix"]
    elif cond == "832_fast_face":
        cmd = base + ["-W", "832", "-H", "1216", "--fast"]
    elif cond in ("832_fast_full_noface", "832_fast_full_face"):
        cmd = [c if c != PROMPT else PROMPT_FULL for c in base] + ["-W", "832", "-H", "1216", "--fast"]
        if cond.endswith("noface"):
            cmd += ["--no-face-fix"]
    else:
        raise ValueError(cond)

    before_cpu, before_load = cpu_stat(), loadavg()
    avail = mem_available_mb()
    if avail is not None and avail < 700:
        return {"condition": cond, "skipped": f"MemAvailable {avail}MB < 700MB"}

    ru_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=anima, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    peak = {}
    while proc.poll() is None:
        for k, v in proc_mem(proc.pid).items():
            peak[k] = max(peak.get(k, 0), v)
        time.sleep(0.2)
    wall = time.monotonic() - t0
    out = proc.stdout.read()
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    if cold_dir:
        shutil.rmtree(cold_dir, ignore_errors=True)
    after_cpu = cpu_stat()
    dt = after_cpu["total"] - before_cpu["total"]
    steal_pct = 100.0 * (after_cpu["steal"] - before_cpu["steal"]) / dt if dt else None
    png = os.path.join(anima, out_png)
    return {
        "condition": cond, "seed": seed, "wall_s": round(wall, 2),
        "returncode": proc.returncode,
        "mem_peak_kb": peak,
        "ru_majflt": ru.ru_majflt - ru_before.ru_majflt,
        "steal_pct": round(steal_pct, 2) if steal_pct is not None else None,
        "loadavg_before": before_load, "loadavg_after": loadavg(),
        "mem_available_mb_before": avail,
        "pixel_sha256": png_pixel_sha256(png) if os.path.exists(png) else None,
        "last_line": out.strip().splitlines()[-1] if out.strip() else "",
        "face_log_lines": [l for l in out.splitlines() if "face" in l.lower()][-3:],
        "flags": cmd[1:],
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anima-home", default=os.path.expanduser("~/anima"))
    ap.add_argument("--conditions", default="512_t2i,512_snapref,832_fast_noface,832_fast_face")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--rest", type=float, default=8)
    ap.add_argument("--ref", default="refs/reference.png")
    ap.add_argument("--json", default="bench.json")
    ap.add_argument("--md", default="bench.md")
    a = ap.parse_args()
    anima = os.path.expanduser(a.anima_home)
    conds = a.conditions.split(",")
    os.makedirs(os.path.join(anima, "outputs"), exist_ok=True)
    os.makedirs(os.path.join(anima, "refs/cache"), exist_ok=True)

    results = []
    for trial in range(a.trials):
        for cond in conds:
            out = f"outputs/bench_{cond}_{trial}.png"
            print(f"[{trial+1}/{a.trials}] {cond} ...", flush=True)
            r = run_once(anima, cond, a.ref, out)
            r["trial"] = trial
            results.append(r)
            print("  ", r.get("wall_s", r.get("skipped")), "s", flush=True)
            if a.rest:
                time.sleep(a.rest)

    doc = {"env": env_info(anima), "cgroup": cgroup(), "pressure_memory": pressure(),
           "prompt": PROMPT, "prompt_full": PROMPT_FULL, "results": results}
    with open(a.json, "w") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)

    lines = ["| condition | n | wall median (s) | min | max | VmHWM peak (max, MiB) | RssAnon (max, MiB) | RssFile (max, MiB) | majflt (max) | steal% (median) |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for cond in conds:
        rs = [r for r in results if r["condition"] == cond and "wall_s" in r]
        if not rs:
            lines.append(f"| {cond} | 0 | - | - | - | - | - | - | - | - |")
            continue
        walls = [r["wall_s"] for r in rs]
        def mib(key):
            vals = [r["mem_peak_kb"].get(key, 0) for r in rs]
            return f"{max(vals)/1024:.0f}" if vals else "-"
        lines.append(
            f"| {cond} | {len(rs)} | {statistics.median(walls):.1f} | {min(walls):.1f} | {max(walls):.1f} "
            f"| {mib('VmHWM')} | {mib('RssAnon')} | {mib('RssFile')} "
            f"| {max(r['ru_majflt'] for r in rs)} "
            f"| {statistics.median([r['steal_pct'] for r in rs if r['steal_pct'] is not None]):.1f} |")
    md = "\n".join(lines) + "\n"
    with open(a.md, "w") as f:
        f.write(md)
    print(md)

if __name__ == "__main__":
    main()
