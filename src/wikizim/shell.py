"""Quoting for the shell that is likely to run a printed command."""

import functools
import os
import re
import shlex
import sys

# Shells disagree about most other characters. PowerShell, for example, gives
# a meaning to "@" and splits "-a.b" in two.
BARE_ARGUMENT = re.compile(r"--|(--)?[A-Za-z0-9_][A-Za-z0-9_/.:=+-]*")
# What a shell expands inside double quotes, or takes for their end. PowerShell
# also accepts curly quotes, sh reads a backslash before some characters, and
# cmd expands %NAME%.
SPECIAL_IN_DOUBLE_QUOTES = re.compile(r"""["$`\u201c\u201d\u201e]|\\\\|\\$|%.+%""")

SHELLS = {
    "bash.exe": "sh",
    "sh.exe": "sh",
    "zsh.exe": "sh",
    "cmd.exe": "cmd",
    "powershell.exe": "powershell",
    "powershell_ise.exe": "powershell",
    "pwsh.exe": "pwsh",
    # Git Bash runs these in its own place, so it is no longer their parent.
    "env.exe": "sh",
    "timeout.exe": "sh",
    "xargs.exe": "sh",
}
# The programs that can stand between a shell and this process.
LAUNCHER = re.compile(r"(python[\d.]*w?|pyw?|uvx?|wiki)\.exe")


def quote(argument: str) -> str:
    """Quote an argument, in a way that every shell understands if there is one."""
    if BARE_ARGUMENT.fullmatch(argument):
        return argument
    # Interactive bash and zsh also expand "!", from the command history.
    history = "!" in argument and detect_shell() == "sh"
    if not history and not SPECIAL_IN_DOUBLE_QUOTES.search(argument):
        return f'"{argument}"'
    return quote_for(detect_shell(), argument)


def quote_for(shell: str, argument: str) -> str:
    if shell == "sh":
        return shlex.quote(argument)
    if shell == "cmd":
        # A caret before each quote keeps cmd from tracking quotes at all, so
        # that a caret also works before every other special character.
        return re.sub(r'([()%!^"<>&|])', r"^\1", f'"{_double_end(_escape(argument))}"')
    if shell == "powershell":
        # Before version 7.3, PowerShell puts quotes around an argument with
        # spaces, but escapes none in it. It leaves them out if it takes the
        # spaces for quoted already, which doubling every quote prevents.
        spaced = re.search(r"\s", argument)
        argument = _double_end(_escape(argument, '""')) if spaced else _escape(argument)
    # PowerShell also ends the string at a curly single quote.
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", argument) + "'"


def _escape(argument: str, quote_mark: str = r"\"") -> str:
    """Escape quotes, and backslashes before them, as Windows programs read them."""
    return re.sub(r'(\\*)"', lambda match: match[1] * 2 + quote_mark, argument)


def _double_end(argument: str) -> str:
    """Double the last backslashes, which would escape a closing quote."""
    return re.sub(r"(\\+)$", r"\1\1", argument)


@functools.cache
def detect_shell() -> str:
    """Return the kind of shell that started this process."""
    return shell_among(_ancestors()) if sys.platform == "win32" else "sh"


def shell_among(ancestors: list[str]) -> str:
    """Return the shell in a list of program names that starts at this process."""
    for name in map(str.lower, ancestors):
        if not LAUNCHER.fullmatch(name):
            return SHELLS.get(name, "pwsh")
    return "pwsh"


def _ancestors() -> list[str]:
    """Return the program names of this process, its parent, and so on."""
    names: list[str] = []
    # Environment variables do not tell, because a shell inherits those of the
    # shell that started it.
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessEntry(ctypes.Structure):
            _fields_ = (
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * wintypes.MAX_PATH),
            )

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        snapshot_processes = 0x2
        snapshot = wintypes.HANDLE(kernel32.CreateToolhelp32Snapshot(snapshot_processes, 0))
        entry = ProcessEntry(dwSize=ctypes.sizeof(ProcessEntry))
        processes: dict[int, tuple[str, int]] = {}
        found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            processes[entry.th32ProcessID] = (entry.szExeFile, entry.th32ParentProcessID)
            found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        kernel32.CloseHandle(snapshot)

        process = os.getpid()
        # Windows reuses process IDs, so parents can form a loop. Pop to end it.
        while process in processes:
            name, process = processes.pop(process)
            names.append(name)
    return names
