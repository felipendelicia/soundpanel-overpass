# Soundpanel Overpass

Reproducí archivos de tu PC en un canal de voz de Discord y seguí hablando por tu micrófono. El panel mezcla ambas señales en una entrada virtual.

[Descargar Soundpanel Overpass para Windows o Linux](https://github.com/felipendelicia/soundpanel-overpass/releases/latest)

## Windows 10 u 11 (x64)

1. Instalá [VB-CABLE](https://vb-audio.com/Cable/) desde el sitio oficial de VB-Audio. Extraé su ZIP, ejecutá `VBCABLE_Setup_x64.exe` como administrador y reiniciá Windows.
2. Extraé el ZIP de Soundpanel Overpass y abrí `Soundpanel Overpass.exe`. Elegí tu micrófono y pulsá **Conectar**. El ejecutable incluye Python y sus dependencias.
3. En Discord, entrá en **Ajustes de usuario → Voz y vídeo**. En **Dispositivo de entrada** elegí **CABLE Output (VB-Audio Virtual Cable)** y en **Dispositivo de salida** elegí tus auriculares o parlantes habituales.

Formatos de audio compatibles en Windows: WAV, MP3, FLAC y Ogg Vorbis.

## Linux (PipeWire o PulseAudio)

El panel requiere Python 3.10 o posterior con Tkinter, las herramientas `pactl` y `pacat`, FFmpeg y una sesión de escritorio con PulseAudio o con `pipewire-pulse` activo. Podés instalar las herramientas que falten con el gestor de paquetes de tu distribución.

**Debian, Ubuntu y Linux Mint**

```bash
sudo apt install python3 python3-tk pulseaudio-utils ffmpeg
```

**Fedora**

```bash
sudo dnf install python3 python3-tkinter pulseaudio-utils ffmpeg-free
```

**Arch Linux**

```bash
sudo pacman -S python tk libpulse ffmpeg
```

1. Extraé el ZIP. Desde una terminal en la carpeta extraída, ejecutá `bash iniciar-linux.sh` con tu usuario de escritorio.
2. Elegí tu micrófono y pulsá **Conectar**. El panel crea la entrada virtual al conectarse.
3. En Discord, entrá en **Ajustes de usuario → Voz y vídeo**. En **Dispositivo de entrada** elegí **Soundpanel Overpass** y en **Dispositivo de salida** elegí tus auriculares o parlantes habituales. Si la entrada recién creada no aparece, cerrá y volvé a abrir Discord con el panel conectado.

El panel acepta WAV, MP3, FLAC, Ogg y otros formatos disponibles en la instalación local de FFmpeg, como M4A y Opus.

## Reproducir en la llamada

1. Pulsá **Agregar archivos…** y seleccioná uno o varios audios.
2. Elegí un clip y pulsá **Reproducir en Discord** o hacé doble clic sobre el clip. Usá **Detener** para cortarlo.
3. Ajustá **Volumen de voz** y **Volumen del clip** por separado. Activá **Escuchar el clip en mis auriculares** antes de reproducirlo si también lo querés oír. Para enviar únicamente archivos, elegí **Solo clips (micrófono apagado)** antes de conectarte.

Usá la prueba de micrófono de Discord para confirmar que llegan tu voz y el archivo. Si Discord corta el clip, desactivá su supresión de ruido (Krisp) y ajustá la sensibilidad de entrada. Con **Pulsar para hablar**, mantené presionada la tecla de Discord mientras enviás el audio.

Mantené el panel abierto y conectado durante la llamada. Para volver al modo habitual, elegí tu micrófono físico en Discord y desconectá el panel.

[Ayuda oficial de voz y vídeo de Discord](https://support.discord.com/hc/en-us/articles/33030151293079-Discord-Voice-Video-Streaming-Guide)

## Ejecutar y compilar desde el código

En Linux, desde la raíz del repositorio, ejecutá `bash iniciar-linux.sh`.

En Windows, con Python 3.12 x64 instalado, abrí PowerShell en la raíz del repositorio y ejecutá:

```powershell
.\packaging\build-windows.ps1
```

El script crea un entorno de compilación local y genera `dist\Soundpanel Overpass.exe`.
