"""The desktop window of this kit (Windows, macOS, Linux; tkinter): the same applies as the launchers, with buttons and boxes.

    windows\\open_gate_window.cmd, macos/open_gate_window.command, linux/open_gate_window.sh   (after the setup script of your system)
    or the packaged app (desktop/build_package.py)

What it runs is this kit's own apply script, unchanged, with the arguments of the launcher you pick plus the boxes you tick (the window
shows the command line). Each run is its own process (desktop/run_child.py), so the window stays responsive; the script's questions
(firmware version, YES, ...) come up here as dialogs. A live run on macOS and Linux goes through sudo with the password typed here, as
the .command/.sh launchers do (the window itself never runs as root); Self-test and Dry run send nothing and need no password.
What the window offers is read from desktop/kit_options.json, which the kit's publish script writes from its launcher list.
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
if FROZEN and len(sys.argv) > 1 and sys.argv[1] == "--child":          # the packaged app started as its own work process
    sys.path.insert(0, getattr(sys, "_MEIPASS", ""))
    import run_child
    raise SystemExit(run_child.main(sys.argv[2:]))

import tkinter as tk                                                      # noqa: E402
from tkinter import messagebox, simpledialog, ttk                         # noqa: E402
from tkinter.scrolledtext import ScrolledText                             # noqa: E402

MARK = "\x1e"
LOG_LINES = 6000                                                          # the log box keeps the newest lines (the sessions keep everything)
SYSTEM = "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"
OFFLINE = ("--dry-run", "--selftest")
# A live run on macOS/Linux: one root shell runs the script and then gives the sessions back to you (as the kits' run.sh launchers do).
# `trap : INT` keeps that shell alive through a stop, so the sessions are given back then too.
AS_ROOT = ('trap : INT; private=$1; shift; "$@"; status=$?\n'
           '[ -d "$private" ] && chown -R "$SUDO_UID:$SUDO_GID" "$private"; exit $status')


def find_desktop():
    """The desktop folder of this kit: the one holding kit_options.json, next to this file or above the packaged app."""
    starts = [Path(__file__).resolve().parent] if not FROZEN else [Path(sys.executable).resolve().parent]
    for start in starts:
        for base in [start] + list(start.parents)[:6]:
            for d in (base, base / "desktop"):
                if (d / "kit_options.json").is_file():
                    return d
    raise SystemExit("kit_options.json not found: keep the window in the kit's desktop folder")


def load_options(desk):
    o = json.loads((desk / "kit_options.json").read_text(encoding="utf-8"))
    if o.get("format") != 1 or not o.get("actions") or not o.get("apply"):
        raise SystemExit("kit_options.json: not a format-1 options file with actions and an apply script")
    return o


def args_for(o, action, choices, boxes, extra):
    """The apply script's arguments for these picks. choices: {choice name: option index}; boxes: {box name: bool}; extra: tokens."""
    args = list(o["actions"][action]["args"])
    for ch in o.get("choices", []):
        args += ch["options"][choices.get(ch["name"], ch.get("default", 0))]["args"]
    for b in o.get("boxes", []):
        if boxes.get(b["name"], b.get("default", False)):
            args += b["args"]
        else:
            args += b.get("off", [])
    bad = [t for t in extra if t not in o.get("extra", [])]
    if bad:
        raise ValueError("not an option of this kit: %s (allowed: %s)" % (" ".join(bad), " ".join(o.get("extra", [])) or "none"))
    return args + [t for t in extra if t not in args]


def child_command(desk, o, args, frozen=FROZEN, system=SYSTEM):
    """The work process: this kit's Python (its setup script's environment) running run_child.py on the apply script."""
    repo = desk.parent
    script = str(repo / o["apply"])
    if not frozen:
        py = sys.executable
        if os.name == "nt" and py.lower().endswith("pythonw.exe"):
            py = str(Path(py).with_name("python.exe"))                    # the work process needs real standard streams
        return [py, "-I", "-B", "-X", "utf8", str(desk / "run_child.py"), script] + args
    venv = repo / o.get("python", {}).get(system, "")
    if o.get("python", {}).get(system) and venv.is_file():
        return [str(venv), "-I", "-B", "-X", "utf8", str(desk / "run_child.py"), script] + args
    return [sys.executable, "--child", script] + args


def root_command(desk, o, cmd):
    """macOS/Linux, live run: the same command in one root shell through sudo (password on standard input, -k: always asked)."""
    env = ["env"] + (["LD_LIBRARY_PATH=" + os.environ["LD_LIBRARY_PATH"]] if os.environ.get("LD_LIBRARY_PATH") else [])
    return ["sudo", "-k", "-S", "-p", "", "--"] + env + ["/bin/bash", "-c", AS_ROOT, "run", str(desk.parent / o["sessions"])] + cmd


class App:
    def __init__(self, root, desk, o):
        self.root, self.desk, self.o = root, desk, o
        self.q = queue.Queue()
        self.child = None
        self.busy = False
        self.recent = []
        root.title(o.get("title", "Open gate"))
        root.geometry("1180x780")
        self.build()
        self.refresh()
        root.after(60, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)

    # ---------------------------------------------------------------- the window

    def build(self):
        o = self.o
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="both", expand=True)
        ttk.Label(top, text=o.get("title", ""), font=("TkDefaultFont", 18, "bold")).pack(anchor="w")
        if o.get("subtitle"):
            ttk.Label(top, text=o["subtitle"], foreground="#555").pack(anchor="w")
        body = ttk.PanedWindow(top, orient="horizontal")
        body.pack(fill="both", expand=True, pady=(8, 0))
        left = ttk.Frame(body, width=500)
        right = ttk.Frame(body)
        body.add(left, weight=0)
        body.add(right, weight=1)
        canvas = tk.Canvas(left, borderwidth=0, highlightthickness=0, width=490)
        bar = ttk.Scrollbar(left, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        wheel = lambda e: canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", wheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        self.heading(inner, "What to apply")
        self.action = tk.IntVar(value=0)
        self.widgets = []
        for i, a in enumerate(o["actions"]):
            b = ttk.Radiobutton(inner, text=a["name"], value=i, variable=self.action, command=self.refresh)
            b.pack(anchor="w", pady=(4, 0))
            self.widgets.append(b)
            if a.get("text"):
                ttk.Label(inner, text=a["text"], foreground="#555", wraplength=460).pack(anchor="w", padx=(22, 0))
        self.choice_vars = {}
        for ch in o.get("choices", []):
            self.heading(inner, ch["name"])
            v = tk.IntVar(value=ch.get("default", 0))
            self.choice_vars[ch["name"]] = v
            for i, opt in enumerate(ch["options"]):
                b = ttk.Radiobutton(inner, text=opt["name"], value=i, variable=v, command=self.refresh)
                b.pack(anchor="w")
                self.widgets.append(b)
        self.box_vars = {}
        if o.get("boxes"):
            self.heading(inner, "Options")
        for bx in o.get("boxes", []):
            v = tk.BooleanVar(value=bool(bx.get("default", False)))
            self.box_vars[bx["name"]] = v
            b = ttk.Checkbutton(inner, text=bx["name"], variable=v, command=self.refresh)
            b.pack(anchor="w", pady=(2, 0))
            self.widgets.append(b)
            if bx.get("text"):
                ttk.Label(inner, text=bx["text"], foreground="#555", wraplength=460).pack(anchor="w", padx=(22, 0))
        self.extra = tk.StringVar(value="")
        if o.get("extra"):
            self.heading(inner, "Extra options (as on the launcher's command line)")
            e = ttk.Entry(inner, textvariable=self.extra, width=60)
            e.pack(anchor="w")
            e.bind("<KeyRelease>", lambda _e: self.refresh())
            self.widgets.append(e)
            ttk.Label(inner, text="Allowed: " + "  ".join(o["extra"]), foreground="#555", wraplength=460).pack(anchor="w")
        if o.get("before"):
            self.heading(inner, "Before a live run")
            for line in o["before"]:
                ttk.Label(inner, text="• " + line, wraplength=460).pack(anchor="w")
        if SYSTEM != "windows":
            ttk.Label(inner, text="Apply asks for your %s password: taking the camera over from the system's own USB driver needs admin "
                                  "rights. Only the apply process gets them." % ("Mac" if SYSTEM == "macos" else "account"),
                      foreground="#555", wraplength=460).pack(anchor="w", pady=(8, 0))

        buttons = ttk.Frame(right)
        buttons.pack(fill="x")
        self.b_apply = ttk.Button(buttons, text="Apply to camera", command=lambda: self.run(None))
        self.mode_buttons = [ttk.Button(buttons, text=m["name"], command=lambda m=m: self.run(m["args"])) for m in o.get("modes", [])]
        self.b_stop = ttk.Button(buttons, text="Stop waiting", command=self.stop)
        self.b_folder = ttk.Button(buttons, text="Sessions folder", command=self.open_folder)
        for b in [self.b_apply] + self.mode_buttons + [self.b_stop, self.b_folder]:
            b.pack(side="left", padx=(0, 6))
        self.cmdline = ttk.Label(right, text="", foreground="#1E5FA8", wraplength=640)
        self.cmdline.pack(anchor="w", pady=(6, 0))
        self.log = ScrolledText(right, font=("Courier", 9), wrap="none", height=40, undo=False)
        self.log.pack(fill="both", expand=True, pady=(6, 0))

    def heading(self, parent, text):
        ttk.Label(parent, text=text, font=("TkDefaultFont", 12, "bold"), foreground="#1E5FA8").pack(anchor="w", pady=(10, 2))

    def picks(self):
        return (self.action.get(), {k: v.get() for k, v in self.choice_vars.items()}, {k: v.get() for k, v in self.box_vars.items()},
                self.extra.get().split())

    def refresh(self):
        try:
            args = args_for(self.o, *self.picks())
            self.cmdline.configure(text="%s %s" % (Path(self.o["apply"]).name, " ".join(args)), foreground="#1E5FA8")
            ok = True
        except ValueError as exc:
            self.cmdline.configure(text=str(exc), foreground="#B00020")
            ok = False
        st = "disabled" if self.busy else "!disabled"
        for w in self.widgets + [self.b_folder]:
            w.state([st])
        for w in [self.b_apply] + self.mode_buttons:
            w.state(["disabled" if (self.busy or not ok) else "!disabled"])
        self.b_stop.state(["!disabled" if self.busy else "disabled"])

    # ---------------------------------------------------------------- the log

    def say(self, line):
        self.write_log([line])

    def write_log(self, lines):
        """One insert for a batch of lines, then the box cut to its newest LOG_LINES lines."""
        self.log.insert("end", "\n".join(lines) + "\n")
        n = int(self.log.index("end-1c").split(".")[0])
        if n > LOG_LINES + 500:
            self.log.delete("1.0", "%d.0" % (n - LOG_LINES))
        self.log.see("end")
        self.recent = (self.recent + [x for x in lines if x.strip()])[-14:]

    def poll(self):
        batch = []
        try:
            for _ in range(2000):                                           # at most this many lines per tick: the window stays responsive
                kind, *rest = self.q.get_nowait()
                if kind == "log":
                    batch.append(rest[0])
                    continue
                if batch:
                    self.write_log(batch)
                    batch = []
                if kind == "ask":
                    self.answer(rest[0])
                elif kind == "done":
                    self.say("(finished, exit code %s)" % rest[0])
                    self.child = None
                    self.busy = False
                    self.refresh()
                elif kind == "badpw":
                    self.say("!! sudo did not accept the password. Nothing was sent. Apply again to retry.")
        except queue.Empty:
            pass
        if batch:
            self.write_log(batch)
        self.root.after(60, self.poll)

    # ---------------------------------------------------------------- the work process

    def run(self, mode):
        action, choices, boxes, extra = self.picks()
        try:
            args = args_for(self.o, action, choices, boxes, extra)
        except ValueError as exc:
            self.say("!! " + str(exc))
            return
        if mode:
            args += [m for m in mode if m not in args]
        live = not any(m in args for m in OFFLINE)
        if live:
            a = self.o["actions"][action]
            notes = "\n".join("• " + x for x in self.o.get("before", []))
            if not messagebox.askokcancel(self.o.get("title", "Apply"), "%s\n\n%s %s\n\n%s\n\nThe script asks the firmware version and YES before "
                                          "anything is sent." % (a["name"], Path(self.o["apply"]).name, " ".join(args), notes), parent=self.root):
                return
        cmd = child_command(self.desk, self.o, args)
        password = None
        if live and SYSTEM != "windows" and os.geteuid() != 0:
            if not shutil.which("sudo"):
                self.say("!! sudo is not installed: run this window as root instead. Nothing was sent.")
                return
            password = simpledialog.askstring("Admin rights", "Your %s password (for sudo: taking the camera over from the system's USB driver):"
                                              % ("Mac" if SYSTEM == "macos" else "account"), show="*", parent=self.root)
            if password is None:
                self.say("Cancelled. Nothing was sent.")
                return
            cmd = root_command(self.desk, self.o, cmd)
        self.say("")
        self.say("$ %s %s%s" % (Path(self.o["apply"]).name, " ".join(args), "   (through sudo)" if password is not None else ""))
        self.start(cmd, password)

    def start(self, cmd, password=None):
        flags = 0x08000000 if os.name == "nt" else 0                       # CREATE_NO_WINDOW
        try:
            child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                     encoding="utf-8", errors="replace", creationflags=flags, cwd=str(self.desk.parent))
        except OSError as exc:
            self.say("!! could not start the work process: %s. Nothing was sent." % exc)
            return
        if password is not None:
            try:
                child.stdin.write(password + "\n")
                child.stdin.flush()
            except OSError:
                pass
        self.child = child
        self.busy = True
        self.refresh()

        def read():
            for line in child.stdout:
                line = line.rstrip("\n")
                if line.startswith(MARK + "?"):
                    self.q.put(("ask", line[2:]))
                    continue
                if password is not None and ("Sorry, try again" in line or "incorrect password" in line):
                    self.q.put(("badpw",))
                    try:
                        child.stdin.close()                                 # sudo stops at the end of its input
                    except OSError:
                        pass
                    continue
                self.q.put(("log", line))
            self.q.put(("done", child.wait()))
        threading.Thread(target=read, daemon=True).start()

    def send(self, line):
        if self.child is not None and self.child.poll() is None:
            try:
                self.child.stdin.write(line + "\n")
                self.child.stdin.flush()
            except (OSError, ValueError):
                pass

    def answer(self, prompt):
        """A question of the script: the lines before it (they say what it is about) and the question, in a dialog."""
        context = "\n".join(self.recent[-10:])
        got = simpledialog.askstring(self.o.get("title", "Question"), "%s\n\n%s" % (context, prompt), parent=self.root)
        if got is None:
            self.say("(no answer given: an empty one is sent, so the script refuses and sends nothing)")
            got = ""
        self.send(got)

    def stop(self):
        if self.child is None:
            return
        if messagebox.askyesno("Stop", "Stop the script?\n\nUse this while it waits for the camera (nothing has been sent then). During a step "
                                       "it is better to let it finish: a stopped step can leave the camera half done (then cold boot it).",
                               parent=self.root):
            self.send(MARK + "cancel")

    def open_folder(self):
        out = self.desk.parent / self.o["sessions"]
        out.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(str(out))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(out)])
            else:
                subprocess.Popen(["xdg-open", str(out)])
        except OSError as exc:
            self.say("could not open %s: %s" % (out, exc))

    def close(self):
        if self.child is not None and self.child.poll() is None:              # its log goes to this window: closing it would cut the run
            messagebox.showinfo("Close", "A run is still going: let it end first (or use Stop waiting while it waits for the camera).",
                                parent=self.root)
            return
        self.root.destroy()


def main():
    desk = find_desktop()
    o = load_options(desk)
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista" if os.name == "nt" else "aqua" if sys.platform == "darwin" else "clam")
    except tk.TclError:
        pass
    App(root, desk, o)
    root.mainloop()


if __name__ == "__main__":
    main()
