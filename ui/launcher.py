"""Startup chooser: this computer only, or a localhost port for phone/tablet on the same Wi-Fi."""
import logging
from pathlib import Path

log = logging.getLogger("launcher")


def ask(settings):
    """Returns (mode, remember). mode is 'local' or 'lan'. Exits the program if closed."""
    try:
        import tkinter as tk
    except Exception:
        log.warning("tkinter missing, asking in the console instead")
        a = input("Open [1] only on this computer  or  [2] on the Wi-Fi network too? (1/2): ").strip()
        r = input("Remember my choice? (y/n): ").strip().lower() == "y"
        return ("lan" if a == "2" else "local"), r

    res = {"mode": None}
    root = tk.Tk()
    root.title("AgentHub")
    root.geometry("520x360")
    root.configure(bg="#1b1740")
    root.resizable(False, False)
    cv = tk.Canvas(root, width=520, height=84, highlightthickness=0)
    cv.pack()
    a, b = (0, 210, 255), (255, 46, 151)
    for x in range(520):  # horizontal gradient banner
        t = x / 519
        col = "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        cv.create_line(x, 0, x, 84, fill=col)
    static = Path(__file__).parent / "static"
    try:
        root.iconphoto(True, tk.PhotoImage(file=str(static / "logo.png")))
        root._logo = tk.PhotoImage(file=str(static / "logo_64.png"))
        cv.create_image(150, 42, image=root._logo)
        cv.create_text(300, 42, text="AgentHub", fill="white", font=("Segoe UI", 26, "bold"))
    except Exception:
        log.exception("logo could not be loaded")
        cv.create_text(260, 42, text="AgentHub", fill="white", font=("Segoe UI", 26, "bold"))
    tk.Label(root, text="How do you want to open it?", bg="#1b1740", fg="#eaeaff", font=("Segoe UI", 12)).pack(pady=(14, 6))
    remember = tk.BooleanVar(value=False)

    def pick(m):
        res["mode"] = m
        root.destroy()
    kw = dict(font=("Segoe UI", 11, "bold"), fg="white", relief="flat", cursor="hand2", width=40, pady=8)
    tk.Button(root, text="[1]  \U0001f5a5  Only on this computer (GUI)", bg="#7b2ff7", command=lambda: pick("local"), **kw).pack(pady=4)
    tk.Button(root, text="[2]  \U0001f4f1  Localhost port (phone / tablet on same Wi-Fi)", bg="#ff2e97", command=lambda: pick("lan"), **kw).pack(pady=4)
    tk.Checkbutton(root, text="Remember my choice (change later in Settings > Network)", variable=remember, bg="#1b1740", fg="#eaeaff",
                   selectcolor="#302b63", activebackground="#1b1740", activeforeground="white", font=("Segoe UI", 10)).pack(pady=10)
    tk.Label(root, text="Keys: 1 / 2 choose, Esc quits", bg="#1b1740", fg="#9aa0c8", font=("Segoe UI", 9)).pack()
    root.bind("1", lambda e: pick("local"))
    root.bind("2", lambda e: pick("lan"))
    root.bind("<Escape>", lambda e: root.destroy())
    root.eval("tk::PlaceWindow . center")
    root.mainloop()
    if not res["mode"]:
        raise SystemExit("Closed by user")
    return res["mode"], remember.get()
