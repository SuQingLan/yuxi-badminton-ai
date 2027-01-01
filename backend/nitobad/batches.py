"""Segmented analysis of long, high-frame-rate videos.

A long 4K / 100 fps video is expensive to decode and encode in one pass. A batch:

1. transcodes the selected part to 1080p (height configurable) at the chosen frame rate (100 fps by default),
   forcing a keyframe every `segment_s` seconds, then splits the result into 30 s segments without re-encoding;
2. uploads each segment as a normal job of the store, with the court corners/player boxes scaled to 1080p,
   and analyses it without drawing a HUD of its own (detection, shuttle tracking and player tracking only);
3. puts the per-segment caches back into one timeline (detections, shuttle track, camera-cut scan, sounds),
   rebuilds the whole-match tracking / scoring / coaching on that timeline and renders ONE merged HUD video
   and one `merged_stats.json`.

The final merged result is therefore a real whole-video analysis on the stitched evidence, not a simple
concatenation of 30 s HUDs whose scores restart at zero. A rally crossing a segment boundary may still lose a
little precision (the shuttle track and poses are inferred per segment at the cut), which is documented in the UI.
"""

from __future__ import annotations

import copy
import json
import math
import os
import pickle
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from collections import deque
from pathlib import Path

import numpy as np

from . import encoders
from .cancel import CancelToken, Cancelled, cancellable
from .config import DATA_DIR, settings
from .video import ffmpeg_bin, probe

ACTIVE = ("queued", "preparing", "analysing", "merging")
TERMINAL = ("done", "error", "cancelled")


class BatchCancelled(Exception):
    """Raised inside the batch worker when the user cancels the batch."""


def _atomic_write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for _ in range(50):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(0.05)
    tmp.replace(path)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _segment_bounds(duration: float, seg_s: float, min_tail: float = 5.0) -> list[float]:
    """Cut times of the segments. A last remainder shorter than `min_tail` seconds is folded into the
    previous segment instead of producing a tiny, useless segment (e.g. 540.7 s -> 18 segments, the last
    one 30.7 s, instead of 18 x 30 s + a 0.7 s fragment)."""
    if duration <= seg_s + 1e-6:
        return []
    cuts: list[float] = []
    t = seg_s
    while t < duration - 1e-6:
        if duration - t < min_tail:
            break
        cuts.append(round(t, 3))
        t += seg_s
    return cuts


class BatchStore:
    """Persistent store + one background worker that runs segmented batches one at a time."""

    def __init__(self, store, root: Path | None = None) -> None:
        self.store = store
        self.root = Path(root) if root is not None else DATA_DIR / "batches"
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.wake = threading.Condition(self.lock)
        self.pending: deque[str] = deque()
        self.running: str | None = None
        self._cancel: dict[str, threading.Event] = {}
        self._procs: dict[str, subprocess.Popen] = {}
        self._recover()
        self.worker = threading.Thread(target=self._work, daemon=True, name="nitobad-batches")
        self.worker.start()

    # --------------------------------------------------------------- persistence
    def dir(self, batch_id: str) -> Path:
        if not batch_id or len(batch_id) != 12 or any(c not in "0123456789abcdef" for c in batch_id):
            raise KeyError(batch_id)
        return self.root / batch_id

    def get(self, batch_id: str) -> dict:
        path = self.dir(batch_id) / "batch.json"
        with self.lock:
            if not path.exists():
                raise KeyError(batch_id)
            return json.loads(path.read_text(encoding="utf-8"))

    def list(self) -> list[dict]:
        out = []
        with self.lock:
            for d in self.root.iterdir():
                p = d / "batch.json"
                if p.exists():
                    try:
                        out.append(json.loads(p.read_text(encoding="utf-8")))
                    except Exception:
                        continue
        return sorted(out, key=lambda b: -b.get("created_at", 0))

    def _save(self, batch: dict) -> dict:
        self.dir(batch["id"])
        batch["updated_at"] = time.time()
        self._sync_merged(batch)
        _atomic_write(self.dir(batch["id"]) / "batch.json", batch)
        return batch

    def _update(self, batch_id: str, **fields) -> dict:
        with self.lock:
            batch = self.get(batch_id)
            batch.update(fields)
            return self._save(batch)

    @staticmethod
    def _sync_merged(batch: dict) -> None:
        """Small derived fields kept at the top level for the list / progress views."""
        segs = batch.get("segments") or []
        batch["segments_total"] = len(segs)
        batch["completed_segments"] = sum(1 for s in segs if s.get("status") == "done")

    def _recover(self) -> None:
        """A server stopped in the middle of a batch cannot resume the worker safely: tell the user and stop
        any segment jobs that were still queued, so nothing runs silently in the background."""
        for b in self.list():
            if b.get("status") in ACTIVE:
                for seg in b.get("segments") or []:
                    jid = seg.get("job_id")
                    if jid:
                        try:
                            self.store.cancel(jid)
                        except Exception:
                            pass
                b.update(
                    status="error",
                    stage="error",
                    cancelling=False,
                    error="服务重启，分段任务已中断，请重新发起。",
                    finished_at=time.time(),
                )
                self._save(b)

    # --------------------------------------------------------------- public API
    def create(self, source_job_id: str, job_settings: dict, height: int = 1080, fps: float = 100, segment_s: float = 30) -> dict:
        source = self.store.get(source_job_id)
        if source.get("status") in ("queued", "processing"):
            raise RuntimeError("该视频正在分析中，请先等待完成或取消后再创建分段任务")
        if source.get("video_url"):
            raise ValueError("远程视频不支持分段分析")
        video = self.store.video_path(source_job_id)
        if not Path(video).is_file():
            raise ValueError("原视频文件不存在")
        self.store.engine.validate(job_settings)
        if any(b.get("source_job_id") == source_job_id and b.get("status") in ACTIVE for b in self.list()):
            raise RuntimeError("该视频已有一个正在运行的分段任务")
        meta = probe(video)
        from .pipeline import JobSettings, trim_bounds

        bounds = trim_bounds(JobSettings.from_dict(job_settings), float(meta["duration_s"]))
        start, end = bounds if bounds else (0.0, float(meta["duration_s"]))
        duration = max(0.0, end - start)
        if duration < 1.0:
            raise ValueError("所选分析区间太短（至少 1 秒）")
        cuts = _segment_bounds(duration, segment_s)
        edges = [0.0, *cuts, round(duration, 3)]
        segments = [
            {
                "index": i,
                "start": round(edges[i], 3),
                "end": round(edges[i + 1], 3),
                "job_id": None,
                "status": "pending",
                "progress": 0.0,
                "error": None,
                "summary": None,
            }
            for i in range(len(edges) - 1)
        ]
        batch_id = uuid.uuid4().hex[:12]
        now = time.time()
        batch = {
            "id": batch_id,
            "source_job_id": source_job_id,
            "filename": source.get("filename") or "video.mp4",
            "status": "queued",
            "stage": "queued",
            "substage": None,
            "progress": 0.0,
            "cancelling": False,
            "error": None,
            "created_at": now,
            "updated_at": now,
            "started_at": None,
            "finished_at": None,
            "options": {"height": int(height), "fps": float(fps), "segment_s": float(segment_s)},
            "boundaries": cuts,
            "settings": copy.deepcopy(job_settings),
            "trim": list(bounds) if bounds else None,
            "duration_s": round(duration, 3),
            "source_meta": meta,
            "width": None,
            "height": None,
            "segments_total": len(segments),
            "completed_segments": 0,
            "segments": segments,
            "merged": None,
        }
        self.dir(batch_id).mkdir(parents=True, exist_ok=False)
        self._save(batch)
        with self.lock:
            self.pending.append(batch_id)
            self.wake.notify()
        return self.get(batch_id)

    def cancel(self, batch_id: str) -> dict:
        with self.lock:
            batch = self.get(batch_id)
            if batch["status"] in TERMINAL:
                return batch
            if batch["status"] == "queued" and batch_id in self.pending:
                self.pending.remove(batch_id)
                batch.update(status="cancelled", stage="cancelled", cancelling=False, finished_at=time.time())
                return self._save(batch)
            batch["cancelling"] = True
            batch = self._save(batch)
            ev = self._cancel.get(batch_id)
            if ev is not None:
                ev.set()
            proc = self._procs.get(batch_id)
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
            # stop the segment job that is currently being analysed
            for seg in batch.get("segments") or []:
                jid = seg.get("job_id")
                if jid and seg.get("status") == "analysing":
                    try:
                        self.store.cancel(jid)
                    except Exception:
                        pass
            return self.get(batch_id)

    def delete(self, batch_id: str) -> bool:
        with self.lock:
            batch = self.get(batch_id)
            if batch["status"] in ACTIVE:
                raise RuntimeError("分段任务仍在运行，请先取消")
            for seg in batch.get("segments") or []:
                jid = seg.get("job_id")
                if jid:
                    try:
                        self.store.delete(jid)
                    except Exception:
                        pass
            self._cancel.pop(batch_id, None)
            self._procs.pop(batch_id, None)
            shutil.rmtree(self.dir(batch_id), ignore_errors=True)
            return not self.dir(batch_id).exists()

    def video_path(self, batch_id: str) -> Path:
        self.get(batch_id)
        return self.dir(batch_id) / "merged.mp4"

    def stats_path(self, batch_id: str) -> Path:
        self.get(batch_id)
        return self.dir(batch_id) / "merged_stats.json"

    # --------------------------------------------------------------- worker loop
    def _work(self) -> None:
        while True:
            with self.wake:
                while not self.pending:
                    self.wake.wait()
                batch_id = self.pending.popleft()
            cancel = threading.Event()
            with self.lock:
                self._cancel[batch_id] = cancel
                self.running = batch_id
            try:
                self._run_batch(batch_id, cancel)
            except BatchCancelled:
                with self.lock:
                    b = self.get(batch_id)
                    for seg in b.get("segments") or []:
                        if seg.get("status") in ("pending", "analysing"):
                            jid = seg.get("job_id")
                            if jid:
                                try:
                                    self.store.cancel(jid)
                                except Exception:
                                    pass
                            seg.update(status="cancelled", progress=0.0)
                        if seg.get("status") == "done":
                            pass
                    b.update(status="cancelled", stage="cancelled", cancelling=False, finished_at=time.time(), error=None)
                    self._save(b)
            except Exception as exc:
                traceback.print_exc()
                detail = str(exc)
                if not detail or detail == "None":
                    detail = f"{type(exc).__name__}: {exc!r}"
                with self.lock:
                    b = self.get(batch_id)
                    b.update(status="error", stage="error", cancelling=False, error=detail, finished_at=time.time())
                    for seg in b.get("segments") or []:
                        if seg.get("status") == "analysing":
                            seg.update(status="error", error=detail)
                    self._save(b)
            finally:
                with self.lock:
                    self.running = None
                    self._cancel.pop(batch_id, None)
                    self._procs.pop(batch_id, None)

    # --------------------------------------------------------------- batch steps
    def _run_batch(self, batch_id: str, cancel: threading.Event) -> None:
        batch = self.get(batch_id)
        source = self.store.get(batch["source_job_id"])
        src_path = Path(self.store.video_path(batch["source_job_id"])).resolve()
        opts = batch["options"]
        target_h = int(opts["height"])
        target_fps = float(opts["fps"])
        seg_s = float(opts["segment_s"])
        bdir = self.dir(batch_id)
        full = bdir / "full.mp4"
        seg_dir = bdir / "segments"
        if seg_dir.exists():
            shutil.rmtree(seg_dir)
        seg_dir.mkdir(parents=True, exist_ok=True)

        self._update(batch_id, status="preparing", stage="preparing", substage="transcode", progress=0.005, started_at=time.time())
        bounds = batch.get("trim")
        start = float(bounds[0]) if bounds else 0.0
        duration = float(batch["duration_s"])
        cuts = list(batch.get("boundaries") or [])
        src_meta = batch["source_meta"]

        # 1) one transcode to 1080p at the target frame rate, with keyframes on every segment boundary
        self._transcode(src_path, full, start, duration, target_h, target_fps, cuts, batch_id, cancel)
        out_meta = probe(full)
        out_w, out_h = int(out_meta["width"]), int(out_meta["height"])
        self._update(batch_id, width=out_w, height=out_h, progress=0.12, substage="split")

        # 2) split without re-encoding (keyframes were forced on the boundaries)
        if cuts:
            self._split(full, seg_dir, cuts, batch_id, cancel)
        else:
            first = seg_dir / "seg_000.mp4"
            try:
                os.link(full, first)
            except OSError:
                shutil.copy2(full, first)
        files = sorted(seg_dir.glob("seg_*.mp4"))
        if not files:
            raise RuntimeError("切分后没有生成任何分段文件")
        segments = []
        acc = 0.0
        for i, f in enumerate(files):
            m = probe(f)
            dur = float(m["n_frames"]) / float(m["fps"]) if m.get("fps") else float(m["duration_s"])
            dur = max(0.02, dur)
            segments.append(
                {
                    "index": i,
                    "start": round(acc, 3),
                    "end": round(acc + dur, 3),
                    "duration": round(dur, 3),
                    "n_frames": int(m["n_frames"]),
                    "file": f.name,
                    "job_id": None,
                    "status": "pending",
                    "progress": 0.0,
                    "error": None,
                    "summary": None,
                }
            )
            acc += dur
        with self.lock:
            b = self.get(batch_id)
            b["segments"] = segments
            self._sync_merged(b)
            self._save(b)
        total = len(segments)
        self._update(batch_id, progress=0.14)

        # 3) scaled settings shared by all segments and by the final whole-video rebuild
        base = self._base_settings(source, batch, out_w, out_h, start, acc)
        self._update(batch_id, progress=0.15, status="analysing", stage="analysing", substage=None)
        stem = Path(batch["filename"]).stem[:80]

        # 4) upload and analyse segments one after another (the GPU worker is serial anyway)
        for i, seg in enumerate(segments):
            if cancel.is_set():
                raise BatchCancelled
            seg_file = seg_dir / seg["file"]
            filename = f"{stem} · 分段 {i + 1:02d}（{self._fmt(seg['start'])}–{self._fmt(seg['end'])}）.mp4"
            with open(seg_file, "rb") as fh:
                job = self.store.create(filename, fh)
            jid = job["id"]
            seg["job_id"] = jid
            self._set_segment(batch_id, i, job_id=jid, status="analysing", progress=0.0, error=None)
            seg_settings = self._segment_settings(base, seg, batch)
            self.store.enqueue(jid, seg_settings, render=False, allow_new_analysis_only=True, batch_id=batch_id)
            summary = self._wait_segment(batch_id, i, jid, total, i, cancel)
            seg["status"] = "done"
            seg["summary"] = summary
            self._set_segment(batch_id, i, status="done", progress=1.0, summary=summary)
            self._update(batch_id, progress=round(0.15 + 0.71 * (i + 1) / total, 4))

        if cancel.is_set():
            raise BatchCancelled

        # 5) put the per-segment caches back together and rebuild the whole match once
        self._update(batch_id, status="merging", stage="merging", substage="stitch", progress=0.86)
        merged = self._rebuild(batch_id, full, segments, base, cancel)
        self._update(
            batch_id,
            status="done",
            stage="done",
            substage=None,
            progress=1.0,
            cancelling=False,
            finished_at=time.time(),
            merged=merged,
        )

        # 6) heavy intermediate files (full 1080p copy, segment copies, caches) are no longer needed: the
        #    merged HUD, its statistics and the per-segment jobs remain. Keep them on error for diagnosis.
        try:
            shutil.rmtree(bdir / "work", ignore_errors=True)
            shutil.rmtree(seg_dir, ignore_errors=True)
            full.unlink(missing_ok=True)
        except OSError:
            pass

    def _set_segment(self, batch_id: str, index: int, **fields) -> dict:
        with self.lock:
            b = self.get(batch_id)
            seg = b["segments"][index]
            seg.update(fields)
            self._sync_merged(b)
            return self._save(b)

    def _base_settings(self, source: dict, batch: dict, out_w: int, out_h: int, trim_start: float, trimmed_duration: float) -> dict:
        src_meta = batch["source_meta"]
        sx = out_w / float(src_meta["width"])
        sy = out_h / float(src_meta["height"])
        src_settings = copy.deepcopy(batch.get("settings") or {})
        base = dict(src_settings)
        base["corners"] = [[float(x) * sx, float(y) * sy] for x, y in src_settings["corners"]]
        boxes = src_settings.get("player_boxes") or []
        base["player_boxes"] = [[float(b[0]) * sx, float(b[1]) * sy, float(b[2]) * sx, float(b[3]) * sy] for b in boxes]
        if src_settings.get("focal") is not None:
            base["focal"] = float(src_settings["focal"]) * (sx + sy) / 2.0
        init_local = max(0.0, float(src_settings.get("init_time") or 0.0) - trim_start)
        base["init_time"] = min(init_local, max(0.0, trimmed_duration - 0.001))
        base["trim"] = None
        base["score_final"] = None
        base["score_sequence"] = ""
        base["rally_overrides"] = {}
        base["hit_overrides"] = {}
        base["handed"] = {}
        return base

    def _segment_settings(self, base: dict, seg: dict, batch: dict) -> dict:
        s = copy.deepcopy(base)
        init = float(base.get("init_time") or 0.0)
        boxes = base.get("player_boxes") or []
        inside = seg["start"] - 0.02 <= init < seg["end"] + 0.02
        if inside and boxes:
            s["init_time"] = _clamp(init - seg["start"], 0.0, max(0.0, seg["duration"] - 0.001))
            s["player_boxes"] = boxes
        else:
            # let the tracker find a frame where every player is visible in this segment
            s["init_time"] = 0.0
            s["player_boxes"] = []
        return s

    def _wait_segment(self, batch_id: str, index: int, job_id: str, total: int, done_before: int, cancel: threading.Event) -> dict:
        last_write = 0.0
        while True:
            try:
                job = self.store.get(job_id)
            except KeyError:
                raise RuntimeError(f"第 {index + 1} 段任务记录丢失")
            status = job.get("status")
            if status == "done":
                st_file = self.store.dir(job_id) / "stats.json"
                if st_file.exists():
                    st = json.loads(st_file.read_text(encoding="utf-8"))
                    ev = st.get("events") or {}
                    return {
                        "n_frames": st.get("n_frames"),
                        "duration_s": st.get("duration_s"),
                        "rallies": ev.get("rally_count"),
                        "shots": ev.get("shots_total"),
                        "score_end": ev.get("score_end"),
                        "timings": st.get("timings"),
                    }
                return {}
            if status == "error":
                raise RuntimeError(f"第 {index + 1} 段分析失败：{job.get('error') or '未知错误'}")
            if status == "cancelled" or (cancel.is_set() and status not in ("queued", "processing")):
                raise BatchCancelled
            if cancel.is_set():
                # the batch was cancelled while this segment was running
                try:
                    self.store.cancel(job_id)
                except Exception:
                    pass
                raise BatchCancelled
            p = float(job.get("progress") or 0.0)
            now = time.time()
            if now - last_write >= 0.4:
                last_write = now
                with self.lock:
                    b = self.get(batch_id)
                    seg = b["segments"][index]
                    seg.update(progress=round(p, 4), status="analysing")
                    b["progress"] = round(0.15 + 0.71 * (done_before + p) / total, 4)
                    b["substage"] = None
                    self._save(b)
            time.sleep(0.4)

    # --------------------------------------------------------------- ffmpeg helpers
    def _run_proc(self, cmd: list[str], batch_id: str, cancel: threading.Event, duration: float, on_progress=None) -> None:
        log_path = self.dir(batch_id) / "ffmpeg.log"
        with open(log_path, "ab") as log:
            log.write(("\n$ " + " ".join(cmd) + "\n").encode("utf-8", "replace"))
            log.flush()
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            with self.lock:
                self._procs[batch_id] = proc
            code = None
            try:
                if proc.stdout is not None:
                    for line in proc.stdout:
                        if cancel.is_set():
                            try:
                                proc.terminate()
                            except OSError:
                                pass
                            raise BatchCancelled
                        if on_progress and line.startswith("out_time_us="):
                            try:
                                us = int(line.split("=", 1)[1].strip())
                            except ValueError:
                                continue
                            if us >= 0 and duration > 0:
                                on_progress(min(1.0, us / 1e6 / duration))
                code = proc.wait()
            finally:
                with self.lock:
                    if self._procs.get(batch_id) is proc:
                        self._procs.pop(batch_id, None)
            if cancel.is_set():
                raise BatchCancelled
            if code != 0:
                try:
                    tail = log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
                except OSError:
                    tail = ""
                raise RuntimeError(f"ffmpeg 失败（退出码 {code}）：{tail.strip()}")

    def _transcode(self, src: Path, out: Path, start: float, duration: float, height: int, fps: float, cuts: list[float], batch_id: str, cancel: threading.Event) -> None:
        ff = ffmpeg_bin()
        enc = encoders.pick(ff, settings.encoder, 18)
        if enc == encoders.SOFTWARE:
            # speed matters more than the last few percent of compression for this intermediate copy
            enc_args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
        else:
            enc_args = encoders.quality_args(enc, 18)
        vf = f"scale=-2:{int(height)}:flags=lanczos,fps={fps:g},setsar=1"
        cmd = [
            ff, "-hide_banner", "-loglevel", "error", "-nostats",
            "-progress", "pipe:1",
            "-y",
            "-ss", f"{start:.3f}",
            "-i", str(src),
            "-t", f"{duration:.3f}",
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", vf,
            *enc_args,
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
        ]
        if cuts:
            # exact keyframes on the cut points, so the copy split below starts each segment on a keyframe
            cmd += ["-force_key_frames", ",".join(f"{t:.3f}" for t in cuts)]
        cmd.append(str(out))
        last = [0.0]

        def prog(frac: float) -> None:
            now = time.time()
            if now - last[0] >= 0.5 or frac >= 1.0:
                last[0] = now
                self._update(batch_id, progress=round(0.005 + 0.115 * frac, 4), substage="transcode")

        self._run_proc(cmd, batch_id, cancel, duration, prog)

    def _split(self, full: Path, seg_dir: Path, cuts: list[float], batch_id: str, cancel: threading.Event) -> None:
        ff = ffmpeg_bin()
        pattern = str(seg_dir / "seg_%03d.mp4")
        cmd = [
            ff, "-hide_banner", "-loglevel", "error", "-nostats",
            "-y", "-i", str(full),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-c", "copy",
            "-f", "segment", "-segment_times", ",".join(f"{t:.3f}" for t in cuts),
            "-reset_timestamps", "1",
            "-segment_format", "mp4",
            pattern,
        ]
        self._run_proc(cmd, batch_id, cancel, 0.0, None)

    # --------------------------------------------------------------- merge / rebuild
    def _rebuild(self, batch_id: str, full: Path, segments: list[dict], base: dict, cancel: threading.Event) -> dict:
        from .pipeline import JobSettings, run

        bdir = self.dir(batch_id)
        work = bdir / "work"
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        full_meta = probe(full)
        fps = float(full_meta["fps"])
        full_n = int(full_meta["n_frames"])

        dets: list = []
        shuttle_parts: list[np.ndarray] = []
        sims: list[np.ndarray] = []
        diffs: list[np.ndarray] = []
        stimes: list[np.ndarray] = []
        sdbs: list[np.ndarray] = []
        bg_src: Path | None = None
        frame_offset = 0
        want_shuttle = bool(base.get("shuttle", True))
        seg_dirs = [self.store.dir(seg["job_id"]) for seg in segments]

        # first count how many frames the segments really hold, bounded by the transcoded video
        all_dets_per_seg = []
        total_frames = 0
        for sd in seg_dirs:
            dp = sd / "detections.pkl"
            if not dp.exists():
                raise RuntimeError("分段缓存缺少 detections.pkl，无法合并")
            with open(dp, "rb") as fh:
                d = pickle.load(fh)
            all_dets_per_seg.append(d)
            total_frames += len(d)
        target = min(full_n, total_frames)
        if target <= 0:
            raise RuntimeError("分段没有产生可合并的帧")

        remaining = target
        for i, (sd, d) in enumerate(zip(seg_dirs, all_dets_per_seg)):
            take = min(len(d), remaining)
            if take <= 0:
                break
            dets.extend(d[:take])
            # shuttle
            if want_shuttle:
                sp = sd / "shuttle.npy"
                if not sp.exists():
                    raise RuntimeError("分段缓存缺少 shuttle.npy（羽毛球追踪未完成），无法合并")
                sh = np.load(sp)
                shuttle_parts.append(sh[:take])
            # camera cut scan: likeness / frame difference; the first diff of a segment is not a cut
            tkp = sd / "takes.npz"
            if tkp.exists():
                tk = np.load(tkp)
                sim = np.asarray(tk["sim"])[:take]
                dif = np.asarray(tk["diff"])[:take].copy()
                if i > 0 and len(dif):
                    dif[0] = 0.0
                sims.append(sim)
                diffs.append(dif)
            # sharp sounds: their times are relative to each segment, shift by the global frame offset
            sop = sd / "sounds.npz"
            if sop.exists():
                so = np.load(sop)
                stimes.append(np.asarray(so["times"]) + frame_offset / fps)
                sdbs.append(np.asarray(so["db"]))
            if bg_src is None and (sd / "background.jpg").exists():
                bg_src = sd / "background.jpg"
            frame_offset += take
            remaining -= take

        if not dets:
            raise RuntimeError("分段缓存为空，无法合并")
        # write the stitched caches exactly where pipeline.analyse looks for them
        with open(work / "detections.pkl", "wb") as fh:
            pickle.dump(dets, fh)
        if want_shuttle and shuttle_parts:
            np.save(work / "shuttle.npy", np.concatenate(shuttle_parts, axis=0)[: len(dets)])
        if sims:
            from .takes import SCAN_VERSION

            n = len(dets)
            np.savez_compressed(
                work / "takes.npz",
                sim=np.concatenate(sims)[:n],
                diff=np.concatenate(diffs)[:n],
                version=np.array(SCAN_VERSION),
            )
        if stimes:
            dur = n / fps
            times = np.concatenate(stimes)
            dbs = np.concatenate(sdbs)
            keep = (times >= 0) & (times < dur)
            np.savez_compressed(work / "sounds.npz", times=times[keep], db=dbs[keep])
        if bg_src is not None:
            shutil.copyfile(bg_src, work / "background.jpg")
        (work / "cache_key.json").write_text(
            json.dumps({"trim": None, "pose_model": settings.pose_model, "steady": None}), encoding="utf-8"
        )

        # let the regular pipeline rebuild tracking, rallies, score, coaching and draw the ONE merged HUD
        last = [0.0]
        base_progress = 0.88
        span = 0.11
        # fractions of the rebuild (detect and shuttle come from caches and finish almost at once; the
        # zoomed detection + tracking + HUD render take the rest)
        stage_weights = {
            "detect": (0.0, 0.08),
            "shuttle": (0.08, 0.12),
            "track": (0.20, 0.20),
            "render": (0.40, 0.60),
        }

        def prog(stage: str, frac: float) -> None:
            if cancel.is_set():
                raise BatchCancelled
            start, weight = stage_weights.get(stage, (0.0, 1.0))
            whole = start + weight * float(frac)
            now = time.time()
            if now - last[0] >= 0.5 or frac >= 1.0:
                last[0] = now
                self._update(
                    batch_id,
                    progress=round(base_progress + span * whole, 4),
                    substage=stage,
                )

        self._update(batch_id, progress=base_progress, substage="rebuild", status="merging", stage="merging")
        token = CancelToken()

        def watch() -> None:
            while not token.cancelled:
                if cancel.is_set():
                    token.cancel()
                    return
                time.sleep(0.2)

        threading.Thread(target=watch, daemon=True, name="nitobad-batch-cancel").start()
        try:
            with cancellable(token):
                stats = run(
                    full,
                    work,
                    JobSettings.from_dict(base),
                    progress=prog,
                    render=True,
                    measure=False,
                    zoom=True,
                )
        except Cancelled:
            raise BatchCancelled
        except BatchCancelled:
            raise BatchCancelled
        self._update(batch_id, progress=0.995, substage="finalize")
        out_mp4 = work / "output.mp4"
        st_json = work / "stats.json"
        if not out_mp4.exists():
            raise RuntimeError("整场重建完成但没有生成 HUD 视频")
        merged = bdir / "merged.mp4"
        if merged.exists():
            merged.unlink()
        shutil.move(str(out_mp4), str(merged))
        if st_json.exists():
            shutil.move(str(st_json), str(bdir / "merged_stats.json"))
        ev = stats.get("events") or {}
        return {
            "video": "merged.mp4",
            "stats": "merged_stats.json",
            "width": stats.get("width"),
            "height": stats.get("height"),
            "fps": stats.get("fps"),
            "n_frames": stats.get("n_frames"),
            "duration_s": stats.get("duration_s"),
            "score": ev.get("score_end"),
            "rallies": ev.get("rally_count"),
            "shots": ev.get("shots_total"),
            "render_s": (stats.get("timings") or {}).get("render_s"),
            "analyse_s": (stats.get("timings") or {}).get("analyse_s"),
        }

    @staticmethod
    def _fmt(t: float) -> str:
        t = max(0.0, float(t))
        m, s = divmod(int(round(t)), 60)
        return f"{m:02d}:{s:02d}"
