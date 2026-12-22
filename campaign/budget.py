"""One wall-clock allowance across model construction, solves and verification."""

from dataclasses import asdict
from threading import Event, Thread
from time import perf_counter

from common import read_json, write
from ato_pricing.solve_context import solve_context

HEARTBEAT_SECONDS = 1.0


class BudgetExpired(RuntimeError):
    pass


class Budget:
    def __init__(self, path, signature, *, seconds, shared=0, reserve=0, verification=0):
        self.path, self.signature = path, signature
        self.seconds, self.shared = seconds, shared
        self.reserve, self.verification = reserve, verification
        self.projecting = self.verifying = False
        self.verification_seconds = 0.0
        self.iterations_started = 0
        self.end = None
        self.calls, self.recovered = [], 0.0
        self.stop = Event()
        self.on_fit = lambda fit: None
        self.on_incumbent = None
        if path.exists():
            previous = read_json(path)
            if previous["signature"] != signature:
                raise ValueError(f"Incompatible budget checkpoint {path}")
            self.calls = previous["calls"]
            self.verification_seconds = previous.get("verification_seconds", 0.0)
            self.iterations_started = previous.get("iterations_started", 0)
            self.recovered = previous["incremental"] + HEARTBEAT_SECONDS * previous["active"]

    def elapsed(self):
        return self.recovered + (self.end if self.end is not None else perf_counter()) - self.start

    def metrics(self):
        incremental = self.elapsed()
        full = self.shared + incremental
        return {"budget_seconds": self.seconds, "incremental": incremental, "shared": self.shared,
                "full": full, "overrun": max(0.0, full - self.seconds), "recovered": self.recovered,
                "verification_seconds": self.verification_seconds, "iterations_started": self.iterations_started}

    def require_time(self):
        remaining = self.seconds - self.shared - self.elapsed() - self.verification
        if not self.projecting:
            remaining -= self.reserve
        if remaining <= .001:
            raise BudgetExpired("Cumulative wall-clock allowance exhausted")
        return remaining

    def persist(self, active):
        write(self.path, {"signature": self.signature, **self.metrics(), "calls": list(self.calls),
                          "active": active})

    def _heartbeat(self):
        while not self.stop.wait(HEARTBEAT_SECONDS):
            self.persist(True)

    def on_solve(self, report):
        self.calls.append(asdict(report))

    def __enter__(self):
        self.start = perf_counter()
        self.persist(True)
        self.token = solve_context.set(self)
        self.writer = Thread(target=self._heartbeat, daemon=True)
        self.writer.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.writer.join()
        self.end = perf_counter()
        solve_context.reset(self.token)
        self.persist(False)
