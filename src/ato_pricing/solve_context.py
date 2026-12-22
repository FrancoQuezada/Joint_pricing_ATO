"""Optional per-task instrumentation shared by the existing formulations."""

from contextvars import ContextVar

solve_context = ContextVar("ato_solve_context", default=None)


def guard_build():
    context = solve_context.get()
    if context is not None:
        context.require_time()


def verified_fit(fit):
    context = solve_context.get()
    if context is not None and fit.verification is not None and fit.verification.passed:
        context.on_fit(fit)
    return fit


def start_iteration():
    context = solve_context.get()
    if context is not None:
        context.iterations_started += 1


def timed_verification(function):
    """Measure an independent verification once, including any nested checks."""
    from functools import wraps
    from time import perf_counter

    @wraps(function)
    def measured(*args, **kwargs):
        context = solve_context.get()
        if context is None or context.verifying:
            return function(*args, **kwargs)
        context.verifying = True
        start = perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            context.verification_seconds += perf_counter() - start
            context.verifying = False
    return measured
