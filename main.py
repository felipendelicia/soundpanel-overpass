import sys
import tkinter as tk
from tkinter import messagebox

from micromix import APP_NAME
from micromix.app import Soundpanel


def main():
    root = tk.Tk()
    windows = sys.platform == "win32"
    try:
        if windows:
            from micromix import windows_audio as backend
        elif sys.platform.startswith("linux"):
            from micromix import linux_audio as backend
        else:
            raise RuntimeError("Usá Soundpanel Overpass en Windows o Linux.")
    except (ImportError, RuntimeError, OSError) as error:
        root.withdraw()
        messagebox.showerror(APP_NAME, f"No se pudo iniciar el sistema de audio.\n\n{error}")
        root.destroy()
        return
    Soundpanel(root, backend, windows)
    root.mainloop()


if __name__ == "__main__":
    main()
