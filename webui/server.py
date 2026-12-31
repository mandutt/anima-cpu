#!/usr/bin/env python3
"""anima-cpu WebUI: draw with Anima on the CPU and browse the results in a web browser.

usage: python3 webui/server.py [--port 7860] [--lan] [--no-open]     (or: bash webui.sh)
needs: Python 3.9 or later, and what install.sh installs. No Python packages.
"""
from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sys
import time
import webbrowser
import zipfile
from pathlib import Path
from urllib.parse import unquote

if sys.version_info < (3, 9):
    sys.exit("anima-cpu WebUI: Python 3.9 or later is needed")

from app import config as cfg
from app import meta
from app.engine import Engine
from app.httpd import HTTPError, Request, Response, Server, event_stream, file_reply, log, reply
from app.jobs import FIELDS, Queue, normalize
from app.library import Library
from app.loras import Loras
from app.monitor import Monitor
from app.thumbs import Thumbs

IMAGE_LIMIT = 64 << 20
LORA_LIMIT = 8 << 30


class App:
    def __init__(self, home: Path, token: str | None = None):
        self.config = cfg.Config(home)
        self.streams: set = set()
        self.library = Library(self.config)
        self.loras = Loras(self.config)
        self.engine = Engine(self.config, lambda: self.publish("engine", self.engine.status()))
        self.thumbs = Thumbs(self.config, self._colors)
        self.queue = Queue(self.config, self.engine, self.library, self.loras, self.thumbs, self.publish)
        self.thumbs.busy = lambda: self.queue.current is not None
        self.monitor = Monitor(str(self.config.home))
        self.presets = cfg.read_json(self.config.data / "presets.json", [])
        self.server = Server(cfg.STATIC, token)
        self.zips: dict[str, list[str]] = {}
        self.version = cfg.version()
        self._watching = self._sampling = None
        self._routes()

    # --- telling the browsers ---
    def publish(self, event: str, data) -> None:
        for s in list(self.streams):
            s.send(event, data)

    def _colors(self, colors) -> None:
        self.library.set_colors(colors)
        self.publish("library", {"rev": self.library.rev})

    def _connect(self, monitor: bool):
        def on_open(stream):
            stream.monitor = monitor and self.config["monitor"]
            self.streams.add(stream)
            stream.send("hello", {"rev": self.library.rev, "engine": self.engine.status(), "queue": self.queue.status()})
            if not self._watching:
                self._watching = asyncio.ensure_future(self._watch())
            if stream.monitor and not self._sampling:
                self._sampling = asyncio.ensure_future(self._sample())
            return lambda: self.streams.discard(stream)
        return on_open

    async def _sample(self) -> None:
        """Look at the computer while somebody is looking at the page, and not otherwise."""
        self.monitor.sample(None)
        await asyncio.sleep(0.4)
        while True:
            to = [s for s in self.streams if s.monitor]
            if not to:
                self._sampling = None
                return
            data = self.monitor.sample(self.engine.proc.pid if self.engine.proc else None)
            for s in to:
                s.send("monitor", data)
            await asyncio.sleep(self.config["monitor_interval"])

    async def _watch(self) -> None:
        """Pictures that other programs put in the folders appear by themselves (only the folders' dates are read)."""
        while self.streams:
            try:
                await self.scan(full=False)
            except Exception as e:  # a folder in a strange state must not end the watch
                log(f"watching the folders: {type(e).__name__}: {e}")
            await asyncio.sleep(4)
        self._watching = None

    async def run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *args)

    async def scan(self, full=True) -> int:
        loop = asyncio.get_running_loop()

        def progress(done, total):
            if total > 400:
                loop.call_soon_threadsafe(self.publish, "scan", {"done": done, "total": total})
        n = await self.run(self.library.scan, full, progress)
        if n:
            self.publish("library", {"rev": self.library.rev})
        return n

    # --- answers ---
    def state(self) -> dict:
        c = self.config
        return {"version": self.version, "missing": c.missing(), "models": c.models(), "llms": c.llms(), "settings": c.values,
                "defaults": cfg.DEFAULTS, "snapref": c.snapref.is_file(), "fast": c.fast_available,
                "fields": {k: list(v[1:]) for k, v in FIELDS.items()}, "loras": self.loras.list(), "presets": self.presets,
                "computer": self.monitor.about(), "wildcards": self.wildcards(),
                "home": str(c.home).replace(str(Path.home()), "~", 1)}

    def wildcards(self) -> list[str]:
        d = self.config.wildcards
        return sorted(str(p.relative_to(d).with_suffix("")) for p in d.rglob("*.txt")) if d.is_dir() else []

    def refs(self) -> list[dict]:
        files = [p for p in self.config.refs.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.is_file()]
        return [{"name": p.name, "used": round(p.stat().st_mtime)} for p in sorted(files, key=lambda p: -p.stat().st_mtime)]

    @staticmethod
    def _uids(body: dict) -> list[str]:
        uids = body.get("uids")
        if not isinstance(uids, list) or not all(isinstance(u, str) and re.fullmatch(r"[0-9a-f]{12}", u) for u in uids):
            raise HTTPError(400, "uids")
        return uids

    def _store(self, folder: Path, data: bytes, clean=True) -> str:
        """Keep an input picture under a name made from its content; the original name goes nowhere."""
        ext = ".png" if data[:8] == meta.PNG else ".jpg" if data[:2] == b"\xff\xd8" else ".webp" if data[8:12] == b"WEBP" else ""
        if not ext:
            raise HTTPError(415, "PNG・JPEG・WebP の画像を選んでください")
        if clean and ext == ".png":
            data = meta.png_with_text(data, {})
        name = hashlib.blake2b(data, digest_size=6).hexdigest() + ext
        path = folder / name
        if path.exists():
            os.utime(path)
        else:
            path.write_bytes(data)
        return name

    async def _zip(self, uids: list[str], clean: bool, writer) -> None:
        class Sink:
            """zipfile writes here, piece by piece; nothing is kept."""
            parts: list = []

            def write(self, b):
                self.parts.append(bytes(b))
                return len(b)

            def flush(self):
                pass

            def take(self):
                data, self.parts = b"".join(self.parts), []
                return data
        sink, names = Sink(), set()
        with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED) as z:
            for uid in uids:
                path = self.library.path(uid)
                if not path or not path.is_file():
                    continue
                name, n = path.name, 1
                while name in names:
                    n += 1
                    name = f"{path.stem}-{n}{path.suffix}"
                names.add(name)
                data = await self.run(path.read_bytes)
                if clean and data[:8] == meta.PNG:
                    data = meta.png_with_text(data, {})
                info = zipfile.ZipInfo(name, time.localtime(path.stat().st_mtime)[:6])
                z.writestr(info, data)
                writer.write(sink.take())
                await writer.drain()
        writer.write(sink.take())
        await writer.drain()

    def _routes(self) -> None:
        app, route = self, self.server.route
        library, queue, config = self.library, self.queue, self.config

        def checked(fn):
            """What the user asked for cannot be done: say why, instead of 'internal error'."""
            async def run(req):
                try:
                    return await fn(req)
                except ValueError as e:
                    raise HTTPError(400, str(e)) from None
            return run

        @route("GET", "/api/state")
        async def _(req):
            await app.run(app.loras.scan)
            return reply(app.state())

        @route("GET", "/api/events")
        async def _(req):
            return event_stream(app._connect(req.query.get("monitor") == "1"))

        # pictures
        @route("GET", "/api/images")
        async def _(req):
            since = int(req.query.get("since", "0")) if req.query.get("since", "0").isdigit() else 0
            tag = f'"{library.rev}"'
            if not since and req.headers.get("if-none-match") == tag:
                return Response(status=304, headers={"ETag": tag})
            res = reply(await app.run(library.rows, since if since <= library.rev else 0))
            res.headers.update({"Cache-Control": "no-cache", "ETag": tag})
            if not req.local and "gzip" in req.headers.get("accept-encoding", "") and len(res.body) > 4000:
                import gzip
                res.body = await app.run(gzip.compress, res.body, 4)
                res.headers["Content-Encoding"] = "gzip"
            return res

        @route("GET", "/api/image/([0-9a-f]{12})")
        async def _(req):
            found = library.details(req.args[0])
            if not found:
                raise HTTPError(404)
            return reply(found)

        @route("GET", "/img/([0-9a-f]{12})")
        async def _(req):
            path = library.path(req.args[0])
            if not path:
                raise HTTPError(404)
            if req.query.get("clean") and path.suffix.lower() == ".png":
                data = await app.run(path.read_bytes)
                res = Response(meta.png_with_text(data, {}), headers={"Content-Type": "image/png", "Cache-Control": "no-store"})
                if req.query.get("dl"):
                    res.headers["Content-Disposition"] = f'attachment; filename="{req.args[0]}.png"'
                return res
            return file_reply(path, name=path.name if req.query.get("dl") else None)

        @route("GET", "/thumb/([0-9a-f]{12})")
        async def _(req):
            uid = req.args[0]
            path = app.thumbs.path(uid)
            if not path.exists():
                source = library.path(uid)
                if not source or not source.is_file():
                    raise HTTPError(404)
                await app.thumbs.get(uid, source)
                if not path.exists():
                    return file_reply(source, cache="no-cache")
            return file_reply(path)

        @route("POST", "/api/images/(fav|trash|restore|purge)")
        async def _(req):
            body = await req.json()
            uids = app._uids(body)
            what = req.args[0]
            if what == "fav":
                await app.run(library.set_fav, uids, bool(body.get("fav")))
                done = uids
            else:
                done = await app.run(getattr(library, what), uids)
            app.publish("library", {"rev": library.rev})
            return reply({"done": done})

        @route("POST", "/api/images/album")
        @checked
        async def _(req):
            body = await req.json()
            uids = app._uids(body) if body.get("uids") else []
            album = await app.run(library.album, str(body.get("action")), uids, body.get("album"), str(body.get("name") or ""))
            app.publish("library", {"rev": library.rev})
            return reply({"album": album})

        @route("POST", "/api/scan")
        async def _(req):
            await app.run(app.loras.scan)
            app.publish("loras", app.loras.list())
            return reply({"changed": await app.scan()})

        @route("POST", "/api/zip")
        async def _(req):
            body = await req.json()
            key = secrets.token_hex(8)
            app.zips = {**dict(list(app.zips.items())[-4:]), key: (app._uids(body), bool(body.get("clean")))}
            return reply({"id": key})

        @route("GET", "/zip/([0-9a-f]{16})")
        async def _(req):
            if req.args[0] not in app.zips:
                raise HTTPError(404)
            uids, clean = app.zips[req.args[0]]
            name = time.strftime("anima-%Y%m%d-%H%M%S.zip")
            return Response(stream=lambda reader, writer: app._zip(uids, clean, writer),
                            headers={"Content-Type": "application/zip", "Cache-Control": "no-store",
                                     "Content-Disposition": f'attachment; filename="{name}"'})

        # drawing
        @route("POST", "/api/generate")
        @checked
        async def _(req):
            body = await req.json()
            missing = config.missing()
            if missing:
                raise ValueError("必要なファイルがありません。先に install.sh を実行してください: " + ", ".join(missing))
            params, variants = body.get("params"), body.get("variants")
            if not isinstance(params, dict) or not (variants is None or isinstance(variants, list) and all(isinstance(v, dict) for v in variants)):
                raise ValueError("params")
            return reply({"jobs": queue.submit(params, body.get("count", 1), bool(body.get("repeat")), variants, bool(body.get("front")))})

        @route("POST", "/api/estimate")
        @checked
        async def _(req):
            """How long pictures with these settings would take; null for what is unknown, or not possible."""
            wanted = (await req.json()).get("params")
            if not isinstance(wanted, list) or not all(isinstance(p, dict) for p in wanted) or len(wanted) > 1000:
                raise ValueError("params")
            pictures = []
            for raw in wanted:
                try:
                    pictures.append(normalize(raw))
                except ValueError:
                    pictures.append(None)
            return reply({"seconds": queue.estimate(pictures)})

        @route("POST", "/api/queue")
        @checked
        async def _(req):
            body = await req.json()
            queue.act(str(body.get("action")), body.get("job"))
            return reply(queue.status())

        @route("GET", r"/preview/(\d+)/(\d+)")
        async def _(req):
            job = queue.current
            if not job or job.id != int(req.args[0]) or not job.preview:
                raise HTTPError(404)
            return Response(job.preview, headers={"Content-Type": "image/png", "Cache-Control": "no-store"})

        @route("POST", "/api/engine")
        async def _(req):
            if queue.current:
                raise HTTPError(409, "描いている間は終了できません")
            await app.engine.stop()
            return reply(app.engine.status())

        @route("GET", "/api/log")
        async def _(req):
            return reply({"lines": list(app.engine.lines)})

        # inputs
        @route("GET", "/api/refs")
        async def _(req):
            return reply({"refs": app.refs()})

        @route("GET", "/(ref|input)/([^/]+)")
        async def _(req):
            path = queue.input(config.refs if req.args[0] == "ref" else config.inputs, req.args[1])
            if not path:
                raise HTTPError(404)
            return file_reply(path, cache="private, max-age=600")

        @route("POST", "/api/upload/(ref|init|mask)")
        async def _(req):
            data = await req.body(IMAGE_LIMIT)
            folder = config.refs if req.args[0] == "ref" else config.inputs
            return reply({"name": await app.run(app._store, folder, data)})

        @route("POST", "/api/use")
        async def _(req):
            body = await req.json()
            path = library.path(str(body.get("uid")))
            if not path or not path.is_file() or body.get("as") not in ("ref", "init"):
                raise HTTPError(404)
            data = await app.run(path.read_bytes)
            return reply({"name": await app.run(app._store, config.refs if body["as"] == "ref" else config.inputs, data)})

        @route("POST", "/api/inspect")
        async def _(req):
            """The settings inside a picture from outside, which is not kept."""
            tmp = config.data / f".inspect-{secrets.token_hex(6)}"
            await req.save(tmp, IMAGE_LIMIT)
            try:
                info = await app.run(meta.read, tmp)
                return reply({"w": info["w"], "h": info["h"], "settings": meta.settings(info)})
            except (ValueError, KeyError, IndexError):
                raise HTTPError(415, "PNG・JPEG・WebP の画像を選んでください") from None
            finally:
                tmp.unlink(missing_ok=True)

        # LoRAs
        @route("GET", "/api/loras")
        async def _(req):
            await app.run(app.loras.scan)
            return reply({"loras": app.loras.list()})

        @route("POST", "/api/loras")
        async def _(req):
            body = await req.json()
            if body.get("id") not in app.loras.items:
                raise HTTPError(404)
            weight = body.get("weight")
            app.loras.note(body["id"], *(str(body[k])[:300].strip() if body.get(k) is not None else None for k in ("alias", "trigger")),
                           max(-4.0, min(4.0, float(weight))) if isinstance(weight, (int, float)) else None)
            app.publish("loras", app.loras.list())
            return reply({"loras": app.loras.list()})

        @route("POST", "/api/upload/lora")
        async def _(req):
            name = re.sub(r"[^\w.\- ()\[\]]", "_", os.path.basename(unquote(req.headers.get("x-name", "")))).lstrip(".")
            if not name.lower().endswith(".safetensors"):
                raise HTTPError(415, "LoRA は .safetensors のファイルを選んでください")
            if shutil.disk_usage(config.loras).free < req.length * 2 + (1 << 30):
                raise HTTPError(507, "ディスクの空きが足りません")
            tmp = config.loras / f".upload-{secrets.token_hex(6)}.part"
            await req.save(tmp, LORA_LIMIT)
            try:
                info = await app.run(app.loras._examine, tmp)
                if not info["format"]:
                    raise HTTPError(415, "Anima 用の LoRA ではないようです")
                await app.run(app.loras.scan)
                if info["id"] not in app.loras.items:
                    target, n = config.loras / name, 1
                    while target.exists():
                        n += 1
                        target = config.loras / f"{Path(name).stem}-{n}.safetensors"
                    os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
            await app.run(app.loras.scan)
            app.publish("loras", app.loras.list())
            return reply({"id": info["id"], "loras": app.loras.list()})

        # settings
        @route("POST", "/api/settings")
        @checked
        async def _(req):
            changes = await req.json()
            before = dict(config.values)
            config.update(changes)
            if not queue.current and not queue.waiting and "keep_alive" in changes:
                app.engine.release()
            app.publish("settings", config.values)
            if before["library_dirs"] != config["library_dirs"]:
                asyncio.ensure_future(app.scan())
            if before["lora_dirs"] != config["lora_dirs"]:
                await app.run(app.loras.scan)
                app.publish("loras", app.loras.list())
            queue.changed()
            return reply({"settings": config.values})

        @route("POST", "/api/presets")
        async def _(req):
            presets = (await req.json()).get("presets")
            if not isinstance(presets, list) or len(presets) > 500 or not all(isinstance(p, dict) and p.get("name") for p in presets):
                raise HTTPError(400, "presets")
            app.presets = presets
            cfg.write_json(config.data / "presets.json", presets)
            app.publish("presets", presets)
            return reply({"presets": presets})


def lan_address() -> str:
    """The address other devices in the same network reach this computer at (nothing is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


async def main() -> None:
    ap = argparse.ArgumentParser(prog="webui", description="anima-cpu WebUI")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--lan", action="store_true", help="reachable from other devices in the network, with a secret address")
    ap.add_argument("--allow-host", action="append", default=[], metavar="NAME", help="also answer to this host name (behind a proxy)")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--home", default=os.environ.get("ANIMA_HOME") or "~/anima", help="where install.sh put everything (default: ~/anima)")
    args = ap.parse_args()
    home = Path(args.home).expanduser()
    if not home.is_dir():
        sys.exit(f"anima-cpu WebUI: {home} がありません。先に install.sh を実行してください / run install.sh first")
    (home / "webui").mkdir(exist_ok=True)
    can_open = not args.no_open and bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    lock = open(home / "webui" / "lock", "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.seek(0)
        url = lock.read().strip()
        log(f"すでに動いています / already running: {url}")
        if can_open and url:
            webbrowser.open(url)
        return
    token_file = home / "webui" / "token"
    token = None
    if args.lan:  # the same address every time, so that a phone can keep it
        token = token_file.read_text().strip() if token_file.exists() else ""
        if not token:
            token = secrets.token_urlsafe(18)
            token_file.touch(0o600)
            token_file.write_text(token)
    app = App(home, token)
    app.server.hosts |= {h.lower() for h in args.allow_host}
    server = None
    for port in range(args.port, args.port + 20):
        try:
            server = await app.server.listen("0.0.0.0" if args.lan else "127.0.0.1", port)
            break
        except OSError:
            continue
    if not server:
        sys.exit(f"anima-cpu WebUI: ポート {args.port}〜 が使えません / no free port")
    url = f"http://127.0.0.1:{port}/"
    lock.truncate(0)
    lock.write(url)
    lock.flush()
    log(f"anima-cpu v{app.version} WebUI: {url}")
    if args.lan:
        log(f"  ほかの端末から / other devices: http://{lan_address()}:{port}/?token={token}")
    missing = app.config.missing()
    if missing:
        log("  足りないもの / missing (run install.sh): " + ", ".join(missing))
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for s in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(s, stop.set)
    worker = asyncio.ensure_future(app.queue.run())
    first = asyncio.ensure_future(asyncio.gather(app.run(app.loras.scan), app.scan()))
    if can_open:
        loop.run_in_executor(None, webbrowser.open, url)
    await stop.wait()
    log("終了します / stopping")
    server.close()
    worker.cancel()
    if app.queue.saving:
        await asyncio.wait(app.queue.saving, timeout=5)
    await app.engine.close()
    rest = asyncio.all_tasks() - {asyncio.current_task()}
    for task in rest:
        task.cancel()
    left = (await asyncio.wait(rest, timeout=2))[1] if rest else ()
    app.library.close()
    if left:  # a program was just being started, and asyncio would wait for its end forever (Python 3.11 to 3.13)
        os._exit(0)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
