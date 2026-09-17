"""Drive ownership tests run offline; no Windows mappings are changed."""
from contextlib import nullcontext
from pathlib import Path, PureWindowsPath
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import short_paths as short


@pytest.mark.parametrize("style", ["native", "forward", "repr"])
def test_display_path_text_handles_windows_alias_spellings(style):
    durable = "C:\\Survey folder\\Work\\harmonization-prep"
    active = "X:\\"
    value, expected = "X:\\varprofile\\book.xlsx", durable + "\\varprofile\\book.xlsx"
    if style == "forward":
        value, expected = value.lower().replace("\\", "/"), expected.replace("\\", "/")
    elif style == "repr":
        value, expected = repr(value), repr(expected)
    assert short.display_path_text("Done: " + value, active, durable) == "Done: " + expected


def test_display_path_text_preserves_unrelated_paths_and_root_prefix_neighbors():
    value = "/tmp/short/book.xlsx /tmp/short-other/book.xlsx /other/tmp/short/book.xlsx /raw/data.dta"
    assert short.display_path_text(value, "/tmp/short", "/survey/Work") == (
        "/survey/Work/book.xlsx /tmp/short-other/book.xlsx /other/tmp/short/book.xlsx /raw/data.dta")


def test_display_path_text_accepts_path_and_exception_objects_without_io():
    assert short.display_path_text(Path("/short/report.md"), "/short", "/survey/Work") == "/survey/Work/report.md"
    error = FileNotFoundError(2, "Missing", "X:\\varprofile\\book.xlsx")
    assert "X:" not in short.display_path_text(error, "X:\\", "C:\\survey\\Work")
    assert short.display_path_text(error, "X:\\", "X:\\") == str(error)


class Backend:
    def __init__(self):
        self.mappings = {}
        self.reserved = set()
        self.created, self.removed, self.verified = [], [], []
        self.create_error = None
        self.access_error = None
        self.create_hook = lambda letter, target: None
        self.remove_hook = lambda letter, target: None
        self.inventory_hook = lambda: None

    def occupied_letters(self):
        self.inventory_hook()
        return self.reserved | set(self.mappings)

    def mapping(self, letter):
        return self.mappings.get(letter, ())

    def create(self, letter, target):
        assert letter not in self.mappings, "never overwrite any observed mapping"
        if self.create_error:
            raise self.create_error
        self.mappings[letter] = (target,)
        self.created.append((letter, target))
        self.create_hook(letter, target)

    def verify_access(self, alias, canonical):
        self.verified.append((alias, canonical))
        if self.access_error:
            raise self.access_error

    def remove_exact(self, letter, target):
        self.remove_hook(letter, target)
        self.removed.append((letter, target))
        remaining = list(self.mappings.get(letter, ()))
        if target in remaining:
            remaining.remove(target)
        if remaining:
            self.mappings[letter] = tuple(remaining)
        else:
            self.mappings.pop(letter, None)


@pytest.fixture
def windows(monkeypatch):
    backend = Backend()
    monkeypatch.setattr(short, "IS_WINDOWS", True)
    monkeypatch.setattr(short, "_backend", lambda: backend)
    # The context's native filesystem uses pytest's POSIX temporary directory;
    # only its NT device target spelling is emulated. Real conversion is tested below.
    monkeypatch.setattr(short, "_raw_target", lambda root: "\\??\\C:" + str(root).replace("/", "\\"))
    return backend


@pytest.mark.parametrize("windows_host,enabled", [(False, True), (True, False)])
def test_passthrough_does_not_resolve_create_or_inspect(tmp_path, monkeypatch, windows_host, enabled):
    monkeypatch.setattr(short, "IS_WINDOWS", windows_host)
    monkeypatch.setattr(short, "_backend", lambda: pytest.fail("backend must not be consulted"))
    path = tmp_path / "not created"
    with short.short_output_path(path, enabled=enabled) as output:
        assert output == path and not path.exists()
    assert not path.exists()


def test_owned_alias_is_verified_and_removed_but_directory_and_files_remain(tmp_path, windows):
    root = tmp_path / "nested" / "output"
    with short.short_output_path(root) as output:
        assert output == Path("Z:/")
        assert root.is_dir()
        (root / "report.txt").write_text("keep this output")
        assert windows.verified == [(output, root.resolve())]
        assert not windows.removed
    assert windows.created == windows.removed
    assert not windows.mappings
    assert (root / "report.txt").read_text() == "keep this output"


def test_existing_mappings_and_reserved_network_letters_are_never_reused(tmp_path, windows):
    root = tmp_path / "output"
    target = "\\??\\C:" + str(root.resolve()).replace("/", "\\")
    windows.mappings = {"Z:": (target,), "X:": ("\\Device\\HarddiskVolume7",)}
    windows.reserved = {"Y:", "W:"}
    original = windows.mappings.copy()
    with short.short_output_path(root) as output:
        assert output == Path("V:/")
    assert windows.mappings == original
    assert [letter for letter, _ in windows.removed] == ["V:"]


def test_nested_contexts_own_different_letters(tmp_path, windows):
    with short.short_output_path(tmp_path / "one") as first:
        with short.short_output_path(tmp_path / "two") as second:
            assert first == Path("Z:/") and second == Path("Y:/")
        assert set(windows.mappings) == {"Z:"}
    assert not windows.mappings


def test_no_free_letter_fails_without_reuse_or_cleanup(tmp_path, windows):
    windows.reserved = set(short._LETTERS)
    with pytest.raises(short.ShortPathError, match="No unused drive letter"):
        with short.short_output_path(tmp_path / "output"):
            pytest.fail("must not yield")
    assert not windows.created and not windows.removed


def test_letter_becoming_occupied_before_creation_is_not_overwritten(tmp_path, windows):
    calls = 0
    def race():
        nonlocal calls
        calls += 1
        if calls == 2:
            windows.mappings["Z:"] = ("foreign",)
    windows.inventory_hook = race
    with pytest.raises(short.ShortPathError, match="became occupied"):
        with short.short_output_path(tmp_path / "output"):
            pytest.fail("must not yield")
    assert windows.mappings == {"Z:": ("foreign",)}
    assert not windows.created and not windows.removed


def test_failed_creation_never_claims_ownership(tmp_path, windows):
    windows.create_error = short.ShortPathError("creation refused")
    with pytest.raises(short.ShortPathError, match="creation refused"):
        with short.short_output_path(tmp_path / "output"):
            pytest.fail("must not yield")
    assert not windows.removed


@pytest.mark.parametrize("failure", [ValueError("body failed"), OSError("body write failed"), KeyboardInterrupt()])
def test_body_failures_keep_their_original_exception_and_clean_up(tmp_path, windows, failure):
    with pytest.raises(type(failure)) as raised:
        with short.short_output_path(tmp_path / "output"):
            raise failure
    assert raised.value is failure
    assert windows.created == windows.removed and not windows.mappings


def test_inaccessible_alias_fails_before_yield_and_removes_owned_mapping(tmp_path, windows):
    windows.access_error = OSError("alias inaccessible")
    with pytest.raises(short.ShortPathError, match="could not access"):
        with short.short_output_path(tmp_path / "output"):
            pytest.fail("must not yield")
    assert windows.created == windows.removed and not windows.mappings


def test_mapping_replaced_during_body_is_left_intact(tmp_path, windows):
    with pytest.raises(short.ShortPathError, match="changed ownership"):
        with short.short_output_path(tmp_path / "output"):
            windows.mappings["Z:"] = ("foreign",)
    assert windows.mappings == {"Z:": ("foreign",)}
    assert not windows.removed


def test_exact_cleanup_cannot_remove_new_mapping_in_check_delete_race(tmp_path, windows):
    windows.remove_hook = lambda letter, target: windows.mappings.update({letter: ("foreign", target)})
    with short.short_output_path(tmp_path / "output"):
        pass
    assert windows.mappings == {"Z:": ("foreign",)}
    assert windows.removed == windows.created


def test_unexpected_prior_mapping_is_never_used_and_only_owned_layer_removed(tmp_path, windows):
    windows.create_hook = lambda letter, target: windows.mappings.update({letter: (target, "foreign")})
    with pytest.raises(short.ShortPathError, match="exclusive mapping"):
        with short.short_output_path(tmp_path / "output"):
            pytest.fail("must not yield")
    assert windows.mappings == {"Z:": ("foreign",)}


def test_cleanup_failure_is_reported_without_deleting_outputs(tmp_path, windows):
    def refuse(letter, target):
        raise OSError("remove refused")
    windows.remove_hook = refuse
    root = tmp_path / "output"
    with pytest.raises(short.ShortPathError, match="could not be cleaned up"):
        with short.short_output_path(root):
            (root / "keep.txt").write_text("keep")
    assert (root / "keep.txt").read_text() == "keep"
    assert "Z:" in windows.mappings


class Function:
    def __init__(self, callback):
        self.callback = callback
    def __call__(self, *args):
        return self.callback(*args)


class Kernel:
    def __init__(self):
        self.error = 0
        self.mask = (1 << 2) | (1 << 3)  # C: and physical D:
        self.maps = {"D:": ("\\Device\\CdRom0",), "Y:": ("\\Device\\LanmanRedirector\\share",), "X:": ("\\??\\C:\\existing",)}
        self.definitions = []
        self.GetLogicalDrives = Function(lambda: self.mask)
        self.QueryDosDeviceW = Function(self.query)
        self.DefineDosDeviceW = Function(self.define)

    def query(self, name, buffer, size):
        values = self.maps.get(name, ()) if name is not None else tuple(self.maps)
        if not values:
            self.error = 2
            return 0
        text = "\0".join(values) + "\0\0"
        if len(text) > size:
            self.error = 122
            return 0
        for index, char in enumerate(text):
            buffer[index] = char
        return len(text)

    def define(self, flags, letter, target):
        self.definitions.append((flags, letter, target))
        if flags & short._REMOVE:
            self.maps[letter] = tuple(item for item in self.maps.get(letter, ()) if item != target)
        else:
            self.maps[letter] = (target,)
        return 1


class Registry:
    HKEY_CURRENT_USER = "current user"
    def __init__(self, names=("Z",)):
        self.names = names
        self.error = None
    def OpenKey(self, hive, path):
        assert hive == self.HKEY_CURRENT_USER and path == "Network"
        if self.error:
            raise self.error
        return nullcontext(self)
    def EnumKey(self, key, index):
        if index < len(self.names):
            return self.names[index]
        error = OSError("no more keys")
        error.winerror = 259
        raise error


def backend_with_stubs():
    kernel, registry = Kernel(), Registry()
    return short._Win32Backend(kernel, registry, lambda: kernel.error), kernel, registry


def test_native_inventory_combines_physical_network_subst_and_disconnected_profile():
    backend, _, _ = backend_with_stubs()
    assert backend.occupied_letters() == {"C:", "D:", "X:", "Y:", "Z:"}


@pytest.mark.parametrize("failure", ["logical", "dos", "registry"])
def test_failed_native_inventory_is_not_treated_as_free_letters(failure):
    backend, kernel, registry = backend_with_stubs()
    if failure == "logical":
        kernel.mask = 0
    elif failure == "dos":
        kernel.QueryDosDeviceW.callback = lambda *args: 0
        kernel.error = 5
    else:
        registry.error = PermissionError("denied")
    with pytest.raises(short.ShortPathError):
        backend.occupied_letters()
    assert not kernel.definitions


def test_absent_network_profile_is_normal_and_needs_no_creation():
    backend, _, registry = backend_with_stubs()
    registry.error = FileNotFoundError("no network keys")
    assert backend.occupied_letters() == {"C:", "D:", "X:", "Y:"}


def test_native_mapping_preserves_all_targets_and_cleanup_uses_exact_raw_match():
    backend, kernel, _ = backend_with_stubs()
    target = r"\??\C:\Survey output"
    backend.create("W:", target)
    kernel.maps["W:"] = (target, "other mapping")
    assert backend.mapping("W:") == (target, "other mapping")
    backend.remove_exact("W:", target)
    assert backend.mapping("W:") == ("other mapping",)
    flags, letter, recorded = kernel.definitions[-1]
    assert flags == short._RAW_TARGET | short._REMOVE | short._EXACT_REMOVE | short._NO_BROADCAST
    assert letter == "W:" and recorded == target


@pytest.mark.parametrize("path,target", [
    (r"C:\Survey output", r"\??\C:\Survey output"),
    (r"\\?\C:\Survey output", r"\??\C:\Survey output"),
    (r"\\server\share\Survey", r"\??\UNC\server\share\Survey"),
    (r"\\?\UNC\server\share\Survey", r"\??\UNC\server\share\Survey"),
])
def test_windows_target_conversion_handles_long_path_prefixes(path, target):
    assert short._raw_target(PureWindowsPath(path)) == target


def test_relative_target_cannot_define_a_drive():
    with pytest.raises(short.ShortPathError, match="absolute"):
        short._raw_target(PureWindowsPath("relative/output"))
