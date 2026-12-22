"""A hidden Word of its own for the live tests, so the user's open Word is never used.

Word shares the user name, initials and options between all its windows on a PC, so they are put back afterwards,
also when the time limit stops a test."""
import atexit
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pythoncom  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402
import winreg  # noqa: E402

import word_bridge  # noqa: E402

INFO = r"Software\Microsoft\Office\Common\UserInfo"


def _pid(app):
    app.Caption = cap = f"margo-test-{os.getpid()}"
    found = []

    def cb(h, _):
        if cap in win32gui.GetWindowText(h):
            found.append(win32process.GetWindowThreadProcessId(h)[1])
    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def start(limit=100):
    """-> the private Word. Margo's own code uses it too, on every thread. It is closed when the test ends."""
    pythoncom.CoInitialize()
    app = word_bridge.win32com.client.DispatchEx("Word.Application")
    app.Visible = False
    app.DisplayAlerts = 0
    was = {"UserName": app.UserName, "UserInitials": app.UserInitials}
    opts = {"UseLocalUserInfo": app.Options.UseLocalUserInfo, "SmartCutPaste": app.Options.SmartCutPaste}
    pid = _pid(app)
    git = pythoncom.CoCreateInstance(pythoncom.CLSID_StdGlobalInterfaceTable, None, pythoncom.CLSCTX_INPROC_SERVER,
                                     pythoncom.IID_IGlobalInterfaceTable)
    cookie = git.RegisterInterfaceInGlobal(app._oleobj_, pythoncom.IID_IDispatch)
    home = threading.get_ident()

    def get_word():
        if threading.get_ident() == home:
            return app
        g = pythoncom.CoCreateInstance(pythoncom.CLSID_StdGlobalInterfaceTable, None, pythoncom.CLSCTX_INPROC_SERVER,
                                       pythoncom.IID_IGlobalInterfaceTable)
        return word_bridge._early(word_bridge.win32com.client.Dispatch(g.GetInterfaceFromGlobal(cookie, pythoncom.IID_IDispatch)))
    word_bridge.get_word = get_word

    def overrun():
        print("TIME LIMIT", flush=True)
        if pid:
            os.system(f"taskkill /PID {pid} /F >nul")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INFO, 0, winreg.KEY_SET_VALUE) as k:
            for name, v in was.items():
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, v)
        os._exit(3)
    timer = threading.Timer(limit, overrun)
    timer.daemon = True
    timer.start()

    @atexit.register
    def close():
        timer.cancel()
        try:
            app.Options.UseLocalUserInfo = opts["UseLocalUserInfo"]      # first: it reloads the other options
            app.Options.SmartCutPaste = opts["SmartCutPaste"]
            app.UserName, app.UserInitials = was["UserName"], was["UserInitials"]
        finally:
            app.Quit(0)
    return app
