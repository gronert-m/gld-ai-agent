"""Mac ToolBundle adapter for the separately opted-in host execution mode."""

from pathlib import Path
import sys

# The desktop launcher can place only mac/ on sys.path.
CHATBOT = str(Path(__file__).resolve().parents[1])
if CHATBOT not in sys.path:
    sys.path.insert(0, CHATBOT)

from host_execution import HostExecution
from task_runtime import TaskStopped


class HostTools(HostExecution):
    def __init__(self, root, state, mode='ask', approvals=None, control=None):
        self.control = control

        def cancelled():
            if control is not None:
                try:
                    control.check()
                except TaskStopped:
                    return True
            return False

        super().__init__(root, state, approve=approvals.request if approvals else None,
                         mode=mode, cancelled=cancelled)

    def execute(self, name, arguments):
        in_flight = self.control.checkpoint.get('in_flight') if self.control else None
        task_id = self.control.data.get('id') if self.control else None
        call_id = in_flight.get('call_id') if in_flight else None
        operation_id = f'{task_id}:{call_id}' if task_id and call_id else None
        return super().execute(name, arguments, operation_id=operation_id)
