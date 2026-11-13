"""User-managed folder grants and per-turn routing; agents cannot grant access."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
from jsonschema import Draft202012Validator

from file_tools import FileTools, definition
from file_moves import copy_file, move_file
from task_runtime import TaskStopped
from workspace_tools import WorkspaceTools

SYSTEM_FOLDERS = tuple(Path(p) for p in ('/System', '/Library', '/private', '/dev', '/etc',
                                        '/bin', '/sbin', '/usr', '/proc', '/sys', '/var', '/run', '/boot'))


class WorkspaceRegistry:
    def __init__(self, state, default_root, excluded, home=None):
        self.path = Path(state) / 'workspaces.json'
        self.default = Path(default_root).resolve()
        self.excluded = Path(excluded).resolve()
        self.home = Path(home or Path.home()).resolve()

    def entries(self):
        if not self.path.exists():
            return [{'id': 'downloads', 'name': self.default.name, 'path': str(self.default)}]
        return json.loads(self.path.read_text())

    def validate(self, value, browsing=False):
        if not isinstance(value, str) or not value or len(value) > 2000 or '\x00' in value:
            raise ValueError('Choose a valid folder path.')
        path = Path(value).expanduser()
        if not path.is_absolute() or '..' in path.parts:
            raise ValueError('Choose an absolute folder path or a path beginning with ~/.')
        if any(p.startswith('.') for p in path.parts):
            raise ValueError('Hidden folders cannot be allowed.')
        for parent in [path, *path.parents]:
            if parent.is_symlink():
                raise ValueError('Symbolic-link folders cannot be allowed.')
        path = path.resolve()
        personal = path.is_relative_to(self.home) or path.is_relative_to(self.default)
        if not personal and any(path.is_relative_to(p) for p in SYSTEM_FOLDERS):
            raise ValueError('System folders cannot be allowed. Choose personal files or a data drive.')
        containers = {Path('/'), Path('/Users'), Path('/Volumes'), self.home.parent}
        if path in containers and not browsing:
            raise ValueError('Choose a home folder, project folder, or an individual drive, not the whole system.')
        protected = [self.excluded, self.path.parent.resolve(), self.home / 'Library']
        if any(path.is_relative_to(p) for p in protected) or not path.is_dir():
            raise ValueError('Choose an existing folder outside app files, app state, and Library.')
        return path

    def shortcuts(self):
        choices = [('Home', self.home), ('Downloads', self.default),
                   ('Documents', self.home / 'Documents'), ('Desktop', self.home / 'Desktop'),
                   ('Drives', Path('/Volumes'))]
        return [{'name': name, 'path': str(path)} for name, path in choices if path.is_dir()]

    def browse(self, value, offset=0):
        if type(offset) is not int or offset < 0:
            raise ValueError('Invalid folder page.')
        path = self.validate(value, browsing=True)
        directories, next_offset = [], None
        # Directory names are shown only to the owner UI, never to the model before a grant.
        with os.scandir(path) as children:
            for index, child in enumerate(children):
                if index < offset:
                    continue
                if index >= offset + 10000:
                    next_offset = index
                    break
                try:
                    if child.is_symlink() or not child.is_dir(follow_symlinks=False):
                        continue
                    folder = self.validate(child.path, browsing=True)
                    directories.append({'name': folder.name, 'path': str(folder)})
                except (ValueError, OSError):
                    continue
                if len(directories) == 100:
                    next_offset = index + 1
                    break
        try:
            self.validate(str(path))
            can_allow = True
        except ValueError:
            can_allow = False
        try:
            parent = str(self.validate(str(path.parent), browsing=True)) if path.parent != path else None
        except (ValueError, OSError):
            parent = None
        return {'path': str(path), 'parent': parent, 'can_allow': can_allow,
                'directories': sorted(directories, key=lambda d: d['name'].casefold()), 'next_offset': next_offset}

    def save(self, entries):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix='workspaces-')
        try:
            with os.fdopen(fd, 'w') as output:
                json.dump(entries, output)
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def add(self, path):
        path = self.validate(path)
        entries = self.entries()
        for entry in entries:
            if entry['path'] == str(path):
                return entry
        entry = {'id': hashlib.sha256(str(path).encode()).hexdigest()[:16],
                 'name': 'Home' if path == self.home else path.name, 'path': str(path)}
        entries.append(entry)
        self.save(entries)
        return entry

    def revoke(self, key):
        entries = self.entries()
        if not any(e['id'] == key for e in entries):
            raise ValueError('Folder grant not found.')
        self.save([e for e in entries if e['id'] != key])

    def selected(self, keys, subfolder='.'):
        entries = {e['id']: e for e in self.entries()}
        if not keys or len(keys) != len(set(keys)) or any(k not in entries for k in keys):
            raise ValueError('Select one or more allowed folders in Local tools.')
        result = []
        for key in keys:
            entry = entries[key]
            root = self.validate(entry['path'])
            tools = FileTools(root, self.excluded)
            tools.protected += [self.path.parent.resolve(), self.home / 'Library']
            scope = tools.scoped_path(subfolder, allow_root=True)
            if not scope.is_dir():
                raise ValueError('Subfolder must exist within each selected folder.')
            result.append({**entry, 'path': str(scope)})
        return result

    def automatic(self):
        home = self.validate(str(self.home))
        scopes = [{'id': 'auto-home', 'name': 'Home', 'path': str(home)}]
        for entry in self.entries():
            root = self.validate(entry['path'])
            if not root.is_relative_to(home):
                scopes.append({**entry, 'path': str(root)})
        return scopes


LIST = definition('list_workspaces', 'List the folders explicitly allowed and selected by the user. You cannot add or broaden access.', {}, [])
DIRECTORY = definition('list_local_directory', 'List immediate files and subfolders with sizes and timestamps in one allowed workspace. Use path . for its root; parent traversal is not allowed. Paginated in filesystem order, NOT newest/largest order. Use rank_local_files for globally sorted files.',
                       {'path': {'type': 'string'}, 'offset': {'type': 'integer', 'minimum': 0}}, ['path'])


class MultiWorkspaceTools:
    def __init__(self, entries, excluded, state, mode='ask', approvals=None, gld_enabled=False, scope_check=None):
        self.entries = entries
        self.workspaces = {e['id']: WorkspaceTools(e['path'], excluded, state, mode, approvals, gld_enabled) for e in entries}
        denied_absolute = set()
        for key, tools in self.workspaces.items():
            tools.denied_absolute = denied_absolute
            if scope_check is not None:
                tools.move_scope_check = lambda key=key: scope_check(key)
        self.events = []
        self.schemas = [LIST]
        for spec in [*next(iter(self.workspaces.values())).schemas, DIRECTORY]:
            spec = copy.deepcopy(spec)
            spec['parameters']['properties']['workspace'] = {'type': 'string', 'enum': list(self.workspaces)}
            spec['parameters']['required'].append('workspace')
            if spec['name'] in {'move_file', 'copy_file'}:
                spec['parameters']['properties']['destination_workspace'] = {
                    'type': 'string', 'enum': list(self.workspaces),
                    'description': 'Selected destination folder ID; omit to use the source workspace.'}
                spec['description'] += (' path is relative to workspace (source); destination is relative to '
                                        'destination_workspace, or workspace if omitted. Both must be selected. '
                                        'Use destination . for that folder root. Transfers are file-by-file, not whole directories.')
            else:
                spec['description'] += ' Paths are relative to the workspace ID. All source and destination paths must stay in that workspace.'
            self.schemas.append(spec)
        self.validators = {s['name']: Draft202012Validator(s['parameters']) for s in self.schemas}

    @property
    def approval_wait_seconds(self):
        return sum(t.approval_wait_seconds for t in self.workspaces.values())

    def execute(self, name, arguments):
        workspace = None
        try:
            if not isinstance(arguments, str):
                raise ValueError('Invalid tool arguments.')
            args = json.loads(arguments)
            if not isinstance(args, dict):
                raise ValueError('Tool arguments must be an object.')
            if name in {'move_file', 'copy_file'}:
                if name not in self.validators:
                    raise ValueError('Transfers are disabled in read-only mode.')
                self.validators[name].validate(args)
            if name == 'list_workspaces':
                if args:
                    raise ValueError('No arguments expected.')
                result = {'workspaces': self.entries}
            else:
                workspace = args.pop('workspace', None)
                if workspace not in self.workspaces:
                    raise ValueError('Workspace is not selected or allowed. Call list_workspaces.')
                tools = self.workspaces[workspace]
                if name in {'move_file', 'copy_file'}:
                    destination_workspace = args.pop('destination_workspace', workspace)
                    transfer = move_file if name == 'move_file' else copy_file
                    result = transfer(tools, args['path'], self.workspaces[destination_workspace], args['destination'])
                    result['destination_workspace'] = destination_workspace
                elif name == 'list_local_directory':
                    path, offset = args.get('path', '.'), args.get('offset', 0)
                    if set(args) - {'path', 'offset'} or type(offset) is not int or offset < 0:
                        raise ValueError('Invalid directory arguments.')
                    directory = tools.scoped_path(path, allow_root=True)
                    if not directory.is_dir():
                        raise ValueError('Not a directory.')
                    items = []
                    next_offset = None
                    with os.scandir(directory) as children:
                        for index, child in enumerate(children):
                            if index < offset:
                                continue
                            if index >= offset + 1000:
                                next_offset = index
                                break
                            relative = str(Path(child.path).relative_to(tools.root))
                            try:
                                item = tools.get_local_file_info(relative)
                            except (ValueError, OSError):
                                continue
                            items.append(item)
                            if len(items) == 80:
                                next_offset = index + 1
                                break
                    result = {'items': items, 'next_offset': next_offset}
                else:
                    result = json.loads(tools.execute(name, json.dumps(args)))
                result['workspace'] = workspace
        except TaskStopped:
            raise
        except Exception as error:
            result = {'ok': False, 'error': str(error)[:500]}
        self.events.append({'tool': name, 'workspace': workspace, 'result': result})
        return json.dumps(result, ensure_ascii=False)
