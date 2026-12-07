import threading
from collections import OrderedDict
from dataclasses import dataclass
from ..core.analyze import AnalysisArtifacts
from ..core.models import Report

MAX_RUNS = 20


@dataclass
class RunData:
    report: Report
    artifacts: AnalysisArtifacts


class RunStore:
    def __init__(self, max_runs = MAX_RUNS):
        self._max_runs = max_runs
        self._items = OrderedDict()
        self._lock = threading.Lock()

    def put(self, run):
        run_id = run.report.run_id
        with self._lock:
            self._items[run_id] = run
            self._items.move_to_end(run_id)
            while len(self._items) > self._max_runs:
                self._items.popitem(last=False)
        return run_id

    def get(self, run_id):
        with self._lock:
            run = self._items.get(run_id)
            if run is not None:
                self._items.move_to_end(run_id)
            return run


store = RunStore()
