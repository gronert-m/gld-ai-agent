"""The portable chat is a UI adapter, not a second WBA implementation."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "wba"), str(ROOT / "Codes/readiness")]
import gld_settings
import ui
import wb_auth


def configuration():
    return {"model": wb_auth.company_model(), "gateway": wb_auth.gateway_base_url(),
            "sign_in": wb_auth.sign_in_method(), "api": gld_settings.get("MAIFACTORY_API", "responses"),
            "team": wb_auth.team_name()}


class Session:
    def __init__(self, workspace, packs, emit, ask, panel, stopped, runtime_state=None, host_enabled=False):
        import wba
        initial_configuration = configuration()

        def stop_requested():
            if stopped():
                return True
            if configuration() != initial_configuration:
                raise RuntimeError("GLD gateway settings changed. No further model request or tool was started.")
            return False

        self.workspace = wba.WorkspaceTools(workspace)
        self.registry = wba.mount_packs(list(wba.ALL_PACKS) if packs is None else packs, workspace)
        from file_actions import FileActions

        def validate(path):
            self.workspace._inside(str(path))
            if path == self.workspace.root or ".wba" in path.relative_to(self.workspace.root).parts:
                raise ValueError("Workspace root and WBA internal state cannot be modified.")
            if path.is_relative_to(base_state) or base_state.is_relative_to(path):
                raise ValueError("Chat state and its containing folders cannot be modified.")

        def check():
            if stop_requested():
                raise RuntimeError("Stopped before the next file change.")

        def approve(proposal):
            return ui.gate_confirm(proposal["tool"], [json.dumps(proposal, indent=2)], ui.ask)

        base_state = (Path(runtime_state) if runtime_state else self.workspace.root / ".wba" / "chatbot").resolve()
        state = base_state
        state = state / hashlib.sha256(str(self.workspace.root).encode()).hexdigest()[:20]
        self.files = FileActions(self.workspace.root, state / "file-journal", validate, approve, check)
        extra = {s["name"]: self.files for s in self.files.schemas}
        extra_schemas = list(self.files.schemas)
        if host_enabled:
            from host_execution import HostExecution
            self.host = HostExecution(self.workspace.root, state, approve=approve, cancelled=stop_requested)
            extra.update({s["name"]: self.host for s in self.host.schemas})
            extra_schemas += self.host.schemas
        schemas = [s for s in wba.tool_schemas() if s["name"] != "run_command"]
        schemas += self.registry.schemas() if self.registry else []
        schemas += [{"name": s["name"], "description": s["description"], "input_schema": s["parameters"]}
                    for s in extra_schemas]
        names = set(self.registry.names()) if self.registry else set()
        dispatch = wba.build_dispatch(self.workspace, self.registry)
        self.stopped = stop_requested
        self.ask, self.panel = ask, panel

        def call(name, arguments):
            if stop_requested():
                return "Stopped before execution; this tool did not run."
            emit("tool", {"name": name, "status": "started"})
            try:
                if name == "run_command":
                    return "Use run_shell after the user enables Host execution. Legacy shell dispatch is disabled in browser chat."
                if name in extra:
                    return extra[name].execute(name, json.dumps(arguments))
                return dispatch(name, arguments)
            finally:
                emit("tool", {"name": name, "status": "finished"})

        policy = wba.build_system_text(workspace, names) + (
            "\nThe browser adds journaled file operations. Prefer move_path/copy_path for complete "
            "folder trees and files; destination means an exact new path, never merge or overwrite. "
            "trash_path is reversible deletion, not permanent deletion. Return operation IDs. "
            "Prefer write_text_path for text/code writes and make_directory for new folders, with recovery IDs. "
            "Use checkpoint_paths before other tools edit existing files, including Office tools or shell commands. "
            "rollback_file_operation restores one journaled operation, newest first. Stop on conflicts. "
            "Only recorded local paths can be restored, not network/app effects or package installation. "
            "Existing WBA writes still retain their own backup behavior. "
            "If host tools are present, the user enabled unsandboxed host execution for this turn. "
            "run_host_python uses a persistent analysis venv with network access; use install_python_packages "
            "for missing libraries. run_shell supports general commands, launch_application opens apps. "
            "All require exact approval in the browser. These tools have OS-account access outside workspace "
            "limits and are not automatically reversible. Do not seek credentials or bypass denied actions. "
            "Do not automatically retry failed or interrupted host actions; inspect their logs and side effects.")
        self.runner = wba.engine.build_runner("company", policy, schemas, call)
        self.runner.configure_limits(should_stop=stop_requested)
        self.runner.set_observer(lambda record: emit("request", record))
        self.runner.set_interim(lambda text: emit("interim", {"text": text}))
        self.runner.set_wait_hook(lambda number: emit("waiting", {"request": number}))

    def restore(self, chain):
        if chain is not None:
            self.runner.rewind(chain)

    def snapshot(self):
        return self.runner.chain_mark()

    def run(self, text):
        if self.registry:
            self.registry.new_turn()
        with ui.prompt_bridge(self.ask, self.panel):
            return self.runner.run_turn(text)

    def usage(self):
        return self.runner.usage()
