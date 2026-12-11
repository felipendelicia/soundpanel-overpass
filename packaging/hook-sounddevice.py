from pathlib import Path

from PyInstaller.utils.hooks import get_module_file_attribute

target = "_sounddevice_data/portaudio-binaries"
source = Path(get_module_file_attribute("sounddevice")).parent / target
binaries = [(str(source / "libportaudio64bit.dll"), target)]
