"""The portable chat is a UI adapter, not a second WBA implementation."""
from contextlib import contextmanager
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
    def __init__(self, workspace, packs, emit, ask, panel, stopped):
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
        schemas = wba.tool_schemas() + (self.registry.schemas() if self.registry else [])
        names = set(self.registry.names()) if self.registry else set()
        dispatch = wba.build_dispatch(self.workspace, self.registry)
        self.stopped = stop_requested
        self.ask, self.panel = ask, panel

        def call(name, arguments):
            if stop_requested():
                return "Stopped before execution; this tool did not run."
            emit("tool", {"name": name, "status": "started"})
            try:
                return dispatch(name, arguments)
            finally:
                emit("tool", {"name": name, "status": "finished"})

        self.runner = wba.engine.build_runner("company", wba.build_system_text(workspace, names), schemas, call)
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
