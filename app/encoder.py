"""Encode themed storyboard pages as a 30 fps H.264 MP4 on Windows."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FPS = 30


def find_ffmpeg():
    """Use the bundled copy, a system installation, or a local imageio-ffmpeg runtime."""
    bundled = HERE / "tools" / "ffmpeg.exe"
    if bundled.is_file():
        return bundled
    installed = shutil.which("ffmpeg.exe")
    if installed:
        return Path(installed)
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        executable = Path(get_ffmpeg_exe())
        if executable.is_file():
            return executable
    except (ImportError, RuntimeError, OSError):
        pass
    raise RuntimeError("找不到 FFmpeg。请把 ffmpeg.exe 放到 app/tools，或安装 imageio-ffmpeg。")


def _compile(folder):
    binary = HERE / 'tools' / 'Render.exe'
    if binary.is_file():
        return binary
    compiler = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not compiler.is_file():
        raise RuntimeError("需要 Windows 64 位的 .NET Framework 4.8 来合成视频。")
    renderer = folder / "Render.exe"
    result = subprocess.run(
        [compiler, "/nologo", "/utf8output", "/target:exe", "/platform:x64", "/unsafe", "/optimize+",
         "/reference:System.Drawing.dll", "/out:" + str(renderer), HERE / "Render.cs"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=HIDDEN,
    )
    if result.returncode:
        raise RuntimeError("视频渲染器编译失败。\n" + result.stdout.decode("utf-8", "replace")[-1200:])
    return renderer


def _source(path):
    file = Path(path).resolve()
    if not file.is_file():
        raise FileNotFoundError("找不到素材 " + str(file))
    return str(file)


def _timeline(frames):
    if not frames:
        raise ValueError("请先添加照片。")
    lines, count = [], 0
    for i, frame in enumerate(frames):
        duration = frame["duration"]
        enter = frame["transition"]
        leave = frames[i + 1]["transition"] if i + 1 < len(frames) else 0
        if (any(type(n) is not int for n in (duration, enter, leave))
                or duration <= 0 or min(enter, leave) < 0 or enter + leave > duration
                or (not i and enter)):
            raise ValueError(f"第 {i+1} 页的帧数或转场长度不正确。")
        overlay = frame.get("overlay")
        x, y = (int(frame["x"]), int(frame["y"])) if overlay else (0, 0)
        theme = frame.get("theme", "journal")
        if theme not in ("journal", "film", "editorial"):
            raise ValueError(f"第 {i+1} 页的模板名称无效。")
        row = (duration, enter, leave, x, y, _source(frame["bg"]), _source(overlay) if overlay else "", theme)
        lines.append("\t".join(map(str, row)))
        count += duration - leave
    return "\n".join(lines), count


def _command(destination, count, music, quality, offset=0, credit=''):
    if quality not in ("1080p", "720p"):
        raise ValueError("请选择 1080p 或 720p。")
    size = "1920:1080" if quality == "1080p" else "1280:720"
    video_filter = (f"scale={size}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                    "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")
    args = [find_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
            "-f", "rawvideo", "-pix_fmt", "bgra", "-s", "1920x1080", "-framerate", str(FPS),
            "-i", "pipe:0"]
    if music:
        # Timing in samples avoids accumulating float rounding when looping a short song.
        samples = count * (44100 // FPS)
        fade = min(44100 * 2, samples // 3)
        start = max(0,round(offset*44100))
        audio_filter = (f"aresample=44100,atrim=start_sample={start}:end_sample={start+samples},asetpts=N/SR/TB,"
                        f"volume=-1.6dB,afade=t=in:ns={min(17640,samples//5)},afade=t=out:ss={samples-fade}:ns={fade}")
        args += ["-protocol_whitelist", "file", "-stream_loop", "-1", "-i", _source(music),
                 "-map", "0:v:0", "-map", "1:a:0",
                 "-af", audio_filter, "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "224k"]
    else:
        args += ["-map", "0:v:0", "-an"]
    args += ["-map_metadata", "-1", "-map_chapters", "-1"]
    if credit:
        args += ["-metadata", "comment="+credit]
    args += ["-vf", video_filter,
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
             "-c:v", "libx264", "-threads", "7", "-preset", "veryfast", "-crf",
             "21" if quality == "1080p" else "24", "-profile:v", "high", "-level:v", "4.1",
             "-g", "60", "-t", f"{count / FPS:.8f}", "-movflags", "+faststart", destination]
    return args


def _run(renderer, timeline, args, total, progress):
    # Pass the OS pipe directly to FFmpeg. Python never copies full-resolution frames.
    with tempfile.TemporaryFile() as log:
        source = subprocess.Popen([renderer, timeline], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, creationflags=HIDDEN)
        writer = None
        error = []
        completed = 0
        try:
            writer = subprocess.Popen(args, stdin=source.stdout, stderr=log,
                                      stdout=subprocess.DEVNULL, creationflags=HIDDEN)
            source.stdout.close()
            for line in source.stderr:
                # Console streams on Windows can silently ignore a closed pipe.
                if writer.poll() not in (None, 0):
                    if source.poll() is None:
                        source.kill()
                    break
                value = line.decode("utf-8", "replace").strip()
                if value.isdigit():
                    completed = int(value)
                    if progress:
                        progress(.99 * completed / total)
                else:
                    error.append(value)
            source.wait()
            writer.wait(timeout=120)
            if writer.returncode:
                log.seek(0)
                detail = log.read().decode("utf-8", "replace").strip()
                if not error or "pipe" not in detail.lower():
                    raise RuntimeError("视频编码失败。\n" + detail[-1200:])
            if source.returncode or completed != total or writer.returncode:
                raise RuntimeError(f"视频渲染失败，已完成 {completed}/{total} 帧。\n" + "\n".join(error))
        finally:
            for process in (writer, source):
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait()
            source.stdout.close()
            source.stderr.close()


def encode(frames, output, music=None, quality="1080p", progress=None, offset=0, credit=''):
    """Render a timeline. duration includes both overlaps, transition overlaps the prior page.

    Each frame may select a motion style via theme: journal (default), film or editorial.
    """
    manifest, count = _timeline(list(frames))
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError("成片已存在，请换一个文件名。" + output.name)
    if progress:
        progress(0.0)
    # Only publish the completed file. An interrupted run cannot leave a broken MP4.
    with tempfile.TemporaryDirectory(prefix=".render-", dir=output.parent) as directory:
        folder = Path(directory)
        timeline = folder / "pages.tsv"
        timeline.write_text(manifest, encoding="utf-8")
        movie = folder / "movie.mp4"
        command = _command(movie, count, music, quality, offset, credit)
        _run(_compile(folder), timeline, command, count, progress)
        movie.rename(output)
    if progress:
        progress(1.0)
    return output
