import os
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME


BG = "#11171b"
PANEL = "#192227"
FIELD = "#232f36"
TEXT = "#f3f7f7"
MUTED = "#acb9bd"
ACCENT = "#a8f9d2"
INK = "#11271d"
ERROR = "#ffb7aa"
CLIP_ONLY = "Solo clips (micrófono apagado)"


class Soundpanel:
    def __init__(self, root, backend, windows):
        self.root = root
        self.backend = backend
        self.windows = windows
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audio")
        self.pending = None
        self.closing = False
        self.backend_shutdown_started = False
        self.route = self.microphone = self.player = None
        self.paths = {}
        self.inputs = {}
        self.headphones = {}
        self.volume_dirty = False
        self.last_gains = None

        self.status = tk.StringVar(value="Buscando dispositivos…")
        self.connection = tk.StringVar(value="Desconectado")
        self.mic_choice = tk.StringVar()
        self.monitor_choice = tk.StringVar()
        self.monitor_on = tk.BooleanVar(value=False)
        self.voice_volume = tk.DoubleVar(value=85)
        self.clip_volume = tk.DoubleVar(value=70)
        self.voice_label = tk.StringVar(value="85 %")
        self.clip_label = tk.StringVar(value="70 %")
        self.root.title(APP_NAME)
        self.root.geometry("790x650")
        self.root.minsize(666, 595)
        self.root.configure(background=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._style()
        self._build()
        self._render()
        self.root.after(20, self.refresh_devices)
        self.root.after(40, self._tick)

    def _style(self):
        family = "Segoe UI" if self.windows else "DejaVu Sans"
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=PANEL, foreground=TEXT, font=(family, 10))
        style.configure("TFrame", background=PANEL)
        style.configure("TLabel", padding=0)
        style.configure("Section.TLabel", font=(family, 11, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Header.TFrame", background=BG)
        style.configure("Title.TLabel", background=BG, font=(family, 25, "bold"))
        style.configure("State.TLabel", background=BG, foreground=MUTED, font=(family, 10, "bold"))
        style.configure("Live.TLabel", background=BG, foreground=ACCENT, font=(family, 10, "bold"))
        style.configure("Footer.TLabel", background=BG, foreground=MUTED)
        style.configure("Error.TLabel", background=BG, foreground=ERROR)
        style.configure("TButton", background=FIELD, bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, padding=(11, 6))
        style.map("TButton", background=[("pressed", "#36454e"), ("active", "#304049")],
                  foreground=[("disabled", "#829096")])
        style.configure("Primary.TButton", background=ACCENT, foreground=INK,
                        bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                        font=(family, 10, "bold"))
        style.map("Primary.TButton", background=[("disabled", FIELD), ("pressed", "#83dcb0"), ("active", "#c1ffe0")],
                  foreground=[("disabled", "#829096")])
        style.configure("TCombobox", fieldbackground=FIELD, foreground=TEXT, arrowcolor=MUTED,
                        bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        style.configure("TCheckbutton", indicatorbackground=FIELD, indicatorforeground=INK)
        style.map("TCheckbutton", indicatorbackground=[("selected", ACCENT)])
        style.configure("Horizontal.TScale", background=ACCENT, troughcolor=FIELD,
                        bordercolor=PANEL, lightcolor=ACCENT, darkcolor=ACCENT)
        style.configure("Treeview", background=FIELD, fieldbackground=FIELD,
                        bordercolor=FIELD, foreground=TEXT, rowheight=28)
        style.configure("Treeview.Heading", background=PANEL, foreground=MUTED,
                        font=(family, 9, "bold"), bordercolor=PANEL)
        style.map("Treeview", background=[("selected", "#284f43")], foreground=[("selected", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#284f43")
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    def _build(self):
        page = ttk.Frame(self.root, style="Header.TFrame", padding=(23, 19, 23, 14))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)

        header = ttk.Frame(page, style="Header.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ttk.Label(header, text=APP_NAME, style="Title.TLabel").pack(side="left")
        self.state_label = ttk.Label(header, textvariable=self.connection, style="State.TLabel")
        self.state_label.pack(side="right", padx=(12, 0))
        ttk.Button(header, text="Configurar Discord", command=self.show_help).pack(side="right")

        routing = ttk.Frame(page, padding=(14, 11, 14, 13))
        routing.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        routing.columnconfigure(0, weight=1)
        ttk.Label(routing, text="Micrófono", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.mic_box = ttk.Combobox(routing, textvariable=self.mic_choice, state="readonly", height=12)
        self.mic_box.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        self.refresh_button = ttk.Button(routing, text="Actualizar", command=self.refresh_devices)
        self.refresh_button.grid(row=1, column=1, padx=(8, 0), pady=(5, 0))
        self.connect_button = ttk.Button(routing, text="Conectar", style="Primary.TButton", command=self.toggle_connection)
        self.connect_button.grid(row=1, column=2, padx=(8, 0), pady=(5, 0))
        input_name = "CABLE Output (VB-Audio Virtual Cable)" if self.windows else APP_NAME
        ttk.Label(routing, text=f"Entrada en Discord  ·  {input_name}",
                  style="Muted.TLabel").grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))

        clips = ttk.Frame(page, padding=(14, 11, 14, 12))
        clips.grid(row=2, column=0, sticky="nsew", pady=(0, 12))
        clips.columnconfigure(0, weight=1)
        clips.rowconfigure(1, weight=1)
        clip_header = ttk.Frame(clips)
        clip_header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(clip_header, text="Clips de audio", style="Section.TLabel").pack(side="left")
        self.remove_button = ttk.Button(clip_header, text="Quitar de la lista", command=self.remove)
        self.remove_button.pack(side="right")
        self.add_button = ttk.Button(clip_header, text="Agregar archivos…", command=self.add)
        self.add_button.pack(side="right", padx=(0, 8))
        self.clips = ttk.Treeview(clips, columns=("name", "folder"), show="headings", selectmode="browse", height=4)
        self.clips.heading("name", text="Archivo", anchor="w")
        self.clips.heading("folder", text="Carpeta", anchor="w")
        self.clips.column("name", width=275, minwidth=180)
        self.clips.column("folder", width=400, minwidth=180)
        self.clips.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(clips, orient="vertical", command=self.clips.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.clips.configure(yscrollcommand=scrollbar.set)
        self.clips.bind("<<TreeviewSelect>>", lambda event: self._render())
        self.clips.bind("<Double-1>", self._double_click)
        self.clips.bind("<Return>", lambda event: self.play())
        self.clips.bind("<Delete>", lambda event: self.remove())
        clip_actions = ttk.Frame(clips)
        clip_actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(9, 0))
        self.play_button = ttk.Button(clip_actions, text="Reproducir en Discord", style="Primary.TButton", command=self.play)
        self.play_button.pack(side="left")
        self.stop_button = ttk.Button(clip_actions, text="Detener", command=self.stop_playback)
        self.stop_button.pack(side="left", padx=(8, 0))

        levels = ttk.Frame(page, padding=(14, 10, 14, 11))
        levels.grid(row=3, column=0, sticky="ew")
        levels.columnconfigure(0, weight=1, uniform="volume")
        levels.columnconfigure(1, weight=1, uniform="volume")
        self._volume(levels, 0, "Volumen de voz", self.voice_volume, self.voice_label)
        self._volume(levels, 1, "Volumen del clip", self.clip_volume, self.clip_label)
        monitor = ttk.Frame(levels)
        monitor.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(7, 0))
        self.monitor_button = ttk.Checkbutton(monitor, text="Escuchar el clip en mis auriculares",
                                              variable=self.monitor_on, command=self._render)
        self.monitor_button.pack(side="left")
        self.monitor_box = ttk.Combobox(monitor, width=28, textvariable=self.monitor_choice, height=12)
        self.monitor_box.pack(side="right", fill="x", expand=True, padx=(12, 0))

        self.status_label = ttk.Label(page, textvariable=self.status, style="Footer.TLabel", wraplength=710)
        self.status_label.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        self.status_label.bind("<Configure>", lambda event: self.status_label.configure(wraplength=event.width))

    def _volume(self, parent, column, title, variable, label):
        section = ttk.Frame(parent)
        section.grid(row=0, column=column, sticky="ew", padx=(0, 11) if column == 0 else (11, 0))
        section.columnconfigure(0, weight=1)
        ttk.Label(section, text=title).grid(row=0, column=0, sticky="w")
        ttk.Label(section, textvariable=label, style="Muted.TLabel", width=6, anchor="e").grid(row=0, column=1)

        def changed(value):
            label.set(f"{round(float(value))} %")
            self.volume_dirty = True

        ttk.Scale(section, from_=0, to=100, variable=variable, command=changed).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))

    def _notice(self, message, error=False):
        self.status.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "Footer.TLabel")

    def _render(self):
        ready = self.pending is None and not self.closing
        selected = bool(self.clips.selection())
        connected = self.route is not None
        playing = self.player is not None
        self.connection.set("●  Conectado" if connected else "○  Desconectado")
        self.state_label.configure(style="Live.TLabel" if connected else "State.TLabel")
        self.connect_button.configure(text="Desconectar" if connected else "Conectar")
        for widget, enabled in (
            (self.connect_button, ready and (connected or bool(self.inputs))),
            (self.refresh_button, ready and not connected),
            (self.add_button, ready),
            (self.remove_button, ready and selected),
            (self.play_button, ready and connected and selected),
            (self.stop_button, ready and playing),
            (self.monitor_button, ready and not playing and bool(self.headphones)),
        ):
            widget.state(["!disabled"] if enabled else ["disabled"])
        self.mic_box.configure(state="readonly" if ready and not connected and self.inputs else "disabled")
        monitor_ready = ready and not playing and self.monitor_on.get() and bool(self.headphones)
        self.monitor_box.configure(state="readonly" if monitor_ready else "disabled")

    def _submit(self, operation, completion=None, error_context=None, busy=True):
        self.pending = (self.worker.submit(operation), completion, error_context)
        if busy:
            self._render()

    def _tick(self):
        if self.pending and self.pending[0].done():
            future, completion, error_context = self.pending
            self.pending = None
            try:
                result = future.result()
                if completion is not None:
                    completion(result)
            except Exception as error:
                message = f"{error_context}. {error}" if error_context else str(error)
                self._notice(message, error=True)
            self._render()
        if self.closing:
            if self.pending is None and self._finish_close():
                return
        elif self.pending is None:
            self._update_gains()
            if self.pending is None:
                self._check_microphone()
                if self.pending is None and self.player is not None:
                    self._check_playback()
        self.root.after(65, self._tick)

    @staticmethod
    def _labels(devices):
        labels = {}
        for key, name in devices:
            label = name
            suffix = 2
            while label in labels:
                label = f"{name} ({suffix})"
                suffix += 1
            labels[label] = key
        return labels

    @staticmethod
    def _preferred(choices, *ids):
        for key in ids:
            for label, device in choices.items():
                if device == key:
                    return label
        return next(iter(choices), "")

    def refresh_devices(self):
        if self.pending is not None or self.route is not None or self.closing:
            return
        self._notice("Buscando dispositivos…")

        def enumerate_devices():
            refresh = getattr(self.backend, "refresh_devices", None)
            if refresh is not None:
                refresh()
            return self.backend.list_microphones(), self.backend.default_microphone(), self.backend.list_monitors()

        def loaded(result):
            microphones, default, outputs = result
            old_mic = self.inputs.get(self.mic_choice.get())
            old_monitor = self.headphones.get(self.monitor_choice.get())
            keep_mic = self.mic_choice.get() in self.inputs
            self.inputs = self._labels(microphones)
            self.inputs[CLIP_ONLY] = None
            self.headphones = self._labels(outputs)
            self.mic_box.configure(values=tuple(self.inputs))
            preferred_mics = (old_mic, default) if keep_mic else ((default,) if default is not None else ())
            self.mic_choice.set(self._preferred(self.inputs, *preferred_mics))
            self.monitor_box.configure(values=tuple(self.headphones))
            self.monitor_choice.set(self._preferred(self.headphones, old_monitor))
            if not self.headphones:
                self.monitor_on.set(False)
            self._notice("Conectá la entrada virtual para enviar audio a Discord.")

        self._submit(enumerate_devices, loaded, "No se pudieron leer los dispositivos")

    def _gains(self):
        return self.voice_volume.get() / 100, self.clip_volume.get() / 100

    def toggle_connection(self):
        if self.pending is not None or self.closing:
            return
        if self.route is not None:
            self._disconnect()
            return
        mic_id = self.inputs.get(self.mic_choice.get())
        voice_gain, clip_gain = self._gains()

        def connect():
            route = self.backend.setup_virtual()
            try:
                mic = self.backend.start_microphone(mic_id, voice_gain) if mic_id is not None else None
            except Exception:
                route.stop()
                raise
            return route, mic

        def connected(result):
            self.route, self.microphone = result
            self.last_gains = voice_gain, clip_gain
            self._notice("Micrófono activo. Elegí un clip para reproducirlo." if self.microphone else
                         "Modo solo clips. Elegí un audio para reproducirlo.")

        self._notice("Conectando la entrada virtual…")
        self._submit(connect, connected, "No se pudo conectar")

    def _disconnect(self):
        handles = self.player, self.microphone, self.route

        def detach():
            messages = []
            for handle in handles:
                if handle is not None:
                    try:
                        handle.stop()
                    except Exception as error:
                        messages.append(str(error))
            return messages

        def detached(errors):
            self.route = self.microphone = self.player = None
            self.last_gains = None
            self._notice(" ".join(errors) if errors else "Entrada desconectada.", error=bool(errors))

        self._notice("Desconectando la entrada virtual…")
        self._submit(detach, detached, "No se pudo desconectar")

    def add(self):
        if self.pending is not None or self.closing:
            return
        patterns = "*.wav *.mp3 *.ogg *.flac"
        if not self.windows:
            patterns += " *.m4a *.aac *.opus *.aiff *.wma"
        chosen = filedialog.askopenfilenames(parent=self.root, title="Elegí los archivos de audio",
                                            filetypes=[("Archivos de audio", patterns), ("Todos los archivos", "*")])
        first = None
        for file in chosen:
            path = Path(file)
            key = os.path.normcase(str(path))
            if key not in self.paths:
                self.paths[key] = path
                self.clips.insert("", "end", iid=key, values=(path.name, str(path.parent)))
            if first is None:
                first = key
        if first is not None:
            self.clips.selection_set(first)
            self.clips.see(first)
        self._render()

    def remove(self):
        if self.pending is not None or self.closing:
            return
        for key in self.clips.selection():
            self.clips.delete(key)
            self.paths.pop(key, None)
        self._render()

    def _double_click(self, event):
        key = self.clips.identify_row(event.y)
        if key:
            self.clips.selection_set(key)
            self.play()

    def play(self):
        selection = self.clips.selection()
        if not selection or self.pending is not None or self.route is None or self.closing:
            return
        path = self.paths[selection[0]]
        if not path.is_file():
            self._notice("El archivo ya no está en esa carpeta. Volvé a agregarlo desde su ubicación actual.", error=True)
            return
        voice_gain, clip_gain = self._gains()
        monitor_id = self.headphones.get(self.monitor_choice.get())
        monitor = self.monitor_on.get() and monitor_id is not None
        previous = self.player
        self.player = None

        def play_clip():
            if previous is not None:
                previous.stop()
            return self.backend.play_clip(str(path), clip_gain, monitor, monitor_id)

        def playing(player):
            self.player = player
            previous_voice = self.last_gains[0] if self.last_gains else voice_gain
            self.last_gains = previous_voice, clip_gain
            self._notice(f"Reproduciendo · {path.name}")

        self._notice(f"Abriendo · {path.name}")
        self._submit(play_clip, playing, "No se pudo reproducir el archivo")

    def stop_playback(self):
        if self.player is None or self.pending is not None or self.closing:
            return
        player, self.player = self.player, None
        self._submit(player.stop, lambda result: self._notice("Reproducción detenida."),
                     "No se pudo detener el clip")

    def _check_playback(self):
        try:
            if self.player.is_playing():
                return
            if error := getattr(self.player, "error", None):
                raise RuntimeError(error)
        except Exception as error:
            player, self.player = self.player, None
            self._notice(str(error), error=True)
            self._submit(player.stop, error_context="No se pudo cerrar la reproducción")
        else:
            player, self.player = self.player, None
            self._submit(player.stop, lambda result: self._notice("Reproducción finalizada."),
                         "No se pudo cerrar la reproducción")

    def _check_microphone(self):
        is_playing = getattr(self.microphone, "is_playing", None)
        if is_playing is None:
            return
        try:
            if is_playing():
                return
            detail = getattr(self.microphone, "error", None)
        except Exception as error:
            detail = str(error)
        mic, self.microphone = self.microphone, None
        message = "Se interrumpió el micrófono. Desconectá y volvé a conectar para recuperarlo."
        self._notice(f"{message} {detail}" if detail else message, error=True)
        self._submit(mic.stop, error_context="No se pudo cerrar el micrófono")

    def _update_gains(self):
        if not self.volume_dirty or self.route is None:
            return
        self.volume_dirty = False
        voice_gain, clip_gain = self._gains()
        old_voice, old_clip = self.last_gains
        mic = self.microphone if voice_gain != old_voice else None
        player = self.player if clip_gain != old_clip else None
        self.last_gains = voice_gain, clip_gain
        if mic is None and player is None:
            return

        def adjust():
            if mic is not None:
                mic.set_volume(voice_gain)
            if player is not None:
                player.set_volume(clip_gain)

        self._submit(adjust, error_context="No se pudo cambiar el volumen", busy=False)

    def show_help(self):
        popup = tk.Toplevel(self.root)
        popup.title("Configurar Discord")
        popup.configure(background=BG)
        popup.transient(self.root)
        pane = ttk.Frame(popup, padding=18)
        pane.pack(fill="both", expand=True)
        if self.windows:
            steps = (
                "1. Instalá VB-CABLE desde VB-Audio y reiniciá Windows.",
                "2. En Soundpanel Overpass, elegí tu micrófono y pulsá Conectar.",
                "3. En Discord, abrí Ajustes de usuario → Voz y vídeo. En Dispositivo de entrada, elegí CABLE Output.",
            )
        else:
            steps = (
                "1. En Soundpanel Overpass, elegí tu micrófono y pulsá Conectar.",
                "2. En Discord, abrí Ajustes de usuario → Voz y vídeo. En Dispositivo de entrada, elegí Soundpanel Overpass.",
            )
        steps += (
            "Usá tus auriculares como dispositivo de salida de Discord. Si los clips se entrecortan, desactivá la supresión de ruido (Krisp) y probá el micrófono desde Voz y vídeo.",
        )
        for step in steps:
            ttk.Label(pane, text=step, wraplength=420, justify="left").pack(anchor="w", pady=(0, 10))
        if self.windows:
            ttk.Button(pane, text="Abrir sitio oficial de VB-CABLE",
                       command=lambda: webbrowser.open("https://vb-audio.com/Cable/")).pack(side="left")
        ttk.Button(pane, text="Cerrar", command=popup.destroy).pack(side="right")

    def close(self):
        if self.closing:
            return
        self.closing = True
        self._notice("Cerrando el panel de audio…")
        self._render()

    def _finish_close(self):
        if self.route is not None:
            self._disconnect()
            return False
        shutdown = getattr(self.backend, "shutdown", None)
        if shutdown is not None and not self.backend_shutdown_started:
            self.backend_shutdown_started = True
            self._submit(shutdown, error_context="No se pudo cerrar el sistema de audio")
            return False
        self.worker.shutdown(wait=False)
        self.root.destroy()
        return True
