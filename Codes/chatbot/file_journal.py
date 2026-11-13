"""Cross-platform reversible file operations, with local durable recovery copies.

This is a recovery journal, not a filesystem sandbox. Callers supply their path
policy. No operation permanently deletes user data; replaced paths are retained.
"""
from contextlib import contextmanager
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import threading
import time
import uuid


LOCKS = {}
LOCKS_GUARD = threading.Lock()
CHUNK = 1024 * 1024
RESERVED = ".gld-recovery-"


def sync_directory(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def metadata(path):
    """Include Mac resource forks and attributes in recovery verification."""
    info = path.stat()
    result = {"mode": stat.S_IMODE(info.st_mode)}
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        libc.listxattr.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        libc.listxattr.restype = ctypes.c_ssize_t
        libc.getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                                 ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
        libc.getxattr.restype = ctypes.c_ssize_t
        encoded = os.fsencode(path)
        count = libc.listxattr(encoded, None, 0, 1)
        if count < 0:
            raise OSError(ctypes.get_errno(), "Cannot inspect file attributes")
        names = ctypes.create_string_buffer(count)
        if count and libc.listxattr(encoded, names, count, 1) != count:
            raise ValueError("File attributes changed during inspection.")
        attrs = {}
        for name in sorted(n for n in names.raw.split(b"\0") if n):
            digest = hashlib.sha256()
            if name == b"com.apple.ResourceFork":
                with open(str(path) + "/..namedfork/rsrc", "rb") as resource:
                    while block := resource.read(CHUNK):
                        digest.update(block)
            else:
                size = libc.getxattr(encoded, name, None, 0, 0, 1)
                if size < 0:
                    raise OSError(ctypes.get_errno(), "Cannot inspect extended attribute")
                buffer = ctypes.create_string_buffer(size)
                if libc.getxattr(encoded, name, buffer, size, 0, 1) != size:
                    raise ValueError("Extended attribute changed during inspection.")
                digest.update(buffer.raw)
            attrs[os.fsdecode(name)] = digest.hexdigest()
        result["xattrs"] = attrs
        libc.acl_get_file.argtypes = [ctypes.c_char_p, ctypes.c_int]
        libc.acl_get_file.restype = ctypes.c_void_p
        libc.acl_to_text.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ssize_t)]
        libc.acl_to_text.restype = ctypes.c_void_p
        libc.acl_free.argtypes = [ctypes.c_void_p]
        acl = libc.acl_get_file(encoded, 0x100)  # ACL_TYPE_EXTENDED
        if not acl:
            if ctypes.get_errno() == errno.ENOENT and path.exists():
                result["acl"] = None
                return result
            raise OSError(ctypes.get_errno(), "Cannot inspect file ACL")
        text = None
        try:
            length = ctypes.c_ssize_t()
            text = libc.acl_to_text(acl, ctypes.byref(length))
            if not text:
                raise OSError(ctypes.get_errno(), "Cannot read file ACL")
            result["acl"] = hashlib.sha256(ctypes.string_at(text, length.value)).hexdigest()
        finally:
            if text:
                libc.acl_free(text)
            libc.acl_free(acl)
    elif os.name == "nt":
        import pywintypes
        import win32file
        import win32security
        sd = win32security.GetFileSecurity(str(path), 7)  # owner, group, DACL
        result["security"] = win32security.ConvertSecurityDescriptorToStringSecurityDescriptor(sd, 1, 7)
        streams = {}
        try:
            listed = win32file.FindStreams(str(path))
        except pywintypes.error as error:
            if getattr(error, "winerror", None) != 38:  # No streams on an ordinary directory.
                raise
            listed = []
        for size, name in listed:
            if name == "::$DATA":
                continue
            if path.is_dir():
                raise ValueError("Directories with alternate data streams require a native backup tool.")
            digest = hashlib.sha256()
            with open(str(path) + name, "rb") as stream:
                while block := stream.read(CHUNK):
                    digest.update(block)
            streams[name] = {"bytes": size, "sha256": digest.hexdigest()}
        result["streams"] = streams
    elif hasattr(os, "listxattr"):
        result["xattrs"] = {name: hashlib.sha256(os.getxattr(path, name, follow_symlinks=False)).hexdigest()
                            for name in sorted(os.listxattr(path, follow_symlinks=False))}
    return result


def copy_metadata(source, target):
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        fn = libc.copyfile
        fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
        fn.restype = ctypes.c_int
        if fn(os.fsencode(source), os.fsencode(target), None, 7):  # stat, ACL, xattrs/resource fork
            raise OSError(ctypes.get_errno(), "Cannot preserve Mac file metadata")
    else:
        shutil.copystat(source, target, follow_symlinks=False)
        if os.name == "nt":
            import win32file
            import win32security
            sd = win32security.GetFileSecurity(str(source), 7)
            win32security.SetFileSecurity(str(target), 7, sd)
            if Path(source).is_file():
                for _, name in win32file.FindStreams(str(source)):
                    if name != "::$DATA":
                        with open(str(source) + name, "rb") as reader, open(str(target) + name, "wb") as writer:
                            shutil.copyfileobj(reader, writer, CHUNK)
                            writer.flush()
                            os.fsync(writer.fileno())


def rename_new(source, target):
    """Atomic rename that cannot overwrite a racing destination."""
    if sys.platform == "win32":
        os.rename(source, target)  # Windows rename refuses existing targets.
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        fn, flag = libc.renamex_np, 4
        fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        args = (os.fsencode(source), os.fsencode(target), flag)
    elif hasattr(libc, "renameat2"):
        fn = libc.renameat2
        fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        args = (-100, os.fsencode(source), -100, os.fsencode(target), 1)
    else:
        raise OSError("Atomic no-overwrite rename is unavailable on this platform.")
    fn.restype = ctypes.c_int
    if fn(*args):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))
    sync_directory(source.parent)
    if source.parent != target.parent:
        sync_directory(target.parent)


def atomic_json(path, value):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex)
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)


def no_links(path):
    for parent in (*reversed(path.parents), path):
        if parent.is_symlink() or (hasattr(parent, "is_junction") and parent.is_junction()):
            raise ValueError("Links and junctions are not supported by recovery operations.")


def fingerprint(path, check=lambda: None, validate=lambda p: None):
    """Stream hashes; include empty directories, never follow links or devices."""
    path = Path(path)
    no_links(path)
    if not path.exists():
        return None
    result = {}
    pending = [path]
    while pending:
        check()
        item = pending.pop()
        validate(item)
        no_links(item)
        info = item.lstat()
        key = "." if item == path else item.relative_to(path).as_posix()
        if stat.S_ISDIR(info.st_mode):
            result[key] = {"kind": "directory", **metadata(item)}
            pending.extend(sorted(item.iterdir(), reverse=True))
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            digest = hashlib.sha256()
            with item.open("rb") as stream:
                while block := stream.read(CHUNK):
                    check()
                    digest.update(block)
            details = metadata(item)
            after = item.lstat()
            if (info.st_ino, info.st_dev, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                    after.st_ino, after.st_dev, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError("File changed while taking a recovery snapshot.")
            result[key] = {"kind": "file", **details,
                           "bytes": info.st_size, "sha256": digest.hexdigest()}
        else:
            raise ValueError("Recovery supports regular files and directories, not links or special files.")
    return result


class FileJournal:
    def __init__(self, state, validate, approve, check=lambda: None, roots=()):
        self.state = Path(state).expanduser().absolute()
        no_links(self.state)
        missing = []
        parent = self.state
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        for created in missing:
            sync_directory(created)
            sync_directory(created.parent)
        self.validate, self.approve, self.check = validate, approve, check
        self.roots = [Path(p).resolve() for p in roots]
        with LOCKS_GUARD:
            self.lock = LOCKS.setdefault(str(self.state), threading.RLock())

    @contextmanager
    def locked(self):
        # Serialize separate server instances as well as threads.
        with self.lock:
            path = self.state / "journal.lock"
            no_links(path)
            with path.open("a+b") as stream:
                if os.name == "nt":
                    import msvcrt
                    if stream.tell() == 0:
                        stream.write(b"0")
                        stream.flush()
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    yield
                finally:
                    if os.name == "nt":
                        stream.seek(0)
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def path(self, value):
        path = Path(value).expanduser().absolute()
        if ".." in path.parts or any(p.startswith(RESERVED) for p in path.parts):
            raise ValueError("Traversal and internal recovery paths are not allowed.")
        no_links(path)
        if path == self.state or path.is_relative_to(self.state) or self.state.is_relative_to(path):
            raise ValueError("The recovery journal and its containing folders cannot be modified.")
        self.validate(path)
        return path

    def snap(self, path):
        return fingerprint(self.path(path), self.check, self.validate_entry)

    def validate_entry(self, path):
        if any(p.startswith(RESERVED) for p in path.parts):
            raise ValueError("Recovery storage cannot be included in a folder operation.")
        self.validate(path)

    def copy(self, source, target, expected):
        def copy_one(src, dst):
            self.check()
            no_links(Path(src))
            if os.name == "nt":
                import pywintypes
                import win32file
                cancelled = []

                def progress(*args):
                    try:
                        self.check()
                    except BaseException as error:
                        cancelled.append(error)
                        return 1  # PROGRESS_CANCEL
                    return 0  # PROGRESS_CONTINUE

                try:
                    # Native copy preserves NTFS alternate streams and security.
                    win32file.CopyFileEx(str(src), str(dst), progress, None, False, 1)
                except pywintypes.error:
                    if cancelled:
                        raise cancelled[0]
                    raise
                return str(dst)
            fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with open(src, "rb") as reader, os.fdopen(fd, "wb") as writer:
                while block := reader.read(CHUNK):
                    self.check()
                    writer.write(block)
                writer.flush()
                os.fsync(writer.fileno())
                copy_metadata(src, dst)
                os.fsync(writer.fileno())
            return str(dst)

        def copy_tree(src, dst):
            self.check()
            no_links(src)
            if src.is_dir():
                dst.mkdir(mode=0o700)
                for child in src.iterdir():
                    copy_tree(child, dst / child.name)
                copy_metadata(src, dst)
                sync_directory(dst)
            else:
                copy_one(src, dst)

        copy_tree(source, target)
        sync_directory(target.parent)
        if fingerprint(target, self.check) != expected:
            raise ValueError("Recovery copy verification failed; originals were kept.")

    def read(self, operation_id):
        if not isinstance(operation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", operation_id):
            raise ValueError("Use the operation_id returned by a file operation.")
        path = self.state / operation_id / "record.json"
        no_links(path)
        return json.loads(path.read_text(encoding="utf-8"))

    def history(self, offset=0, limit=30):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Use a nonnegative offset and limit between 1 and 100.")
        paths = sorted(self.state.glob("*/record.json"), key=lambda p: p.parent.name)
        records = []
        for path in paths:
            no_links(path)
            record = json.loads(path.read_text(encoding="utf-8"))
            try:
                for entry in record["entries"]:
                    self.path(entry["path"])
            except (ValueError, PermissionError):
                continue  # A changed/revoked workspace must not leak old paths.
            records.append({k: record.get(k) for k in ("operation_id", "action", "created", "status", "paths", "undoes")})
        records.sort(key=lambda r: r["created"], reverse=True)
        return {"operations": records[offset:offset + limit],
                "next_offset": offset + limit if offset + limit < len(records) else None}

    def apply(self, action, path=None, destination=None, content=None, paths=None):
        with self.locked():
            self.check()
            if action not in {"move", "copy", "trash", "write", "mkdir", "checkpoint"}:
                raise ValueError("Unknown file operation.")
            if action == "checkpoint":
                selected = [self.path(p) for p in paths or []]
                if not selected:
                    raise ValueError("Select at least one checkpoint path.")
            else:
                source = self.path(path)
                selected = [source]
                if action in {"move", "copy"}:
                    target = self.path(destination)
                    if target.exists():
                        raise FileExistsError("Use a new destination path; tree operations never merge or overwrite.")
                    if not source.exists():
                        raise FileNotFoundError(str(source))
                    selected.append(target)
                elif action == "trash" and not source.exists():
                    raise FileNotFoundError(str(source))
                elif action == "write" and (not isinstance(content, str) or source.is_dir()):
                    raise ValueError("Text writes require a string and a file path.")
                elif action == "mkdir" and source.exists():
                    raise FileExistsError(str(source))
            for index, p in enumerate(selected):
                if any(p == other or p.is_relative_to(other) or other.is_relative_to(p) for other in selected[:index]):
                    raise ValueError("Operation paths cannot overlap or contain one another.")
                if action != "checkpoint" and not p.parent.is_dir():
                    raise ValueError("Destination parent must exist. Create it with make_dir first.")
            before = [self.snap(p) for p in selected]
            proposal = {"tool": action + "_path", "paths": list(map(str, selected)),
                        "entries": sum(len(s or {}) for s in before),
                        "bytes": sum(v.get("bytes", 0) for s in before for v in (s or {}).values()),
                        "content": content if action == "write" else None,
                        "reversible": True}
            if self.approve(proposal) is not True:
                return {"ok": False, "status": "denied", "error": "Nothing changed."}
            self.check()
            if [self.snap(p) for p in selected] != before:
                raise ValueError("Paths changed during approval; nothing changed.")
            modified = [action != "copy" or i != 0 for i in range(len(selected))]
            record = self.begin(action, selected, before, modified=modified)
            folder = self.state / record["operation_id"]
            try:
                self.check()
                if [self.snap(p) for p in selected] != before:
                    raise ValueError("Paths changed after backup; nothing changed.")
                expected_after = list(before)
                if action == "checkpoint":
                    pass
                elif action in {"copy", "move"}:
                    expected_after[1] = before[0]
                    if action == "move":
                        expected_after[0] = None
                        try:
                            rename_new(source, target)
                        except OSError as error:
                            if error.errno != errno.EXDEV:
                                raise
                            self.deliver(folder / "0", target, before[0], record)
                            if self.snap(source) != before[0]:
                                raise ValueError("Source changed; destination was copied but source was kept.")
                            self.retain(source, record, before[0])
                    else:
                        self.deliver(folder / "0", target, before[0], record)
                elif action == "trash":
                    expected_after[0] = None
                    self.retain(source, record, before[0])
                else:
                    stage = source.parent / (RESERVED + uuid.uuid4().hex)
                    record["staging"].append(str(stage))
                    self.save(record)
                    if action == "mkdir":
                        stage.mkdir(mode=0o700)
                    else:
                        fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                        with os.fdopen(fd, "w", encoding="utf-8", newline="") as output:
                            output.write(content)
                            output.flush()
                            if before[0] is not None:
                                copy_metadata(source, stage)
                            os.fsync(output.fileno())
                    expected_after[0] = fingerprint(stage, self.check)
                    if before[0] is not None:
                        if self.snap(source) != before[0]:
                            raise ValueError("Destination changed; nothing replaced.")
                        self.retain(source, record, before[0])
                    rename_new(stage, source)
                observed = [self.snap(p) for p in selected]
                if any(changed and got != expected for changed, got, expected in zip(modified, observed, expected_after)):
                    raise ValueError("A path changed during publication; review recovery before restoring.")
                record["after"] = expected_after
                record["status"] = "checkpoint" if action == "checkpoint" else "completed"
                self.save(record)
                return {"ok": True, "operation_id": record["operation_id"], "paths": record["paths"],
                        "status": record["status"], "reversible": True}
            except BaseException:
                record["status"] = "needs_review"
                self.save(record)
                raise RuntimeError("Operation interrupted. Recovery data retained; inspect operation " + record["operation_id"])

    def begin(self, action, paths, before, modified=None, **extra):
        operation_id = uuid.uuid4().hex
        folder = self.state / operation_id
        folder.mkdir(mode=0o700)
        sync_directory(self.state)
        record = {"operation_id": operation_id, "action": action, "status": "preparing",
                  "created": time.time(), "paths": list(map(str, paths)), "staging": [], "retained": [],
                  "modified": modified if modified is not None else [True] * len(paths),
                  "entries": [{"path": str(p), "before": snap, "backup": str(i) if snap is not None else None}
                              for i, (p, snap) in enumerate(zip(paths, before))], **extra}
        self.save(record)
        for index, (path, expected) in enumerate(zip(paths, before)):
            if expected is not None:
                self.copy(path, folder / str(index), expected)
            if self.snap(path) != expected:
                raise ValueError("Source changed during backup; no user paths changed.")
        record["status"] = "prepared"
        sync_directory(folder)
        sync_directory(self.state)
        self.save(record)
        return record

    def save(self, record):
        atomic_json(self.state / record["operation_id"] / "record.json", record)

    def retain(self, path, record, expected):
        # Same-volume rename, including when the journal is on a different drive.
        folder = self.state / record["operation_id"]
        hold = (folder / ("retained-" + uuid.uuid4().hex)
                if path.stat().st_dev == folder.stat().st_dev
                else self.volume_store(path) / uuid.uuid4().hex)
        record["retained"].append({"from": str(path), "path": str(hold)})
        self.save(record)
        self.check()
        self.path(path)
        rename_new(path, hold)
        if fingerprint(hold, self.check) != expected:
            raise ValueError("A path changed while being retained; its latest contents are in recovery storage.")

    def volume_store(self, path):
        device = path.stat().st_dev
        roots = [root for root in self.roots if path.is_relative_to(root) and path != root
                 and root.stat().st_dev == device]
        if not roots:
            raise ValueError("Select a workspace on the source volume before a cross-volume removal.")
        root = max(roots, key=lambda p: len(p.parts))
        no_links(root)
        folder = root / (RESERVED + hashlib.sha256(str(self.state).encode()).hexdigest()[:16])
        no_links(folder)
        try:
            folder.mkdir(mode=0o700)
        except FileExistsError:
            marker = folder / "owner.json"
            no_links(marker)
            if json.loads(marker.read_text()) != {"journal": str(self.state)}:
                raise ValueError("Recovery volume directory belongs to a different journal.")
        else:
            atomic_json(folder / "owner.json", {"journal": str(self.state)})
            sync_directory(root)
        return folder

    def deliver(self, backup, target, expected, record):
        stage = target.parent / (RESERVED + uuid.uuid4().hex)
        record["staging"].append(str(stage))
        self.save(record)
        self.copy(backup, stage, expected)
        self.check()
        self.path(target)
        rename_new(stage, target)

    def rollback(self, operation_id):
        with self.locked():
            previous = self.read(operation_id)
            if previous["status"] not in {"completed", "checkpoint", "needs_review", "prepared"}:
                raise ValueError("Operation is not ready for rollback. Preparing records contain no committed changes.")
            # Read-only dependencies (a copy's source) are not part of its undo.
            selected = [(i, entry) for i, entry in enumerate(previous["entries"])
                        if previous.get("modified", [True] * len(previous["entries"]))[i]]
            entries = [entry for _, entry in selected]
            paths = [self.path(entry["path"]) for entry in entries]
            current = [self.snap(p) for p in paths]
            modified = [True] * len(paths)
            # A checkpoint intentionally authorizes replacement of later edits;
            # an incomplete operation requires the same explicit recovery review.
            if previous["status"] == "completed" and current != [previous["after"][i] for i, _ in selected]:
                raise ValueError("Rollback conflict: a path changed afterward. Nothing changed. Use a reviewed checkpoint restore.")
            for entry in entries:
                if entry["backup"] is not None:
                    saved = self.state / operation_id / entry["backup"]
                    if fingerprint(saved, self.check) != entry["before"]:
                        raise ValueError("Recovery copy is damaged; nothing changed.")
            proposal = {"tool": "rollback_file_operation", "operation_id": operation_id,
                        "paths": list(map(str, paths)), "status": previous["status"],
                        "reversible": True, "replaces_later_edits": previous["status"] != "completed"}
            if self.approve(proposal) is not True:
                return {"ok": False, "status": "denied", "error": "Nothing changed."}
            if [self.snap(p) for p in paths] != current:
                raise ValueError("Paths changed during approval; nothing changed.")
            undo = self.begin("rollback", paths, current, modified=modified, undoes=operation_id)
            try:
                expected_after = list(current)
                for i, (path, entry, expected, changed) in enumerate(zip(paths, entries, current, modified)):
                    self.check()
                    if not changed:
                        continue
                    if self.snap(path) != expected:
                        raise ValueError("Path changed during rollback.")
                    expected_after[i] = entry["before"]
                    if expected == entry["before"]:
                        continue
                    if expected is not None:
                        self.retain(path, undo, expected)
                    if entry["before"] is not None:
                        self.deliver(self.state / operation_id / entry["backup"], path, entry["before"], undo)
                observed = [self.snap(p) for p in paths]
                if any(changed and got != expected for changed, got, expected in zip(modified, observed, expected_after)):
                    raise ValueError("A path changed during restore; recovery review is required.")
                undo["after"] = expected_after
                undo["status"] = "completed"
                self.save(undo)
                previous["status"] = "rolled_back"
                previous["rollback_id"] = undo["operation_id"]
                self.save(previous)
                return {"ok": True, "operation_id": undo["operation_id"], "undoes": operation_id,
                        "status": "completed", "reversible": True}
            except BaseException:
                undo["status"] = "needs_review"
                self.save(undo)
                raise RuntimeError("Rollback interrupted. Recovery data retained; inspect operation " + undo["operation_id"])
