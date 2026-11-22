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
   armed, and starts its own end (own_end): at its own time limit, and
   when the program that started it is gone. The child has no stdin pipe
   and never reads stdin;
2. imports pandas, numpy and pyreadstat and loads one dataset into memory:
   ``df`` holds the codes, ``labels`` the value labels and ``varlabels`` the
   variable labels. With ``mask`` in the job, each named column (a row key
   or an identifier) gets the numbers 1 to N in place of its values. A
   .dta whose text is not UTF-8 reads again with the next encoding of
   DTA_ENCODINGS (read_stata);
3. replaces ``_posixsubprocess.fork_exec`` with a refusal, because a direct
   call of it raises no audit event;
4. arms the audit hook (sys.addaudithook);
5. runs the code. A last bare expression prints, as in a notebook. stdout
   and stderr go to a capped writer that writes through to the real stdout,
   so a killed run keeps what it printed. The code gets the helper
   read_data(path), which loads another data file of the root folder
   through the guard (make_read_data);
6. writes one line, ``CALC_STATUS {json}``, on the real stderr.

The serve form (``serve`` in the first job, written by calc.run_python):
the process deletes each job file when it reads it, loads every column of
the data one time, and adds the audit hook one time. Each job then gets a
deep copy of its columns and of the labels, a new namespace, the display
options again and the scratch folder as its working folder, and the guard
reads the folders of that job (make_guard configure). After the output the
process writes ``CALC_END <token>`` on stdout, then its status line. Then
it looks for the next job file about 20 times each second. A job with a
column that the data does not have gets a load_error, and the process
waits for the next job. The parent ends the process at a time limit, a
stop and the end of the program.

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
  installation, the dataset, the scratch folder, and after a typed yes or
  with the form "run" of the Calculator the survey folder);
- in a masked mount, a read of any file other than the Python
  installation, and after a typed yes or with the form "run" the survey
  folder. A reread of the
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
from typing import Any, Callable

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
               values=None, also: list[str] | tuple = ()) -> tuple:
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
    of a file that holds row values is refused (added 2026-11-12).

    ``also`` names more files that hold the same data as ``dataset``. The
    calculation process loads a local copy of the survey file, so the copy
    is ``dataset`` and the survey file is in ``also``. The rule of the
    dataset holds for each of them: a masked mount reads none of them.

    The state holds ``configure(scratch, read_roots, root)``. The process
    of the serve form adds the hook one time and calls configure before
    each job, so the rules read the folders of the current job. configure
    also empties the list of what the hook blocked."""
    library = _library_roots()
    importable = importable_modules()
    outside = ("the masked data" if masked
               else "the data and the scratch folder")
    datasets = [d for d in (_norm(p) for p in (dataset, *also)) if d]
    conf: dict = {}
    blocked: list[dict] = []
    local = threading.local()
    state = {"armed": False}

    def configure(scratch: str, read_roots: list[str],
                  root: str = "") -> None:
        places = list(read_roots) if masked else [scratch, *read_roots]
        conf["scratch"] = _norm(scratch)
        conf["roots"] = [r for r in (_norm(p) for p in places) if r]
        conf["root"] = _norm(root) if root else None
        del blocked[:]

    configure(scratch, read_roots, root)

    def display(detail: str) -> str:
        text = str(detail)
        root_n = conf["root"]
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
        for name in datasets:
            try:
                if os.path.samefile(path, name):
                    return True
            except OSError:
                continue
        return False

    def in_library(path: str) -> bool:
        return any(_inside(path, root) for root in library)

    def readable(path: str) -> bool:
        return path in datasets or any(_inside(path, r)
                                       for r in conf["roots"])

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
            if not _inside(target, conf["scratch"]):
                refuse("a write outside the scratch folder", target)
            return
        if masked and (target in datasets or same_file(target)):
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
                        if not _inside(target, conf["scratch"]):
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
    state["configure"] = configure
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
    counts the rest and drops it."""

    def __init__(self, real, cap: int) -> None:
        self.real = real
        self.cap = cap
        self.written = 0
        self.total = 0

    def write(self, text) -> int:
        text = str(text)
        self.total += len(text)
        room = self.cap - self.written
        if room > 0:
            piece = text[:room]
            self.real.write(piece)
            self.real.flush()
            self.written += len(piece)
        return len(text)

    def flush(self) -> None:
        self.real.flush()

    def isatty(self) -> bool:
        return False


READERS = {".dta": "stata", ".sav": "spss", ".csv": "csv", ".txt": "csv",
           ".tsv": "tsv", ".tab": "tsv", ".xlsx": "excel", ".xls": "excel"}


def _text_reader():
    """The module name_lineage of Codes/datacheck."""
    datacheck = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "datacheck")
    if datacheck not in sys.path:
        sys.path.append(datacheck)
    import name_lineage
    return name_lineage


# The modules that the readers of read_data import on their first use:
# pyreadstat, and narwhals, which pyreadstat imports at its first read.
READER_MODULES = ("pyreadstat", "narwhals")


def preload_readers() -> None:
    """Import the readers of read_data before the guard is armed: the
    modules of READER_MODULES and name_lineage of Codes/datacheck (the rule
    of a .csv). Once the guard is armed, the hook refuses an import of a
    module that is not loaded. A .csv dataset does not need pyreadstat for
    its own load, but read_data of a .dta does. A module that does not load
    is left out, and only a read_data call that needs it fails."""
    import importlib
    for name in READER_MODULES:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - see the docstring
            pass
    try:
        _text_reader()
    except Exception:  # noqa: BLE001 - see the docstring
        pass


def _text_options(path: str) -> dict:
    """The delimiter and the decimal mark of a .csv or a .txt, by the rule
    of data-check (name_lineage in Codes/datacheck), so a semicolon file
    reads as a table. Added (2026-10-26, semicolon CSV). It runs before
    the guard is armed. A .txt with no clear delimiter keeps the comma."""
    name_lineage = _text_reader()
    with open(path, encoding="utf-8-sig", errors="replace",
              newline="") as handle:
        sep = name_lineage.text_delimiter(
            handle, os.path.splitext(path)[1]) or ","
    return {"sep": sep, "decimal": name_lineage.decimal_mark(path, sep)[0]}


# The encodings of a .dta read, in order. None is the default of pyreadstat
# (UTF-8 for a file of Stata 14 or later). Many survey files hold labels in
# a Windows code page, and the default read of such a file stops with
# UnicodeDecodeError. pyreadstat takes the names of iconv. A check on a
# laptop can change the order, so the list stays in one place.
DTA_ENCODINGS = (None, "WINDOWS-1252", "LATIN1")
# The short name of each encoding in the log, the step line and the screen.
ENCODING_NAMES = {None: "default", "WINDOWS-1252": "cp1252",
                  "LATIN1": "latin1"}


def read_stata(path: str, prefer: str | None = None, **options) -> tuple:
    """(df, meta, encoding) of pyreadstat.read_dta. The read tries the
    encodings of DTA_ENCODINGS in order, and ``prefer`` (a short name of
    ENCODING_NAMES) first. A try with the default encoding goes on to the
    next one only at a UnicodeDecodeError. A later try goes on at any
    error, because iconv reports a byte that the code page does not have
    with its own error. When each try fails, the error of the first try
    goes up. ``encoding`` is the short name of the encoding that worked."""
    import pyreadstat
    order = list(DTA_ENCODINGS)
    chosen = next((name for name, short in ENCODING_NAMES.items()
                   if short == prefer), None)
    if chosen in order and chosen != order[0]:
        order.remove(chosen)
        order.insert(0, chosen)
    first: BaseException | None = None
    for encoding in order:
        extra = {"encoding": encoding} if encoding else {}
        try:
            df, meta = pyreadstat.read_dta(path, **options, **extra)
        except UnicodeDecodeError as exc:
            first = first or exc
            continue
        except Exception as exc:  # noqa: BLE001 - see the docstring
            if encoding is None:
                raise
            first = first or exc
            continue
        return df, meta, ENCODING_NAMES.get(encoding, str(encoding))
    raise first if first is not None else ValueError("no encoding to try")


def _names(path: str, kind: str, text: dict | None = None,
           found: dict | None = None) -> list[str]:
    """The column names of the file, read from its header only. For a
    .dta, ``found`` gets the encoding of the read."""
    import pandas as pd
    if kind == "stata":
        _, meta, encoding = read_stata(path, metadataonly=True)
        if found is not None:
            found["encoding"] = encoding
        return list(meta.column_names)
    if kind == "spss":
        import pyreadstat
        _, meta = pyreadstat.read_sav(path, metadataonly=True)
        return list(meta.column_names)
    if kind == "excel":
        return [str(c) for c in pd.read_excel(path, nrows=0).columns]
    sep = (text or {}).get("sep") or ("\t" if kind == "tsv" else ",")
    return [str(c) for c in pd.read_csv(path, sep=sep, nrows=0).columns]


def load(job: dict, found: dict | None = None):
    """(df, labels, varlabels). Codes, not label text, in df. For a .dta,
    ``found`` gets the short name of the encoding of the read."""
    import pandas as pd
    path = job["dataset"]
    kind = READERS.get(os.path.splitext(path)[1].lower())
    if kind is None:
        raise ValueError("no reader for this file type")
    found = {} if found is None else found
    columns = job.get("columns") or None
    text = _text_options(path) if kind == "csv" else None
    if columns:
        names = _names(path, kind, text, found)
        missing = [c for c in columns if c not in names]
        if missing:
            shown = ", ".join(names[:40])
            more = f" and {len(names) - 40} more" if len(names) > 40 else ""
            raise LookupError(f"no column named {missing[0]}. The columns "
                              f"are: {shown}{more}")
    labels: dict = {}
    varlabels: dict = {}
    if kind in ("stata", "spss"):
        if kind == "stata":
            # The header read found the encoding already, so the data read
            # tries it first and does not read the file twice for nothing.
            df, meta, found["encoding"] = read_stata(
                path, prefer=found.get("encoding"), usecols=columns,
                apply_value_formats=False)
        else:
            import pyreadstat
            df, meta = pyreadstat.read_sav(path, usecols=columns,
                                           apply_value_formats=False)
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


def run_code(code: str, namespace: dict) -> None:
    """Run the code. A last bare expression prints, as in a notebook."""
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
def _phase(name: str, began: float, **counts) -> None:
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
# The dump thread writes the file and a new job empties it. One lock keeps
# the two apart.
_STACK_LOCK = threading.Lock()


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
                with _STACK_LOCK:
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


def restart_stack() -> None:
    """Empty the stack file at the start of a job. The process serves many
    jobs, and a stalled answer must show a dump of the current job only."""
    with _STACK_LOCK:
        if _STACK is None:
            return
        try:
            _STACK.seek(0)
            _STACK.truncate()
        except (OSError, ValueError):
            pass


# The exit code of a child that ended itself (own_end).
OWN_END_EXIT = 3
# The parent watch off Windows reads the parent process id this often.
PARENT_POLL_SECONDS = 2.0
# The Windows names of the parent watch (OpenProcess, WaitForSingleObject).
SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0


def _kernel32():
    """kernel32 with the two functions of the Windows parent watch."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL,
                                   wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    return kernel


def watch_windows_parent(pid: int, kernel=None,
                         end: Callable[[int], Any] = os._exit
                         ) -> threading.Thread | None:
    """End the child when the process ``pid`` ends, on Windows.

    The child opens the process with the right SYNCHRONIZE, and a daemon
    thread waits on the handle with no time limit. When the wait returns,
    the program is gone, and the thread calls ``end(OWN_END_EXIT)``. The
    watch reads no pipe. A pending read of stdin froze the child in an
    import on a laptop, so the child never reads stdin.

    Call this before the guard is armed. The hook refuses each ctypes
    event after that, and the wait raises its event when it starts. This
    function returns after the thread starts. The thread then calls the
    wait at once, and the guard is armed only after the imports and the
    load of the data, so the wait starts first. When the handle
    cannot be opened, the child runs with no watch, and the result is
    None. ``kernel`` and ``end`` are for a test."""
    try:
        kernel = kernel if kernel is not None else _kernel32()
        handle = kernel.OpenProcess(SYNCHRONIZE, False, int(pid))
    except Exception:  # noqa: BLE001 - the run goes on with no watch
        return None
    if not handle:
        return None
    waiting = threading.Event()

    def wait() -> None:
        waiting.set()
        if kernel.WaitForSingleObject(handle, INFINITE) == WAIT_OBJECT_0:
            end(OWN_END_EXIT)

    thread = threading.Thread(target=wait, name="calc-parent-watch",
                              daemon=True)
    thread.start()
    waiting.wait(5)
    return thread


def watch_posix_parent(pid: int, every: float = PARENT_POLL_SECONDS,
                       end: Callable[[int], Any] = os._exit,
                       parent: Callable[[], int] = os.getppid
                       ) -> threading.Thread:
    """End the child when its parent process is gone, on macOS and Linux.

    A daemon thread reads the parent process id every ``every`` seconds.
    When the parent ends, the system gives the child a new parent, so the
    value changes, and the thread calls ``end(OWN_END_EXIT)``. os.getppid
    raises no audit event, so the guard does not see the watch. A child
    whose parent ``pid`` ended before this start already has the parent 1,
    and it ends at once. ``end`` and ``parent`` are for a test."""
    first = parent()
    if first == 1 and int(pid) != 1:
        end(OWN_END_EXIT)

    def loop() -> None:
        while True:
            time.sleep(every)
            if parent() != first:
                end(OWN_END_EXIT)
                return

    thread = threading.Thread(target=loop, name="calc-parent-watch",
                              daemon=True)
    thread.start()
    return thread


def job_limit(job: dict) -> Callable[[], Any]:
    """Arm the time limit ``child_limit`` of one job, and return the
    function that disarms it. On macOS and Linux this is SIGALRM with its
    default action, so the system ends the process also while the code
    holds the interpreter lock. On Windows a timer thread ends it."""
    limit = job.get("child_limit")
    if not isinstance(limit, (int, float)) or isinstance(limit, bool) \
            or limit <= 0:
        return lambda: None
    if hasattr(signal, "alarm"):
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.alarm(max(1, math.ceil(limit)))
        return lambda: signal.alarm(0)
    timer = threading.Timer(limit, os._exit, args=(OWN_END_EXIT,))
    timer.daemon = True
    timer.start()
    return timer.cancel


def own_end(job: dict, limit: bool = True) -> None:
    """End the child at its own time limit and when the program is gone.

    The parent kills the child at the time limit, and at its normal end.
    A signal can end the program with no clean-up (a closed terminal
    window, a kill), and the child runs in its own session, so that signal
    does not reach it. So the child ends itself:

    * at ``child_limit`` seconds. On macOS and Linux this is SIGALRM with
      its default action, so the system ends the child also while the code
      holds the interpreter lock. On Windows a timer thread ends it;
    * with ``parent_pid`` (the process id of the program), when that
      process is gone: watch_windows_parent on Windows, and
      watch_posix_parent elsewhere. A job with no parent_pid starts no
      watch.

    The code reads an empty stdin, so input() stops at once with EOFError.

    With ``limit`` False the time limit is left out. The serve form arms
    the limit of each job with job_limit.
    """
    if limit:
        job_limit(job)
    sys.stdin = io.StringIO()
    pid = job.get("parent_pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return
    if os.name == "nt":
        watch_windows_parent(pid)
    else:
        watch_posix_parent(pid)


# The serve form looks for the next job file this often (about 20 times
# each second).
JOB_POLL_SECONDS = 0.05


def _drop(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def wait_for_job(path: str, every: float = JOB_POLL_SECONDS) -> dict | None:
    """The next job of the serve form. The parent writes the job file with
    a rename, so the file is whole when it shows. The file goes at once,
    before the guard is armed, because it holds the folders of the run.
    None for a file that is not a job."""
    while True:
        try:
            with open(path, encoding="utf-8") as handle:
                job = json.load(handle)
        except FileNotFoundError:
            time.sleep(every)
            continue
        except (OSError, ValueError):
            _drop(path)
            return None
        _drop(path)
        return job if isinstance(job, dict) else None


def job_frame(data, labels: dict, varlabels: dict, columns) -> tuple:
    """(df, labels, varlabels) of one job: a deep copy of the named columns,
    or of the whole frame, and copies of the labels. So a run cannot change
    the data of a later run. The columns keep the order of the file, as a
    read with usecols gives them. A missing column gives the LookupError
    of the load."""
    if columns:
        names = [str(c) for c in data.columns]
        missing = [c for c in columns if c not in names]
        if missing:
            shown = ", ".join(names[:40])
            more = f" and {len(names) - 40} more" if len(names) > 40 else ""
            raise LookupError(f"no column named {missing[0]}. The columns "
                              f"are: {shown}{more}")
        wanted = set(columns)
        keep = [c for c in data.columns if c in wanted]
        df = data[keep].copy(deep=True)
    else:
        keep = list(data.columns)
        df = data.copy(deep=True)
    kept = set(keep)
    return (df, {k: dict(v) for k, v in labels.items() if k in kept},
            {k: v for k, v in varlabels.items() if k in kept})


# INVENTED limit: the files of read_data with a fallback encoding that one
# status line names at most (calc.READ_ENCODINGS_KEPT has the same value).
READ_ENCODINGS_KEPT = 10


def make_read_data(state: dict, root: str, used: list) -> Callable:
    """The helper read_data(path, columns=None) of one job.

    The helper loads another data file of the root folder (the survey
    folder or the workspace) by its path inside the root, with the readers
    of load(). The result is a frame of the codes. The helper runs while
    the guard is armed, so each read meets the rules of the hook: a path
    outside the root, the household list, a file of approved values and,
    in a masked mount, the dataset and its local copy are refused. The
    helper checks the path itself first, because a reader can open its
    file in C, where the hook sees nothing. A .dta reads with the encoding
    fallback of read_stata, and ``used`` gets [path, encoding] of each
    file that needed a fallback encoding."""
    base = _norm(root) if root else None

    def read_data(path, columns=None):
        if not isinstance(path, str) or not path.strip():
            raise ValueError("read_data takes the path of one data file "
                             "inside the folder, as text")
        if columns is not None and not (
                isinstance(columns, (list, tuple))
                and all(isinstance(c, str) and c for c in columns)):
            raise ValueError("read_data takes columns as a list of names")
        if base is None:
            state["refuse"]("a read_data call with no root folder", path)
        target = _norm(os.path.join(root, path))
        if target is None or not _inside(target, base):
            state["refuse"]("a read outside the root folder", path)
        if READERS.get(os.path.splitext(target)[1].lower()) is None:
            raise ValueError("read_data reads only these files: "
                             + ", ".join(sorted(READERS)))
        state["check"](target, False)
        found: dict = {}
        df, _, _ = load({"dataset": target,
                         "columns": list(columns) if columns else None},
                        found)
        encoding = found.get("encoding")
        if encoding and encoding != "default" \
                and len(used) < READ_ENCODINGS_KEPT:
            rel = os.path.relpath(target, base).replace(os.sep, "/")
            if [rel, encoding] not in used:
                used.append([rel, encoding])
        return df

    return read_data


def _end_line(token) -> None:
    """The end line of a served job on stdout: the parent reads the output
    up to this line. The random token of the job keeps the output of two
    jobs apart."""
    if isinstance(token, str) and token:
        sys.__stdout__.write(f"CALC_END {token}\n")
        sys.__stdout__.flush()


def _load_error(exc: BaseException) -> dict:
    text = str(exc) if isinstance(exc, LookupError) and exc.args else (
        f"{type(exc).__name__}: {str(exc)[:500]}")
    return {"status": "load_error", "error": text.strip("'\"")}


def main() -> None:
    began = time.monotonic()
    arm_diagnosis(sys.argv)
    _phase("started", began)
    native = block_native_libraries()
    job_path = sys.argv[1]
    with open(job_path, encoding="utf-8") as handle:
        job = json.load(handle)
    # CHANGED (2026-11-20, one process for each dataset): with "serve" the
    # process loads the data one time and then runs one job after another.
    # The job file goes before the guard is armed.
    serve = bool(job.get("serve"))
    if serve:
        _drop(job_path)
    own_end(job, limit=not serve)
    readiness = job.get("readiness")
    if readiness and readiness not in sys.path:
        sys.path.append(readiness)
    import household_guard
    import row_values_guard

    started = time.monotonic()
    found: dict = {}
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
        # The serve form loads every column, because a later job can name
        # other columns. Each job then takes its own columns (job_frame).
        data, labels, varlabels = load(
            dict(job, columns=None) if serve else job, found)
        masked_names = list(job.get("mask") or [])
        mask(data, labels, masked_names)
        if masked_names:
            # mask() replaces the named columns, but the other columns of the
            # loaded block stay views on the array that holds the real
            # identifiers (df[c].to_numpy().base). A deep copy gives each
            # column a new array, and the old block goes.
            data = data.copy(deep=True)
            gc.collect()
    except Exception as exc:  # noqa: BLE001 - said to the parent
        _end_line(job.get("token"))
        _status(_load_error(exc))
        return
    loaded = {"seconds": round(time.monotonic() - started, 3),
              "read": round(time.monotonic() - read_began, 3)}
    # The encoding is a name of ENCODING_NAMES, never a value of the data.
    encoding = {"encoding": found["encoding"]} if found.get("encoding") \
        else {}
    # CHANGED (2026-11-14, the code helpers). The helpers come before the
    # guard is armed: they read the code lists of resources/, and such a
    # read after arming is a flagged read. A helper failure leaves the
    # helpers out. The start of the script took the script folder out of
    # sys.path, so it goes back in for this import only.
    # CHANGED (2026-11-14, owner decision): the output check is gone. The
    # calculation prints what the program prints.
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    try:
        import calc_helpers
        helpers = calc_helpers.build()
    except Exception:  # noqa: BLE001 - the code then gets a NameError
        helpers = {}
    finally:
        sys.path.remove(here)
    # Added (2026-11-20, read_data): read_data runs after the guard is
    # armed, and the guard then refuses an import of a module that is not
    # loaded yet. So the readers of read_data load now.
    preload_readers()
    hook, blocked, state = make_guard(job["scratch"],
                                      job.get("read_roots") or [],
                                      job["dataset"], household_guard,
                                      job.get("root") or "",
                                      masked=bool(job.get("masked")),
                                      native=native,
                                      values=row_values_guard,
                                      also=[job["source"]]
                                      if job.get("source") else [])
    stub_fork_exec(state)
    guard_native(state)
    # The hook is added one time. Python cannot remove an audit hook, and
    # its rules read the folders of the current job (configure).
    sys.addaudithook(hook)
    context = {"np": np, "pd": pd, "data": data, "labels": labels,
               "varlabels": varlabels, "helpers": helpers, "state": state,
               "blocked": blocked, "encoding": encoding, "loaded": loaded,
               "home": os.getcwd(), "real_out": sys.stdout,
               "printing": np.get_printoptions()}
    first = True
    while True:
        run_job(job, context, began if first else time.monotonic(), first,
                limit=serve)
        if not serve:
            return
        first = False
        job = wait_for_job(job_path)
        while job is None:
            # A file that is not a job gets an error status, and the
            # process waits for the next job.
            _status({"status": "error",
                     "error": "the job file could not be read"})
            job = wait_for_job(job_path)
        restart_stack()


def run_job(job: dict, context: dict, began: float, first: bool,
            limit: bool) -> None:
    """Run the code of one job on its own frame and write its result: the
    output on stdout, the end line, and the status line on stderr.

    Before the run the four display options of pandas and the print
    options of numpy are set again, the working folder is the scratch
    folder, and the namespace is new. After the run the working folder is
    the folder of the process again, and the frame of the run goes."""
    np, pd = context["np"], context["pd"]
    state, blocked = context["state"], context["blocked"]
    real_out = context["real_out"]
    token = job.get("token")
    started = time.monotonic()
    disarm = job_limit(job) if limit else (lambda: None)
    try:
        df, labels, varlabels = job_frame(context["data"], context["labels"],
                                          context["varlabels"],
                                          job.get("columns") or None)
    except Exception as exc:  # noqa: BLE001 - said to the parent
        disarm()
        _end_line(token)
        _status(_load_error(exc))
        return
    loaded = context["loaded"]
    encoding = context["encoding"]
    status: dict = {"status": "ok", "rows": int(df.shape[0]),
                    "columns": int(df.shape[1]),
                    "load_seconds": (loaded["seconds"] if first else round(
                        time.monotonic() - started, 3)), **encoding}
    _phase("loaded", began, rows=int(df.shape[0]), columns=int(df.shape[1]),
           read=loaded["read"] if first else 0.0, **encoding)
    pd.set_option("display.max_rows", 60)
    pd.set_option("display.max_columns", 30)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 40)
    np.set_printoptions(**context["printing"])
    # The files that read_data read with a fallback encoding in this job.
    used: list = []
    namespace = {"__name__": "__calculation__", "df": df, "pd": pd,
                 "np": np, "labels": labels, "varlabels": varlabels,
                 **context["helpers"],
                 "read_data": make_read_data(state, job.get("root") or "",
                                             used)}
    scratch = job["scratch"]
    state["configure"](scratch, job.get("read_roots") or [],
                       job.get("root") or "")
    try:
        os.makedirs(scratch, exist_ok=True)
        os.chdir(scratch)
    except OSError:
        pass
    sys.stdin = io.StringIO()
    _phase("armed", began)
    writer = CappedWriter(real_out, int(job.get("output_cap", 64_000)))
    ran = time.monotonic()
    state["armed"] = True
    sys.stdout = writer
    sys.stderr = writer
    try:
        run_code(job["code"], namespace)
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
    disarm()
    try:
        os.chdir(context["home"])
    except OSError:
        pass
    if blocked:
        status["status"] = "blocked"
    status.update(blocked=list(blocked),
                  run_seconds=round(time.monotonic() - ran, 3),
                  printed_chars=writer.total,
                  cut=writer.total > writer.written)
    if used:
        status["read_encodings"] = list(used)
    namespace.clear()
    del namespace, df, labels, varlabels
    gc.collect()
    real_out.flush()
    _phase("finished", began)
    _end_line(token)
    _status(status)


if __name__ == "__main__":
    main()
