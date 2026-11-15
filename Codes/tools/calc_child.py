"""The child process of run_calculation. calc.py starts it:

    python -B calc_child.py <job.json> [<report seconds> <dump seconds>]

The parent writes the job file into the calculation scratch folder. The
child:

0. arms its diagnosis as its first action, before the large imports
   (arm_diagnosis): a stack dump of every thread into a file next to the
   job file at each <dump seconds>, and with <report seconds> above 0 a
   thread that writes the processor seconds of the child on stderr;
1. stops the libraries of NATIVE_LIBRARIES (pyarrow, lxml and others) from
   loading, so pandas reads them as not installed. They open a file in
   their own native code, where the audit hook sees nothing, and code
   reaches them with no import statement through
   import_optional_dependency. Then it reads the job, before the guard is
   armed, and starts its own end (watch_parent): at its own time limit,
   and when its stdin pipe from the parent closes;
2. imports pandas, numpy and pyreadstat and loads one dataset into memory:
   ``df`` holds the codes, ``labels`` the value labels and ``varlabels`` the
   variable labels. With ``mask`` in the job, each named column (a row key
   or an identifier) gets the numbers 1 to N in place of its values;
3. replaces ``_posixsubprocess.fork_exec`` with a refusal, because a direct
   call of it raises no audit event;
4. arms the audit hook (sys.addaudithook);
5. runs the code. A last bare expression prints, as in a notebook. stdout
   and stderr go to a capped writer that writes through to the real stdout,
   so a killed run keeps what it printed;
6. writes one line, ``CALC_STATUS {json}``, on the real stderr.

The hook raises PermissionError and records the reason for:
- a write outside the scratch folder;
- a delete, a rename, a link, a mode change, a new folder or a change of
  the working folder outside the scratch folder;
- a mode change, an owner change, a time change, a truncate or a change of
  the working folder that names its file by a file descriptor (os.fchmod,
  os.fchown, os.utime of an fd, os.ftruncate, os.fchdir), because the
  descriptor names no path for the scratch rule;
- a directory file descriptor, and a delete, a rename or a write that
  passes a dir_fd, because a dir_fd makes the path land outside the scratch
  folder;
- a read or a folder listing outside the read roots (the Python
  installation, the dataset, the scratch folder, and after a typed yes the
  survey folder);
- in a masked mount, a read of any file other than the Python
  installation, and after a typed yes the survey folder. A reread of the
  dataset file is refused also after a yes, because the file holds the
  real identifiers. The scratch folder is not a read root, because the
  readiness chat shares it and a file there can hold the real identifiers;
- a read in the folder of a library of NATIVE_LIBRARIES, so code that
  removes the block from sys.modules still cannot load the library;
- the household list (household_guard), by its name and by its header line;
- a file that holds row values (row_values_guard), such as a file of
  Work/harmonization/approved-values, by its folder and by its first line;
- a new process, the network, ctypes and any SQLite database (an
  in-memory database can ATTACH a file);
- an import, after the guard is armed, of a module outside the standard
  library, the loaded packages and EXTRA_IMPORTS, or of a module of
  DENIED_IMPORTS. It stops with ModuleNotFoundError, so pandas reads an
  optional package as not installed. A native module loaded by its spec
  (importlib.util) stops too. A pure-Python module can still load by its
  spec with no import event, but each file, process and network action
  of that module meets the hook. pandas and numpy already load ctypes,
  socket, subprocess and mmap, so these stay reachable, and the audit
  events guard what they do.

In a masked mount, the frame is copied after the mask, so no column
stays a view on the block that held the real identifiers.

The parent gives the child a small environment, so the code cannot read a
secret of the parent (a gateway token, an AZURE_* value) through
os.environ.

The hook is a guard against model mistakes and plain injections. It is not
a sandbox: Python's documentation says so about audit hooks. Code that
changes the state of the guard (for example through gc), and a call that
raises no audit event (for example os.mkfifo), can get past it. So the
parent compares the root folder before and after each run (the change
check, calc.watch_state), where the code cannot reach. The parent builds
the reply of a change before it reads any field of the CALC_STATUS line,
because such code can also write that line. The check has limits: it does
not undo a change, it does not see a change outside the root folder, above
calc.MAX_WATCHED entries it reads only the folder of the dataset, it does
not see a change that a process left behind by the code makes after the
run, and it does not run when a signal ends the parent with no clean-up.
On Windows it does not see a rewrite with the same size that puts
the old modification time back, because st_ctime is the creation time
there. The calculation log keeps every code.
"""
from __future__ import annotations

import ast
import gc
import io
import json
import math
import os
import signal
import sys
import threading
import time
import traceback

# The script folder is the first entry of sys.path. The calculation never
# imports a module of Codes/tools, so the entry goes.
if sys.path and os.path.abspath(sys.path[0] or ".") == os.path.dirname(
        os.path.abspath(__file__)):
    del sys.path[0]

PROCESS_EVENTS = frozenset({
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn",
    "os.spawn", "os.fork", "os.forkpty", "os.startfile", "os.kill",
    "os.killpg", "pty.spawn", "_winapi.CreateProcess",
})
NETWORK_EVENTS = frozenset({
    "urllib.Request", "http.client.connect", "ftplib.connect",
    "smtplib.connect", "imaplib.open", "poplib.connect", "nntplib.connect",
    "telnetlib.Telnet.open", "webbrowser.open",
})
# Events that change the file system. Each path argument at these places
# must lie inside the scratch folder.
CHANGE_EVENTS = {
    "os.remove": (0,), "os.rmdir": (0,), "os.rename": (0, 1),
    "os.link": (0, 1), "os.symlink": (0, 1), "os.truncate": (0,),
    "os.chmod": (0,), "os.chown": (0,), "os.chflags": (0,),
    "os.lchflags": (0,), "os.lchmod": (0,), "os.lchown": (0,),
    "os.mkdir": (0,), "os.utime": (0,), "os.setxattr": (0,),
    "os.removexattr": (0,), "os.chdir": (0,), "shutil.rmtree": (0,),
    "shutil.move": (0, 1), "shutil.copyfile": (1,), "shutil.copymode": (1,),
    "shutil.copystat": (1,), "shutil.copytree": (1,), "shutil.chown": (0,),
    "shutil.make_archive": (0,), "shutil.unpack_archive": (1,),
}
# A dir_fd argument makes a path relative to an open directory, so the path
# rule of CHANGE_EVENTS (which reads the path string) does not see where the
# call lands. For each event, these are the indices of the dir_fd arguments.
# An absent dir_fd is -1, so only a value of 0 or more is a real descriptor.
DIRFD_INDICES = {
    "os.remove": (1,), "os.rmdir": (1,), "os.rename": (2, 3),
    "os.link": (2, 3), "os.symlink": (2,), "os.mkdir": (2,),
    "os.chmod": (2,), "os.chown": (3,), "os.utime": (3,),
}
LISTING_EVENTS = frozenset({"os.listdir", "os.scandir", "glob.glob",
                            "glob.glob/2"})
# The libraries that open a file in their own native code, so the audit
# hook sees no open event, and that a calculation does not need. pandas
# loads pyarrow when it is installed, and code reaches any library with no
# import statement through pd.io.parquet.import_optional_dependency. A
# path rule on a few functions cannot cover pyarrow: OSFile, memory_map,
# pyarrow.fs and each writer class open files in C. So the child does not
# load these libraries at all. PyTables is not in the list: the ctypes rule
# of the hook stops it, and HDFStore checks its path.
NATIVE_LIBRARIES = ("pyarrow", "lxml", "h5py", "polars", "duckdb")
# After the guard is armed, a calculation loads only the standard library,
# the packages that are already loaded, and these packages. pandas imports
# any module by its name through an option (plotting.backend), and a native
# module such as readline writes files where the hook sees nothing. So an
# import of any other module stops with ModuleNotFoundError, and pandas
# reads an optional package as not installed.
EXTRA_IMPORTS = frozenset({
    "pandas", "numpy", "pyreadstat", "dateutil", "pytz", "tzdata", "six",
    "scipy", "statsmodels", "patsy", "tabulate", "jinja2", "markupsafe",
    "openpyxl", "et_xmlfile", "xlrd", "odf", "pyxlsb", "bottleneck",
    "numexpr", "packaging",
})
# Standard modules that a calculation never needs. They open files, start
# programs, use the network or run native code outside the audit events.
DENIED_IMPORTS = frozenset({
    "readline", "rlcompleter", "ctypes", "_ctypes", "socket", "_socket",
    "ssl", "_ssl", "subprocess", "_posixsubprocess", "multiprocessing",
    "_multiprocessing", "mmap", "pty", "tty", "termios", "fcntl", "msvcrt",
    "winreg", "_winreg", "_winapi", "winsound", "_overlapped", "asyncio",
    "_asyncio", "http", "ftplib", "smtplib", "imaplib", "poplib", "nntplib",
    "telnetlib", "xmlrpc", "webbrowser", "dbm", "_dbm", "_gdbm", "shelve",
    "curses", "_curses", "_curses_panel", "tkinter", "_tkinter", "turtle",
    "faulthandler", "resource", "signal", "syslog", "runpy", "venv",
    "ensurepip", "idlelib", "pydoc", "code", "codeop", "pdb", "_lsprof",
    "cProfile", "profile", "trace", "tracemalloc", "_tracemalloc",
    "sqlite3", "_sqlite3",
})
WRITE_FLAGS = (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT
               | os.O_TRUNC)
MAX_EVENTS = 20
MAX_TRACEBACK_LINES = 15


def _norm(path) -> str | None:
    """One spelling of a path for a containment check, or None."""
    if path is None or isinstance(path, int):
        return None
    try:
        text = os.fsdecode(path)
    except TypeError:
        return None
    if text.startswith("\\\\?\\"):  # the Windows extended-length prefix
        text = text[4:]
    return os.path.normcase(os.path.realpath(text))


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _library_roots() -> list[str]:
    """The folders of the Python installation: the reads of an import."""
    import site
    import sysconfig

    found = {sys.prefix, sys.base_prefix, sys.exec_prefix,
             *sysconfig.get_paths().values()}
    try:
        found.update(site.getsitepackages())
    except AttributeError:
        pass
    try:
        found.add(site.getusersitepackages())
    except AttributeError:
        pass
    roots = [_norm(path) for path in found if path]
    return [root for root in roots if root]


def _standard_modules() -> frozenset:
    """The top-level names of the standard library."""
    names = getattr(sys, "stdlib_module_names", None)
    if names:
        return frozenset(names)
    import sysconfig
    found = set(sys.builtin_module_names)
    stdlib = sysconfig.get_paths().get("stdlib") or ""
    for folder in (stdlib, os.path.join(stdlib, "lib-dynload")):
        if not os.path.isdir(folder):
            continue
        for entry in os.listdir(folder):
            if entry in ("site-packages", "dist-packages"):
                continue
            found.add(entry.split(".")[0])
    return frozenset(found)


def importable_modules() -> frozenset:
    """The top-level names that a calculation may import once the guard is
    armed: the loaded packages and the standard library, minus
    DENIED_IMPORTS, plus EXTRA_IMPORTS."""
    loaded = {name.split(".")[0] for name, module in list(sys.modules.items())
              if module is not None}
    return frozenset(((loaded | _standard_modules()) - DENIED_IMPORTS)
                     | EXTRA_IMPORTS)


def block_native_libraries() -> list[tuple[str, str]]:
    """Stop each library of NATIVE_LIBRARIES from loading. Call it before
    pandas loads. A None entry in sys.modules makes each import of the
    library fail with ModuleNotFoundError, so pandas reads it as not
    installed. Return (name, folder) for each installed library: the hook
    refuses a read in that folder, so code that removes the None entry
    still cannot load the library."""
    from importlib.machinery import PathFinder

    found = []
    for name in NATIVE_LIBRARIES:
        spec = PathFinder.find_spec(name)
        sys.modules[name] = None
        if spec is None:
            continue
        for place in list(spec.submodule_search_locations or ()) or [
                spec.origin]:
            folder = _norm(place)
            if folder:
                found.append((name, folder))
    return found


def make_guard(scratch: str, read_roots: list[str], dataset: str,
               household, root: str = "", masked: bool = False,
               native: list[tuple[str, str]] | tuple = (),
               values=None) -> tuple:
    """The audit hook, the list of what it blocked, and its state.

    A path in a refusal is shown relative to ``root`` (the survey folder or
    the workspace), or by its name when it lies outside, so no answer shows
    the folders of the laptop.

    With ``masked`` true (the find, the fill and the [s] mounts) the code
    must not read the dataset file again. ``load`` reads it once before the
    hook is armed and replaces the row keys and the identifiers with the
    numbers 1 to N. A reread of the file would return the real identifiers,
    so the hook refuses it, whatever alias the code uses. A masked mount
    reads only the Python installation, and after a typed yes the survey
    (``read_roots``). The scratch folder is not a read root there, because
    the readiness chat writes in it too. ``native`` is the (name, folder)
    list of block_native_libraries. ``values`` is row_values_guard: a read
    of a file that holds row values is refused (added 2026-11-12)."""
    scratch_n = _norm(scratch)
    library = _library_roots()
    importable = importable_modules()
    places = list(read_roots) if masked else [scratch, *read_roots]
    roots = [r for r in (_norm(p) for p in places) if r]
    outside = ("the masked data" if masked
               else "the data and the scratch folder")
    dataset_n = _norm(dataset)
    root_n = _norm(root) if root else None
    blocked: list[dict] = []
    local = threading.local()
    state = {"armed": False}

    def display(detail: str) -> str:
        text = str(detail)
        if not os.path.isabs(text):
            return text[:200]
        if root_n and _inside(text, root_n):
            return os.path.relpath(text, root_n).replace(os.sep, "/")[:200]
        return os.path.basename(text)[:200]

    def refuse(reason: str, detail: str) -> None:
        event = {"reason": reason, "detail": display(detail)}
        if len(blocked) < MAX_EVENTS and event not in blocked:
            blocked.append(event)
        raise PermissionError(f"the calculation guard blocked this: {reason}"
                              f" ({event['detail']})")

    def same_file(path: str) -> bool:
        """True when ``path`` names the dataset file by another spelling,
        for example other capitals on a file system that ignores case."""
        try:
            return bool(dataset_n) and os.path.samefile(path, dataset_n)
        except OSError:
            return False

    def in_library(path: str) -> bool:
        return any(_inside(path, root) for root in library)

    def readable(path: str) -> bool:
        return path == dataset_n or any(_inside(path, r) for r in roots)

    def household_named(raw, target) -> bool:
        return household.named(raw) or household.named(target)

    def check_path(raw, writing: bool) -> None:
        """The rule of one path that is opened, by an open event or by a
        reader or writer that opens the file in C (guard_native)."""
        target = _norm(raw)
        if target is None:
            return
        if household_named(raw, target):
            refuse("the household list", target)
        if writing:
            if not _inside(target, scratch_n):
                refuse("a write outside the scratch folder", target)
            return
        if masked and (target == dataset_n or same_file(target)):
            refuse("a reread of the masked dataset", target)
        for name, folder in native:
            if _inside(target, folder):
                refuse("a library that opens files in native code", name)
        if in_library(target):
            return
        if not readable(target):
            refuse(f"a read outside {outside}", target)
        if household.refused(target):
            refuse("the household list", target)
        if values is not None and values.holds_row_values(target):
            refuse("a file of approved values", target)

    def checked(raw, writing: bool) -> None:
        """check_path while the guard is armed, for a native reader or
        writer. The check itself reads the first line of a file, so the
        hook stands aside during it."""
        if not state["armed"] or getattr(local, "busy", False):
            return
        local.busy = True
        try:
            check_path(raw, writing)
        finally:
            local.busy = False

    def hook(event: str, args: tuple) -> None:
        if not state["armed"] or getattr(local, "busy", False):
            return
        local.busy = True
        try:
            if event == "import":
                name = str(args[0]) if args else ""
                top = name.split(".")[0]
                if top and top not in importable:
                    # ModuleNotFoundError, not a block: pandas then reads an
                    # optional package as not installed, and correct work
                    # goes on.
                    raise ModuleNotFoundError(
                        f"the calculation guard does not load {top}",
                        name=name)
            elif event == "open":
                path, mode, flags = (tuple(args) + (None, None, None))[:3]
                target = _norm(path)
                if target is not None and os.path.isdir(target):
                    # A directory file descriptor is the start of a dir_fd
                    # escape. os.listdir, os.scandir and glob list a folder;
                    # the code never needs os.open of one.
                    refuse("a directory file descriptor", target)
                writing = ((isinstance(mode, str)
                            and any(c in mode for c in "wax+"))
                           or bool(isinstance(flags, int)
                                   and flags & WRITE_FLAGS))
                check_path(path, writing)
            elif event in CHANGE_EVENTS:
                for index in DIRFD_INDICES.get(event, ()):
                    if (index < len(args) and isinstance(args[index], int)
                            and not isinstance(args[index], bool)
                            and args[index] >= 0):
                        refuse(f"{event} with a dir_fd", str(args[index]))
                for index in CHANGE_EVENTS[event]:
                    if index < len(args):
                        if isinstance(args[index], int):
                            # A file descriptor in the path place (os.fchmod,
                            # os.fchown, os.ftruncate, os.fchdir, os.utime of
                            # an fd) names no path, so the scratch rule
                            # cannot place it. A read-only descriptor of a
                            # survey file changed its mode and its mtime.
                            refuse(f"{event} of a file descriptor",
                                   str(args[index]))
                        target = _norm(args[index])
                        if target is None:
                            continue
                        if household_named(args[index], target):
                            refuse("the household list", target)
                        if not _inside(target, scratch_n):
                            refuse(f"{event} outside the scratch folder",
                                   target)
            elif event in LISTING_EVENTS:
                target = _norm(args[0] if args and args[0] is not None
                               else ".")
                if target is not None and not in_library(target) \
                        and not readable(target):
                    refuse(f"a folder listing outside {outside}", target)
            elif event in PROCESS_EVENTS:
                refuse("a new process", f"{event} {str(args)[:150]}")
            elif event == "sqlite3.connect":
                # Every connection is refused, ":memory:" too: an in-memory
                # database can ATTACH a file, and SQLite then creates it in
                # C, where the hook sees nothing. A calculation needs no
                # database.
                refuse("an SQLite database",
                       str(args[0] if args else "")[:150])
            elif event.startswith("socket.") or event in NETWORK_EVENTS:
                refuse("a network connection", f"{event} {str(args)[:150]}")
            elif event.startswith("ctypes."):
                refuse("native code (ctypes)", event)
        finally:
            local.busy = False

    state["refuse"] = refuse
    state["check"] = checked
    return hook, blocked, state


# The readers and writers that open their file in C, so the audit hook sees
# no open event: (module, function, place of the path, name of the path,
# writes). guard_native wraps each one with the rule of the hook.
NATIVE_IO = (
    ("pandas.io.parquet", "to_parquet", 1, "path", True),
    ("pandas.io.feather_format", "to_feather", 1, "path", True),
    ("pandas.io.orc", "to_orc", 1, "path", True),
    ("pandas.io.pytables", "to_hdf", 0, "path_or_buf", True),
    ("pandas.io.parquet", "read_parquet", 0, "path", False),
    ("pandas.io.feather_format", "read_feather", 0, "path", False),
    ("pandas.io.orc", "read_orc", 0, "path", False),
    ("pandas.io.pytables", "read_hdf", 0, "path_or_buf", False),
    # read_html opens its file in C (lxml), so the audit hook sees no open
    # event; read_xml raises its event, but one rule covers both. An alias
    # read reaches a file outside the survey with no open-event path.
    ("pandas.io.html", "read_html", 0, "io", False),
    ("pandas.io.xml", "read_xml", 0, "path_or_buffer", False),
    *(("pyreadstat", name, 1, "dst_path", True)
      for name in ("write_dta", "write_sav", "write_por", "write_xport")),
    *(("pyreadstat", name, 0, "filename_path", False)
      for name in ("read_dta", "read_sav", "read_por", "read_xport",
                   "read_sas7bdat", "read_sas7bcat")),
    *(("pyreadstat", name, 1, "file_path", False)
      for name in ("read_file_in_chunks", "read_file_multiprocessing")),
)


def guard_native(state: dict) -> None:
    """Give the readers and writers of NATIVE_IO the rule of the hook.

    PyTables and ReadStat open a file in C, so a write by to_hdf or
    pyreadstat.write_dta, and a read by their readers, raises no open
    event. pandas read_html and read_xml are covered too (read_html opens
    its file in C when lxml is installed). to_parquet, to_feather and
    to_orc need pyarrow, which the child does not load, so their wrappers
    only give the refusal a clear reason. Each function gets a wrapper that
    checks the path first, wherever a loaded module names it: pd.read_html,
    pd.io.api.read_html and pd.io.html.read_html are one function, and an
    alias of any of them reaches the wrapper. The HDFStore class checks
    its path and its mode. A direct call of PyTables is not covered: the
    code must import it, which is a calculation flag, and the ctypes rule
    stops it."""
    import importlib

    def path_of(args, kwargs, place, name):
        value = kwargs.get(name) if name in kwargs else (
            args[place] if len(args) > place else None)
        return value if isinstance(value, (str, bytes, os.PathLike)) else None

    swaps: dict[int, tuple] = {}
    for module_name, name, place, keyword, writes in NATIVE_IO:
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        original = getattr(module, name, None)
        if original is None:
            continue

        def guarded(*args, _original=original, _place=place,
                    _keyword=keyword, _writes=writes, **kwargs):
            target = path_of(args, kwargs, _place, _keyword)
            if target is not None:
                state["check"](target, _writes)
            return _original(*args, **kwargs)

        swaps[id(original)] = (original, guarded)
    # One pass over every loaded module. vars() reads the names with no
    # module __getattr__, so no deprecation warning prints.
    for holder in list(sys.modules.values()):
        try:
            names = list(vars(holder).items())
        except TypeError:  # a None entry of block_native_libraries
            continue
        for attr, value in names:
            pair = swaps.get(id(value))
            if pair is not None and pair[0] is value:
                try:
                    setattr(holder, attr, pair[1])
                except Exception:  # noqa: BLE001 - a read-only attribute
                    continue
    try:
        pytables = importlib.import_module("pandas.io.pytables")
    except ImportError:
        return
    store_init = pytables.HDFStore.__init__

    def store(self, *args, **kwargs):
        target = path_of(args, kwargs, 0, "path")
        mode = kwargs.get("mode", args[1] if len(args) > 1 else "a")
        if target is not None:
            state["check"](target, str(mode) != "r")
        return store_init(self, *args, **kwargs)

    pytables.HDFStore.__init__ = store


def stub_fork_exec(state: dict) -> None:
    """Replace _posixsubprocess.fork_exec and each subprocess name that
    points to it. A direct call raises no audit event, and pandas loads the
    module, so the code needs no import to reach it. Windows has no such
    module."""
    try:
        import subprocess
        import _posixsubprocess
    except ImportError:
        return

    def _no_process(*_args, **_kwargs):
        state["refuse"]("a new process", "_posixsubprocess.fork_exec")

    original = _posixsubprocess.fork_exec
    for name in dir(subprocess):
        if getattr(subprocess, name, None) is original:
            setattr(subprocess, name, _no_process)
    _posixsubprocess.fork_exec = _no_process


class CappedWriter:
    """Writes through to the real stdout until ``cap`` characters, then
    counts the rest and drops it. It keeps the written text for the check
    of the output."""

    def __init__(self, real, cap: int) -> None:
        self.real = real
        self.cap = cap
        self.written = 0
        self.total = 0
        # CHANGED (2026-11-14, the output check reads the printed text).
        self.kept: list[str] = []

    def write(self, text) -> int:
        text = str(text)
        self.total += len(text)
        room = self.cap - self.written
        if room > 0:
            piece = text[:room]
            self.kept.append(piece)
            self.real.write(piece)
            self.real.flush()
            self.written += len(piece)
        return len(text)

    def flush(self) -> None:
        self.real.flush()

    def isatty(self) -> bool:
        return False

    def text(self) -> str:
        """The text that went to the real stdout."""
        return "".join(self.kept)


READERS = {".dta": "stata", ".sav": "spss", ".csv": "csv", ".txt": "csv",
           ".tsv": "tsv", ".tab": "tsv", ".xlsx": "excel", ".xls": "excel"}


def _text_options(path: str) -> dict:
    """The delimiter and the decimal mark of a .csv or a .txt, by the rule
    of data-check (name_lineage in Codes/datacheck), so a semicolon file
    reads as a table. Added (2026-10-26, semicolon CSV). It runs before
    the guard is armed. A .txt with no clear delimiter keeps the comma."""
    datacheck = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "datacheck")
    if datacheck not in sys.path:
        sys.path.append(datacheck)
    import name_lineage
    with open(path, encoding="utf-8-sig", errors="replace",
              newline="") as handle:
        sep = name_lineage.text_delimiter(
            handle, os.path.splitext(path)[1]) or ","
    return {"sep": sep, "decimal": name_lineage.decimal_mark(path, sep)[0]}


def _names(path: str, kind: str, text: dict | None = None) -> list[str]:
    """The column names of the file, read from its header only."""
    import pandas as pd
    if kind in ("stata", "spss"):
        import pyreadstat
        reader = pyreadstat.read_dta if kind == "stata" else pyreadstat.read_sav
        _, meta = reader(path, metadataonly=True)
        return list(meta.column_names)
    if kind == "excel":
        return [str(c) for c in pd.read_excel(path, nrows=0).columns]
    sep = (text or {}).get("sep") or ("\t" if kind == "tsv" else ",")
    return [str(c) for c in pd.read_csv(path, sep=sep, nrows=0).columns]


def load(job: dict):
    """(df, labels, varlabels). Codes, not label text, in df."""
    import pandas as pd
    path = job["dataset"]
    kind = READERS.get(os.path.splitext(path)[1].lower())
    if kind is None:
        raise ValueError("no reader for this file type")
    columns = job.get("columns") or None
    text = _text_options(path) if kind == "csv" else None
    if columns:
        names = _names(path, kind, text)
        missing = [c for c in columns if c not in names]
        if missing:
            shown = ", ".join(names[:40])
            more = f" and {len(names) - 40} more" if len(names) > 40 else ""
            raise LookupError(f"no column named {missing[0]}. The columns "
                              f"are: {shown}{more}")
    labels: dict = {}
    varlabels: dict = {}
    if kind in ("stata", "spss"):
        import pyreadstat
        reader = pyreadstat.read_dta if kind == "stata" else pyreadstat.read_sav
        df, meta = reader(path, usecols=columns, apply_value_formats=False)
        labels = {k: dict(v) for k, v in meta.variable_value_labels.items()}
        varlabels = dict(zip(meta.column_names, meta.column_labels))
    elif kind == "excel":
        df = pd.read_excel(path, usecols=columns)
    elif text:
        df = pd.read_csv(path, sep=text["sep"], decimal=text["decimal"],
                         usecols=columns)
    else:
        df = pd.read_csv(path, sep="\t" if kind == "tsv" else ",",
                         usecols=columns)
    return df, labels, varlabels


def mask(df, labels: dict, names: list[str]) -> None:
    """Give each named column the numbers 1 to N in place of its values.
    Equal values get the same number, so a grouping still works. A missing
    value stays missing."""
    import pandas as pd
    for name in names:
        if name not in df.columns:
            continue
        codes, _ = pd.factorize(df[name], sort=False)
        numbers = pd.Series(codes + 1, index=df.index, dtype="Int64")
        df[name] = numbers.mask(codes < 0)
        labels.pop(name, None)


def run_code(code: str, namespace: dict, note=None) -> None:
    """Run the code. A last bare expression prints, as in a notebook.
    ``note`` gets that value before it prints."""
    import linecache
    linecache.cache["<calculation>"] = (len(code), None,
                                        code.splitlines(True), "<calculation>")
    tree = ast.parse(code, filename="<calculation>", mode="exec")
    last = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = tree.body.pop()
    exec(compile(tree, "<calculation>", "exec"), namespace)
    if last is not None:
        value = eval(compile(ast.Expression(last.value), "<calculation>",
                             "eval"), namespace)
        if value is not None:
            # CHANGED (2026-11-14, the output check counts printed rows).
            if note is not None:
                note(value)
            print(value if hasattr(value, "to_string") else repr(value))


def user_traceback(exc: BaseException) -> str:
    """The traceback lines of the calculation itself, at most 15."""
    frames = [f for f in traceback.extract_tb(exc.__traceback__)
              if f.filename == "<calculation>"]
    lines = [f"  line {f.lineno}: {(f.line or '').strip()}" for f in frames]
    lines.append("".join(traceback.format_exception_only(type(exc), exc))
                 .strip())
    return "\n".join(lines[-MAX_TRACEBACK_LINES:])


def _status(status: dict) -> None:
    with _ERR_LOCK:
        sys.__stderr__.write("CALC_STATUS " + json.dumps(status) + "\n")
        sys.__stderr__.flush()


# CHANGED (2026-11-14, phase lines): the child writes one line at each step,
# so the parent can show where a slow calculation is. A line holds names,
# counts and seconds only, never a value of the data.
def _phase(name: str, began: float, **counts: int) -> None:
    line = {"phase": name, "seconds": round(time.monotonic() - began, 3),
            **counts}
    with _ERR_LOCK:
        sys.__stderr__.write("CALC_PHASE " + json.dumps(line) + "\n")
        sys.__stderr__.flush()


# Added (2026-11-14, no hard limit in the card talk). One lock for the
# lines of the child on stderr, so that the report thread and the main
# thread never mix two lines.
_ERR_LOCK = threading.Lock()
# The open file of the stack dumps. It stays open for the whole run.
_STACK = None


def stack_file(job_path: str) -> str:
    """The file of the stack dumps of a job, next to the job file."""
    return os.path.splitext(job_path)[0] + "_stack.txt"


def _seconds(text: str | None) -> float:
    try:
        value = float(text or 0)
    except ValueError:
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0


def arm_diagnosis(argv: list[str]) -> None:
    """The first action of the child, before numpy and pandas load.

    A thread writes the Python stack of every thread into the stack file
    at each dump interval. Each dump starts with the line "Stack dump at
    N s:". A dump holds file names, line numbers and function names, and
    no value of the data. With a report interval above 0, the same thread
    writes one CALC_CPU line with the processor seconds of the child at
    each interval. The parent compares these values (the stall check).

    The thread dumps while it holds the interpreter lock. A timer of
    faulthandler (dump_traceback_later) dumps without the lock. On Python
    3.12 such a dump during an import of numpy or pandas often never ended
    and used a full processor (probe of 2026-11-14)."""
    global _STACK
    import faulthandler
    dump = faulthandler.dump_traceback
    every = _seconds(argv[3] if len(argv) > 3 else "60")
    if len(argv) > 1 and every:
        try:
            _STACK = open(stack_file(argv[1]), "w", encoding="utf-8")
        except OSError:
            _STACK = None
    # Code that imports faulthandler then gets the import event and the
    # refusal of the guard. The thread keeps its own reference.
    sys.modules.pop("faulthandler", None)
    report = _seconds(argv[2] if len(argv) > 2 else None)
    if not report and _STACK is None:
        return
    began = time.monotonic()
    tick = min(value for value in (report, every) if value)

    def loop() -> None:
        next_dump = began + every
        while True:
            if report:
                with _ERR_LOCK:
                    sys.__stderr__.write(
                        f"CALC_CPU {time.process_time():.3f}\n")
                    sys.__stderr__.flush()
            if _STACK is not None and time.monotonic() >= next_dump:
                next_dump += every
                try:
                    _STACK.write(f"Stack dump at "
                                 f"{time.monotonic() - began:.0f} s:\n")
                    _STACK.flush()
                    dump(_STACK, all_threads=True)
                    _STACK.flush()
                except (OSError, ValueError):
                    pass
            time.sleep(tick)

    threading.Thread(target=loop, daemon=True).start()


# The exit code of a child that ended itself (watch_parent).
OWN_END_EXIT = 3


def watch_parent(job: dict) -> None:
    """End the child at its own time limit and when the parent is gone.

    The parent kills the child at the time limit, and at its normal end.
    A signal can end the parent with no clean-up (a closed terminal window,
    a kill), and the child runs in its own session, so that signal does not
    reach it. So the child ends itself:

    * at ``child_limit`` seconds. On macOS and Linux this is SIGALRM with
      its default action, so the system ends the child also while the code
      holds the interpreter lock. On Windows a timer thread ends it;
    * with ``watch_parent``, when its stdin pipe closes. The parent never
      writes to the pipe. When the parent ends, the system closes the pipe,
      the read returns, and a thread ends the child."""
    limit = job.get("child_limit")
    if isinstance(limit, (int, float)) and not isinstance(limit, bool) \
            and limit > 0:
        if hasattr(signal, "alarm"):
            signal.signal(signal.SIGALRM, signal.SIG_DFL)
            signal.alarm(max(1, math.ceil(limit)))
        else:
            timer = threading.Timer(limit, os._exit, args=(OWN_END_EXIT,))
            timer.daemon = True
            timer.start()
    if not job.get("watch_parent"):
        return
    # The code still reads an empty stdin, as with no pipe: input() stops
    # at once with EOFError.
    sys.stdin = io.StringIO()

    def wait_for_the_parent() -> None:
        try:
            while os.read(0, 4096):
                pass
        except OSError:
            pass
        os._exit(OWN_END_EXIT)

    threading.Thread(target=wait_for_the_parent, daemon=True).start()


def main() -> None:
    began = time.monotonic()
    arm_diagnosis(sys.argv)
    _phase("started", began)
    native = block_native_libraries()
    with open(sys.argv[1], encoding="utf-8") as handle:
        job = json.load(handle)
    watch_parent(job)
    readiness = job.get("readiness")
    if readiness and readiness not in sys.path:
        sys.path.append(readiness)
    import household_guard
    import row_values_guard

    status: dict = {"status": "ok"}
    real_out = sys.stdout
    started = time.monotonic()
    try:
        # CHANGED (2026-11-14, a hang on a laptop): one step for each
        # large import, so a slow import shows by its name.
        import numpy as np
        _phase("numpy", began)
        import pandas as pd
        _phase("pandas", began)
        if READERS.get(os.path.splitext(job["dataset"])[1].lower()) in (
                "stata", "spss"):
            import pyreadstat  # noqa: F401 - the reader of load()
            _phase("pyreadstat", began)
        read_began = time.monotonic()
        pd.set_option("display.max_rows", 60)
        pd.set_option("display.max_columns", 30)
        pd.set_option("display.width", 200)
        pd.set_option("display.max_colwidth", 40)
        df, labels, varlabels = load(job)
        masked_names = list(job.get("mask") or [])
        mask(df, labels, masked_names)
        if masked_names:
            # mask() replaces the named columns, but the other columns of the
            # loaded block stay views on the array that holds the real
            # identifiers (df[c].to_numpy().base). A deep copy gives each
            # column a new array, and the old block goes.
            df = df.copy(deep=True)
            gc.collect()
    except Exception as exc:  # noqa: BLE001 - said to the parent
        text = str(exc) if isinstance(exc, LookupError) and exc.args else (
            f"{type(exc).__name__}: {str(exc)[:500]}")
        _status({"status": "load_error", "error": text.strip("'\"")})
        return
    status.update(rows=int(df.shape[0]), columns=int(df.shape[1]),
                  load_seconds=round(time.monotonic() - started, 3))
    _phase("loaded", began, rows=int(df.shape[0]), columns=int(df.shape[1]),
           read=round(time.monotonic() - read_began, 3))
    # CHANGED (2026-11-14, the output check and the code helpers). The
    # snapshot and the helpers come before the guard is armed: the helpers
    # read the code lists of resources/, and such a read after arming is a
    # flagged read. A helper failure leaves the helpers out. The start of
    # the script took the script folder out of sys.path, so it goes back in
    # for these two imports only.
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    try:
        import calc_output_guard
        try:
            import calc_helpers
            helpers = calc_helpers.build()
        except Exception:  # noqa: BLE001 - the code then gets a NameError
            helpers = {}
    finally:
        sys.path.remove(here)
    df.index.name = calc_output_guard.ROW
    columns = calc_output_guard.snapshot(df, skip=masked_names)
    printed_rows: list[int] = []
    made_rows: dict = {}

    def note(value) -> None:
        try:
            printed_rows.append(calc_output_guard.row_count(value, columns))
        except Exception:  # noqa: BLE001 - the scan still runs
            pass

    def guarded_print(*values, **options) -> None:
        for value in values:
            note(value)
        print(*values, **options)

    namespace = {"__name__": "__calculation__", "df": df, "pd": pd,
                 "np": np, "labels": labels, "varlabels": varlabels,
                 **helpers, "print": guarded_print}
    hook, blocked, state = make_guard(job["scratch"],
                                      job.get("read_roots") or [],
                                      job["dataset"], household_guard,
                                      job.get("root") or "",
                                      masked=bool(job.get("masked")),
                                      native=native,
                                      values=row_values_guard)
    stub_fork_exec(state)
    guard_native(state)

    # Added (2026-11-14, rows printed as CSV, a dict or a text with no
    # index). A text method notes the rows of df in the text that it makes.
    # The rows count only if the output holds that text. A call inside
    # another text method notes nothing: to_dict of a table calls to_dict
    # of each column, and the rows count one time.
    inside = [0]

    def note_text(original):
        def wrapped(self, *args, **kwargs):
            inside[0] += 1
            try:
                made = original(self, *args, **kwargs)
            finally:
                inside[0] -= 1
            if state.get("armed") and made is not None and not inside[0]:
                try:
                    rows = calc_output_guard.row_count(self, columns)
                    if rows:
                        start = calc_output_guard.probe(made)
                        made_rows[start] = max(rows, made_rows.get(start, 0))
                except Exception:  # noqa: BLE001 - the scan still runs
                    pass
            return made
        wrapped.__name__ = getattr(original, "__name__", "wrapped")
        wrapped.__doc__ = getattr(original, "__doc__", None)
        return wrapped

    for kind in (pd.DataFrame, pd.Series):
        for method in calc_output_guard.TEXT_METHODS:
            if callable(getattr(kind, method, None)):
                setattr(kind, method, note_text(getattr(kind, method)))
    sys.addaudithook(hook)
    _phase("armed", began)
    writer = CappedWriter(real_out, int(job.get("output_cap", 64_000)))
    ran = time.monotonic()
    state["armed"] = True
    sys.stdout = writer
    sys.stderr = writer
    try:
        run_code(job["code"], namespace, note=note)
    except BaseException as exc:  # noqa: BLE001 - SystemExit included
        # Disarm first: the traceback module reads source files, and those
        # reads belong to the runner, not to the calculation.
        state["armed"] = False
        status["status"] = "error"
        writer.write("\n" + user_traceback(exc) + "\n")
    finally:
        state["armed"] = False
        sys.stdout = real_out
        sys.stderr = sys.__stderr__
    # CHANGED (2026-11-14, the output check). The scan runs disarmed. With
    # "scanned" False the parent holds the output.
    try:
        found = calc_output_guard.scan(writer.text(), columns)
        # CHANGED (2026-11-14, rows printed as text): the text of the output
        # also counts, for a table that reaches it by another way than print.
        output = writer.text()
        rows = max(int(sum(printed_rows)),
                   calc_output_guard.text_rows(output),
                   sum(count for start, count in made_rows.items()
                       if calc_output_guard.printed(start, output)))
        status.update(scanned=True, held_rows=rows,
                      held_values=found)
    except Exception:  # noqa: BLE001 - the parent holds the output
        status["scanned"] = False
    if blocked:
        status["status"] = "blocked"
    status.update(blocked=blocked,
                  run_seconds=round(time.monotonic() - ran, 3),
                  printed_chars=writer.total,
                  cut=writer.total > writer.written)
    real_out.flush()
    _phase("finished", began)
    _status(status)


if __name__ == "__main__":
    main()
