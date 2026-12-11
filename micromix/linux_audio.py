"""Audio routing for PulseAudio and the PipeWire PulseAudio server."""

from __future__ import annotations

from array import array
from contextlib import suppress
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from threading import Event, Thread


VIRTUAL_SINK = "soundpanel_overpass"
VIRTUAL_SOURCE = "soundpanel_overpass_input"
DISPLAY_NAME = "Soundpanel Overpass"
_RATE = 48000
_CHANNELS = 2
_BLOCK_BYTES = _RATE // 50 * _CHANNELS * 4  # 20 ms of interleaved float32 PCM.
_PULSE_ENV = {**os.environ, "LC_ALL": "C.UTF-8"}


def _pactl(*args: str) -> str:
    try:
        result = subprocess.run(
            ["pactl", *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=_PULSE_ENV,
            timeout=3,
            check=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Falta pactl. Instalá las herramientas de PulseAudio.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("El servidor de audio tardó demasiado en responder.") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip()
        raise RuntimeError(f"No se pudo configurar el audio de Linux. {detail}") from exc
    return result.stdout.strip()


def _devices(kind: str) -> list[tuple[str, str]]:
    # The readable listing works with PulseAudio versions predating JSON output.
    heading = "Sink" if kind == "sinks" else "Source"
    devices = []
    sections = re.split(rf"(?m)^{heading} #\d+\s*$", _pactl("list", kind))
    for section in sections[1:]:
        name = re.search(r"(?m)^[ \t]+Name:[ \t]+(.+)$", section)
        description = re.search(r"(?m)^[ \t]+Description:[ \t]+(.+)$", section)
        if name:
            device = name.group(1).strip()
            label = description.group(1).strip() if description else device
            devices.append((device, label))
    return devices


def _defaults() -> dict[str, str]:
    info = _pactl("info")
    return dict(re.findall(r"(?m)^Default (Sink|Source):[ \t]+(.+)$", info))


def _is_virtual_source(name: str) -> bool:
    return name == VIRTUAL_SOURCE or name == VIRTUAL_SINK + ".monitor"


class _VirtualDevices:
    def __init__(self) -> None:
        self._modules: list[str] = []

    def load(self, module: str, *args: str) -> None:
        module_id = _pactl("load-module", module, *args)
        if not module_id.isdecimal():
            raise RuntimeError(f"El servidor de audio no devolvió el identificador de {module}.")
        self._modules.append(module_id)

    def stop(self) -> None:
        while self._modules:
            with suppress(RuntimeError):
                _pactl("unload-module", self._modules.pop())


def setup_virtual() -> _VirtualDevices:
    """Expose the sink's mix as a selectable recording source."""
    if not shutil.which("pacat"):
        raise RuntimeError("Falta pacat. Instalá las herramientas de PulseAudio.")

    defaults = _defaults()
    sinks = dict(_devices("sinks"))
    sources = dict(_devices("sources"))
    virtual = _VirtualDevices()
    try:
        if VIRTUAL_SINK not in sinks:
            virtual.load(
                "module-null-sink",
                f"sink_name={VIRTUAL_SINK}",
                f"rate={_RATE}",
                f"channels={_CHANNELS}",
                f"sink_properties='device.description=\"{DISPLAY_NAME} (mezcla)\" priority.session=1'",
            )
        if VIRTUAL_SOURCE not in sources:
            virtual.load(
                "module-remap-source",
                f"master={VIRTUAL_SINK}.monitor",
                f"source_name={VIRTUAL_SOURCE}",
                f"source_properties='device.description=\"{DISPLAY_NAME}\" priority.session=1'",
            )

        current = _defaults()
        if current.get("Sink") == VIRTUAL_SINK and defaults.get("Sink") not in (None, VIRTUAL_SINK):
            previous_sink = defaults["Sink"]
            if previous_sink in dict(_devices("sinks")):
                _pactl("set-default-sink", previous_sink)
        previous_source = defaults.get("Source", "")
        if _is_virtual_source(current.get("Source", "")) and not _is_virtual_source(previous_source):
            if previous_source in dict(_devices("sources")):
                _pactl("set-default-source", previous_source)
    except Exception:
        virtual.stop()
        raise
    return virtual


def list_microphones() -> list[tuple[str, str]]:
    return [
        (name, label)
        for name, label in _devices("sources")
        if name != VIRTUAL_SOURCE and not name.endswith(".monitor")
    ]


def default_microphone() -> str | None:
    configured = _defaults().get("Source")
    available = dict(list_microphones())
    return configured if configured in available else next(iter(available), None)


def list_monitors() -> list[tuple[str, str]]:
    return [(name, label) for name, label in _devices("sinks") if name != VIRTUAL_SINK]


def _pacat(direction: str, device: str, stream: str) -> list[str]:
    return [
        "pacat",
        f"--{direction}",
        f"--device={device}",
        f"--client-name={DISPLAY_NAME}",
        f"--stream-name={stream}",
        "--raw",
        "--format=float32le",
        f"--rate={_RATE}",
        f"--channels={_CHANNELS}",
        "--latency-msec=50",
        "--process-time-msec=20",
        "--property=node.dont-reconnect=true",
    ]


class _AudioJob:
    """Copy PCM between child processes and apply gain to each new block."""

    def __init__(self, source: list[str], outputs: list[list[str]], volume: float) -> None:
        self._stop = Event()
        self._children = []
        self._logs = []
        self.error: str | None = None
        self.set_volume(volume)
        try:
            self._source = self._spawn(source, subprocess.DEVNULL, subprocess.PIPE)
            self._outputs = [self._spawn(command, subprocess.PIPE, subprocess.DEVNULL) for command in outputs]
        except OSError as exc:
            self._release()
            raise RuntimeError(f"No se pudo iniciar la transmisión de audio. {exc}") from exc
        self._thread = Thread(target=self._copy, name="Soundpanel Overpass audio", daemon=True)
        self._thread.start()

    def _spawn(self, command: list[str], stdin: int, stdout: int) -> subprocess.Popen:
        log = tempfile.TemporaryFile()
        self._logs.append(log)
        process = subprocess.Popen(command, stdin=stdin, stdout=stdout, stderr=log)
        self._children.append(process)
        return process

    def _kill_children(self) -> None:
        for child in self._children:
            with suppress(OSError):
                child.kill()

    def _release(self) -> None:
        self._kill_children()
        for child in self._children:
            for pipe in (child.stdin, child.stdout):
                if pipe:
                    with suppress(OSError):
                        pipe.close()
            child.wait()
        for log in self._logs:
            log.close()

    def _read_error(self) -> str:
        for child, log in zip(self._children, self._logs):
            if child.poll() not in (None, 0):
                log.seek(0)
                detail = log.read(4096).decode("utf-8", errors="replace").strip()
                if detail:
                    return detail.splitlines()[0]
        return "La transmisión se interrumpió o el archivo no se pudo reproducir."

    def _copy(self) -> None:
        try:
            while not self._stop.is_set():
                data = self._source.stdout.read(_BLOCK_BYTES)
                if not data:
                    break
                gain = self._volume
                if gain != 1.0:
                    samples = array("f")
                    samples.frombytes(data)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    samples = array("f", (sample * gain for sample in samples))
                    if sys.byteorder != "little":
                        samples.byteswap()
                    data = samples.tobytes()
                for output in self._outputs:
                    output.stdin.write(data)
            for output in self._outputs:
                output.stdin.close()
            statuses = [child.wait() for child in self._children]
            if any(statuses) and not self._stop.is_set():
                self.error = self._read_error()
        except (OSError, ValueError):
            if not self._stop.is_set():
                self.error = self._read_error()
        finally:
            self._release()

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.5, float(volume)))

    def is_playing(self) -> bool:
        if self._thread.is_alive():
            return True
        if self.error:
            raise RuntimeError(self.error)
        return False

    def stop(self) -> None:
        self._stop.set()
        self._kill_children()
        self._thread.join(timeout=0.5)


def start_microphone(mic_id: str, volume: float) -> _AudioJob:
    if mic_id not in dict(list_microphones()):
        raise RuntimeError("El micrófono elegido ya no está disponible.")
    return _AudioJob(
        _pacat("record", mic_id, "Micrófono"),
        [_pacat("playback", VIRTUAL_SINK, "Voz para Discord")],
        volume,
    )


def play_clip(
    path: str, volume: float, monitor: bool, monitor_device: str | None = None
) -> _AudioJob:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Falta FFmpeg. Instalalo para reproducir archivos de audio.")
    file = Path(path).resolve()
    if not file.is_file():
        raise RuntimeError(f"No se encontró el archivo {file.name}.")
    decoder = [
        ffmpeg, "-nostdin", "-loglevel", "error", "-i", os.fspath(file), "-map", "0:a:0",
        "-ar", str(_RATE), "-ac", str(_CHANNELS), "-f", "f32le", "pipe:1",
    ]
    outputs = [_pacat("playback", VIRTUAL_SINK, "Audio para Discord")]
    if monitor:
        available = dict(list_monitors())
        default = _defaults().get("Sink")
        selected = monitor_device or (default if default in available else next(iter(available), None))
        if selected not in available:
            raise RuntimeError("No se encontró la salida elegida para escuchar el audio.")
        outputs.append(_pacat("playback", selected, "Escucha local"))
    return _AudioJob(decoder, outputs, volume)
