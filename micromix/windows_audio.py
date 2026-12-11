"""WASAPI routing through a user-installed VB-CABLE on Windows."""

from collections import Counter, deque
from contextlib import suppress
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import monotonic

import miniaudio
import numpy as np


RATE = 48_000
CLIP_CHUNK = 2_048
MIC_BACKLOG = RATE // 10
_router = None
sd = None


@dataclass(frozen=True)
class Device:
    index: int
    name: str
    channels: int


def _load_portaudio():
    global sd
    if sd is None:
        # WASAPI COM initialization and termination both belong to the audio worker.
        try:
            import sounddevice
        except (ImportError, OSError) as error:
            raise RuntimeError("No se pudo cargar PortAudio en Windows.") from error
        if not sounddevice._initialized:
            try:
                sounddevice._initialize()
            except sounddevice.PortAudioError as error:
                raise RuntimeError("No se pudo iniciar el audio de Windows.") from error
        sd = sounddevice


def _devices(direction):
    _load_portaudio()
    try:
        wasapi = next(api for api in sd.query_hostapis() if "WASAPI" in api["name"])
        default = wasapi[f"default_{direction}_device"]
        devices = []
        for index in sorted(wasapi["devices"], key=lambda index: index != default):
            info = sd.query_devices(index)
            channels = min(2, info[f"max_{direction}_channels"])
            if channels > 0:
                devices.append(Device(index, info["name"], channels))
    except (StopIteration, sd.PortAudioError, UnicodeError) as error:
        raise RuntimeError("Windows no pudo acceder a los dispositivos de audio WASAPI.") from error
    return devices


def _is_cable(device):
    name = device.name.casefold()
    return name.startswith(("cable input", "cable output")) or (
        "cable" in name and "vb-audio" in name
    )


def _physical_devices(direction):
    devices = _devices(direction)
    return [device for device in devices if not _is_cable(device)]


def _labels(devices):
    duplicates = Counter(device.name for device in devices)
    return [
        (str(device.index), f"{device.name} ({device.index})" if duplicates[device.name] > 1 else device.name)
        for device in devices
    ]


def refresh_devices():
    if _router is not None:
        raise RuntimeError("Desconectá el micrófono virtual antes de actualizar los dispositivos.")
    # PortAudio caches the device list until the host APIs are reinitialized.
    shutdown()
    _load_portaudio()


def shutdown():
    global sd
    if sd is not None:
        try:
            sd._terminate()
        except sd.PortAudioError as error:
            raise RuntimeError("No se pudo cerrar el audio de Windows.") from error
        sd = None


def list_microphones():
    return _labels(_physical_devices("input"))


def default_microphone():
    devices = list_microphones()
    return devices[0][0] if devices else None


def list_monitors():
    return _labels(_physical_devices("output"))


def _output_stream(device, callback):
    return sd.OutputStream(
        device=device.index,
        samplerate=RATE,
        channels=device.channels,
        dtype="float32",
        latency="low",
        extra_settings=sd.WasapiSettings(auto_convert=True),
        callback=callback,
    )


def _close_stream(stream):
    if stream is not None:
        with suppress(sd.PortAudioError):
            stream.abort()
        with suppress(sd.PortAudioError):
            stream.close()


def _stream_is_active(stream):
    if stream is not None:
        with suppress(sd.PortAudioError):
            return stream.active
    return False


class SampleBuffer:
    """Pass chunks between the device callbacks and the decoder worker."""

    def __init__(self):
        self._lock = Lock()
        self._chunks = deque()
        self._frames = 0

    def __len__(self):
        with self._lock:
            return self._frames

    def write(self, samples, max_frames=None):
        with self._lock:
            self._chunks.append(samples)
            self._frames += len(samples)
            if max_frames is not None:
                # The microphone and VB-CABLE have independent clocks. Limit latency drift.
                while self._frames > max_frames and len(self._chunks) > 1:
                    self._frames -= len(self._chunks.popleft())

    def add_to(self, output, gain):
        written = 0
        with self._lock:
            while written < len(output) and self._chunks:
                samples = self._chunks[0]
                count = min(len(output) - written, len(samples))
                block = samples[:count]
                if output.shape[1] == 1 and block.shape[1] == 2:
                    block = block.mean(axis=1, keepdims=True)
                output[written:written + count] += block * gain
                written += count
                self._frames -= count
                if count == len(samples):
                    self._chunks.popleft()
                else:
                    self._chunks[0] = samples[count:]
        return written


class VirtualRoute:
    def __init__(self, device):
        self.mic = None
        self.clip = None
        self.stream = None
        try:
            self.stream = _output_stream(device, self._render)
            self.stream.start()
        except sd.PortAudioError as error:
            _close_stream(self.stream)
            raise RuntimeError("No se pudo abrir CABLE Input. Revisá que esté habilitado en Windows.") from error

    def _render(self, output, frames, timing, status):
        output.fill(0)
        mic, clip = self.mic, self.clip
        if mic is not None:
            mic.buffer.add_to(output, mic.volume)
        if clip is not None:
            clip.add_to(output, timing)
        np.clip(output, -1, 1, out=output)

    def stop(self):
        global _router
        if self.clip is not None:
            self.clip.stop()
        if self.mic is not None:
            self.mic.stop()
        _close_stream(self.stream)
        self.stream = None
        if _router is self:
            _router = None


def setup_virtual():
    global _router
    if _router is not None:
        return _router
    cables = [item for item in _devices("output") if _is_cable(item)]
    cable = next((item for item in cables if item.name.casefold().startswith("cable input")), None)
    if cable is None and cables:
        cable = cables[0]
    if cable is None:
        raise RuntimeError("Instalá VB-CABLE, reiniciá Windows y actualizá los dispositivos.")
    _router = VirtualRoute(cable)
    return _router


def _active_route():
    if _router is None or not _stream_is_active(_router.stream):
        raise RuntimeError("Conectá el micrófono virtual para enviar audio.")
    return _router


class Microphone:
    def __init__(self, route, device, volume):
        self.route = route
        self.volume = volume
        self.buffer = SampleBuffer()
        self.stream = None
        try:
            self.stream = sd.InputStream(
                device=device.index,
                samplerate=RATE,
                channels=device.channels,
                dtype="float32",
                latency="low",
                extra_settings=sd.WasapiSettings(auto_convert=True),
                callback=self._capture,
            )
            self.stream.start()
        except sd.PortAudioError as error:
            _close_stream(self.stream)
            raise RuntimeError("No se pudo abrir el micrófono. Revisá el dispositivo y sus permisos en Windows.") from error

    def _capture(self, samples, frames, timing, status):
        self.buffer.write(samples.copy(), max_frames=MIC_BACKLOG)

    def set_volume(self, volume):
        self.volume = volume

    def is_playing(self):
        return _stream_is_active(self.stream)

    def stop(self):
        if self.route.mic is self:
            self.route.mic = None
        _close_stream(self.stream)
        self.stream = None


def start_microphone(mic_id, volume):
    route = _active_route()
    device = next((item for item in _physical_devices("input") if str(item.index) == mic_id), None)
    if device is None:
        raise RuntimeError("El micrófono elegido ya no está disponible. Actualizá los dispositivos.")
    if route.mic is not None:
        route.mic.stop()
    route.mic = Microphone(route, device, volume)
    return route.mic


class Clip:
    def __init__(self, route, path, volume, monitor):
        self.route = route
        self.volume = volume
        self.buffer = SampleBuffer()
        self.monitor_buffer = SampleBuffer() if monitor is not None else None
        self.monitor_stream = None
        self._ended = Event()
        self._cancelled = Event()
        self._error = None
        self._tail = 0.0
        self._monitor_tail = 0.0

        try:
            self._decoder = miniaudio.stream_file(
                path, output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=2, sample_rate=RATE, frames_to_read=CLIP_CHUNK,
            )
        except (miniaudio.DecodeError, OSError) as error:
            raise RuntimeError("No se pudo abrir el audio. Comprobá que el archivo siga disponible y tenga un formato compatible.") from error

        try:
            self._publish(next(self._decoder))
            if monitor is not None:
                self.monitor_stream = _output_stream(monitor, self._render_monitor)
                self.monitor_stream.start()
        except (sd.PortAudioError, StopIteration, miniaudio.DecodeError, OSError) as error:
            _close_stream(self.monitor_stream)
            self._decoder.close()
            if isinstance(error, sd.PortAudioError):
                message = "No se pudo abrir la salida de escucha elegida."
            else:
                message = "El archivo no contiene audio que se pueda reproducir."
            raise RuntimeError(message) from error

        self._worker = Thread(target=self._decode, daemon=True, name="Soundpanel audio")
        self._worker.start()

    def _publish(self, samples):
        pcm = np.frombuffer(samples, dtype=np.float32).reshape(-1, 2)
        self.buffer.write(pcm)
        if self.monitor_buffer is not None:
            self.monitor_buffer.write(pcm)

    def _decode(self):
        buffers = (self.buffer,) if self.monitor_buffer is None else (self.buffer, self.monitor_buffer)
        try:
            for samples in self._decoder:
                while any(len(buffer) >= CLIP_CHUNK * 6 for buffer in buffers):
                    if self._cancelled.wait(0.015):
                        return
                if self._cancelled.is_set():
                    return
                self._publish(samples)
        except (miniaudio.DecodeError, OSError) as error:
            self._error = error
        finally:
            self._decoder.close()
            self._ended.set()

    @staticmethod
    def _buffer_end(timing, frames):
        delay = max(0, timing.outputBufferDacTime - timing.currentTime)
        return monotonic() + delay + frames / RATE

    def add_to(self, output, timing):
        if not self._cancelled.is_set():
            count = self.buffer.add_to(output, self.volume)
            if count:
                self._tail = self._buffer_end(timing, count)

    def _render_monitor(self, output, frames, timing, status):
        output.fill(0)
        if not self._cancelled.is_set():
            count = self.monitor_buffer.add_to(output, self.volume)
            if count:
                self._monitor_tail = self._buffer_end(timing, count)
            np.clip(output, -1, 1, out=output)

    def set_volume(self, volume):
        self.volume = volume

    def is_playing(self):
        if self._cancelled.is_set():
            return False
        if self._error is not None:
            raise RuntimeError("El archivo de audio no se pudo leer hasta el final.") from self._error
        _active_route()
        if self.monitor_stream is not None and not _stream_is_active(self.monitor_stream):
            raise RuntimeError("Se desconectó la salida de escucha.")
        monitor_pending = self.monitor_buffer is not None and len(self.monitor_buffer) > 0
        if not self._ended.is_set() or len(self.buffer) or monitor_pending:
            return True
        return monotonic() < max(self._tail, self._monitor_tail)

    def stop(self):
        self._cancelled.set()
        if self.route.clip is self:
            self.route.clip = None
        _close_stream(self.monitor_stream)
        self.monitor_stream = None
        self._worker.join(timeout=0.1)


def play_clip(path, volume, monitor, monitor_device=None):
    route = _active_route()
    device = None
    if monitor:
        headphones = _physical_devices("output")
        default = headphones[0] if headphones else None
        if monitor_device is None:
            device = default
        else:
            device = next((item for item in headphones if str(item.index) == monitor_device), None)
        if device is None:
            raise RuntimeError("No se encontró la salida de escucha. Elegí unos auriculares o desactivá la escucha local.")
    if route.clip is not None:
        route.clip.stop()
    route.clip = Clip(route, str(path), volume, device)
    return route.clip
