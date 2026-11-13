"""Tool adapters for the durable local file journal."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from file_journal import FileJournal


def spec(name, description, properties, required=()):
    return {"type": "function", "name": name, "description": description, "strict": False,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(required), "additionalProperties": False}}


PATH = {"type": "string", "minLength": 1, "description": "Absolute path inside an allowed workspace, or relative to the default workspace."}
SCHEMAS = [
    spec("write_text_path", "Write UTF-8 text with verified backups and an operation_id for rollback. "
         "Use for text, Markdown, CSV, JSON or source code, not binary Office/PDF documents. Parent must exist.",
         {"path": PATH, "content": {"type": "string"}}, ["path", "content"]),
    spec("make_directory", "Create one new directory with an operation_id for rollback. Parent must exist. "
         "Rollback refuses to remove it if new contents were added later.", {"path": PATH}, ["path"]),
    spec("move_path", "Move a complete folder tree or file, retaining verified rollback copies. "
         "Destination is the exact NEW path, not a containing folder. No merge/overwrite or size cap. "
         "Prefer this over legacy move_file. Parent must exist. Returns operation_id.",
         {"path": PATH, "destination": PATH}, ["path", "destination"]),
    spec("copy_path", "Copy a complete folder tree or file with verification and rollback. "
         "Destination is the exact NEW path; no overwrite or merge. Parent must exist.",
         {"path": PATH, "destination": PATH}, ["path", "destination"]),
    spec("trash_path", "Reversibly remove a file or entire directory tree into the app recovery journal. "
         "Never permanently deletes. Returns operation_id for rollback_file_operation.", {"path": PATH}, ["path"]),
    spec("checkpoint_paths", "Save verified local recovery copies before external/legacy file edits, including Office edits or shell commands. "
         "Checkpoint paths may be absent, but must not overlap. Later rollback explicitly restores their previous contents. "
         "This does not undo network requests, app state, installed packages or unselected files.",
         {"paths": {"type": "array", "minItems": 1, "items": PATH}}, ["paths"]),
    spec("list_file_operations", "List locally journaled file changes and checkpoints with operation IDs, newest first. "
         "No file contents. needs_review/prepared records require explicit recovery review, never automatic replay.",
         {"offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}),
    spec("rollback_file_operation", "Restore the paths recorded by one journal operation or checkpoint. "
         "Normal rollback refuses later conflicting edits. Checkpoint or interrupted-operation recovery explicitly replaces current contents after approval. "
         "Backs up the current versions too; returns its own operation_id so undo can itself be undone. "
         "Undo multiple operations newest first, stopping if one fails.",
         {"operation_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"}}, ["operation_id"]),
]


class FileActions:
    def __init__(self, root, state, validate, approve, check=lambda: None, mode="ask", roots=None):
        if mode not in {"ask", "auto", "read_only"}:
            raise ValueError("Invalid file approval mode.")
        self.root, self.mode = Path(root).resolve(), mode
        self.events = []
        self.schemas = [s for s in SCHEMAS if mode != "read_only" or s["name"] == "list_file_operations"]
        self.validators = {s["name"]: Draft202012Validator(s["parameters"]) for s in self.schemas}
        self.journal = FileJournal(state, validate, lambda proposal: mode == "auto" or approve(proposal) is True,
                                   check, roots=roots if roots is not None else [self.root])

    def path(self, value):
        path = Path(value).expanduser()
        return path if path.is_absolute() else self.root / path

    def execute(self, name, arguments):
        try:
            if name not in self.validators:
                raise ValueError("File tool is not enabled in this mode.")
            args = json.loads(arguments)
            self.validators[name].validate(args)
            if name == "list_file_operations":
                result = self.journal.history(**args)
            elif name == "rollback_file_operation":
                result = self.journal.rollback(**args)
            elif name == "checkpoint_paths":
                result = self.journal.apply("checkpoint", paths=[self.path(p) for p in args["paths"]])
            elif name == "write_text_path":
                if Path(args["path"]).suffix.lower() in {".pdf", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".zip"}:
                    raise ValueError("Use the document tools for binary Office/PDF files, with a checkpoint first.")
                result = self.journal.apply("write", self.path(args["path"]), content=args["content"])
            elif name == "make_directory":
                result = self.journal.apply("mkdir", self.path(args["path"]))
            else:
                result = self.journal.apply(name.removesuffix("_path"), **{k: self.path(v) for k, v in args.items()})
        except Exception as error:
            result = {"ok": False, "error": str(error)}
        self.events.append({"tool": name, "result": result})
        return json.dumps(result, ensure_ascii=False)
