"""Causal rolling horizon with frozen catalog selectors and continuous operations."""

from dataclasses import dataclass, replace
from math import fsum
from time import perf_counter

from .baseline import SolveOptions, SolveReport, build_model, solve
from .data import Instance, demand, finite, positive_int
from .ms_rh import RollingHorizonController
from .scalar_ldr import _demand_terms
from .scalar_rule import ScalarRule
from .simulation import (PostState, PreAction, PreState, TrajectoryResult,
                         validate_pre_action, validate_sales)
from .solution import Decisions
from .tree import ScenarioTree
from .vector_rule import VectorRule
from .verify import Verification, verify, verify_trajectory

Rule = ScalarRule | VectorRule
Prices = dict[str, tuple[float, ...]]


@dataclass(frozen=True)
class WindowFit:
    report: SolveReport
    decisions: Decisions | None
    verification: Verification | None
    integer_variables: int
    binary_variables: int
    rule_residual: float | None = None


@dataclass(frozen=True)
class Attempt:
    model: str
    report: SolveReport | None
    integer_variables: int | None
    binary_variables: int | None
    checked: bool
    rule_residual: float | None
    used_prices: Prices | None = None
    induced_prices: Prices | None = None
    error: str | None = None


@dataclass(frozen=True)
class LDRPlanningRecord:
    period: int
    phase: str
    controller: str
    prices: tuple[float, ...]
    status: str
    consistent: bool | None
    cycle: bool
    iterations: int
    used_fallback: bool
    continuation: str
    attempts: tuple[Attempt, ...]
    wall_seconds: float
    root_latent: tuple[float, ...] | tuple[tuple[float, ...], ...]
    outside_domain: tuple[bool, ...]
    pricing_seconds: float = 0.0
    operational_seconds: float = 0.0


def _features(before, node):
    return before.period + node.period - 1, before.history + node.history


def _state_by_pre(check):
    return {row.pre_node: tuple(max(0.0, b) for b in row.available) for row in check.ledger.values()}


def _fit_window(instance, tree, options, before, rule, root_price, fixed_order, *,
                prices=None, relaxed=False):
    """Solve either fixed-price operations or a mixed-domain continuation."""
    vector = relaxed and isinstance(rule, VectorRule)
    root = tree.pre[0].id
    with build_model(instance, tree, operations_only=not vector, continuous_prices=True) as f:
        model = f.model
        if fixed_order is not None:
            for x, quantity in zip(f.orders[root], fixed_order, strict=True):
                model.add_constraint(x == quantity)

        if vector:
            for n in tree.pre:
                if n.id == root:
                    for weights, product, chosen in zip(f.price_weights[n.id], instance.products, root_price):
                        for w, price in zip(weights, product.prices):
                            w.lb = w.ub = int(price == chosen)
                    continue
                period, history = _features(before, n)
                phi = rule.scales.history_features(period, history)
                state = tuple(b / s for b, s in zip(f.available[n.id], rule.scales.inventory))
                for weights, row in zip(f.price_weights[n.id], rule.coefficients[period - 1]):
                    for w, c in zip(weights, row):
                        model.add_constraint(w == c.alpha + fsum(b*x for b, x in zip(c.beta, phi))
                                             + model.dot(state, c.gamma))
        else:
            local_prices = prices
            if relaxed:
                local_prices = {root: root_price}
                for n in tree.pre[1:]:
                    period, history = _features(before, n)
                    phi = rule.scales.history_features(period, history)
                    state = tuple(b / s for b, s in zip(f.available[n.id], rule.scales.inventory))
                    row = tuple(model.continuous_var(lb=p.prices[0], ub=p.prices[-1]) for p in instance.products)
                    for price, c in zip(row, rule.coefficients[period - 1]):
                        model.add_constraint(price == c.alpha + fsum(b*x for b, x in zip(c.beta, phi))
                                             + model.dot(state, c.gamma))
                    local_prices[n.id] = row
            revenue = []
            for m in tree.post:
                for j, product in enumerate(instance.products):
                    price, sale = local_prices[m.parent][j], f.sales[m.id][j]
                    if not relaxed or m.parent == root:
                        sale.ub = demand(product, price, m.shock.epsilon, m.shock.delta[j])
                    else:
                        a, b = _demand_terms(product, m, j)
                        model.add_constraint(sale <= a - b * price)
                    revenue.append(m.probability * price * sale)
            model.maximize(model.sum(revenue) - f.costs)
        integers, binaries = model.number_of_integer_variables, model.number_of_binary_variables
        if integers or binaries or model.number_of_quadratic_constraints:
            raise RuntimeError("LDR continuation requires continuous variables and linear constraints")
        fit = solve(f, options, optimality_target=3 if relaxed and not vector else None)
        if fit.decisions is None:
            return WindowFit(fit.report, None, None, integers, binaries)
        if not vector:
            verified_prices = {key: tuple(p if isinstance(p, (float, int)) else model.solution.get_value(p)
                                          for p in row) for key, row in local_prices.items()}
        else:
            verified_prices = None
        check = verify(instance, tree, fit.decisions, fit.report.objective,
                       relaxed_prices=vector, scalar_prices=verified_prices)
        residual = (max(abs(a - b) for a, b in zip(fit.decisions.pre[root].orders, fixed_order))
                    if fixed_order is not None else 0.0)
        if vector:
            for row, product, chosen in zip(fit.decisions.pre[root].price_weights,
                                            instance.products, root_price):
                residual = max(residual, *(abs(w - int(p == chosen)) for w, p in zip(row, product.prices)))
        if relaxed:
            availability = _state_by_pre(check)
            for n in tree.pre[1:]:
                period, history = _features(before, n)
                state = availability[n.id]
                if vector:
                    expected = rule.select(period, history, state).weights
                    actual = fit.decisions.pre[n.id].price_weights
                    errors = (abs(a - b) for x, y in zip(expected, actual) for a, b in zip(x, y))
                else:
                    expected = rule.evaluate(period, history, state)
                    errors = (abs(a - b) for a, b in zip(expected, verified_prices[n.id]))
                residual = max(residual, *errors)
        return WindowFit(fit.report, fit.decisions, check, integers, binaries, residual)


class LDRRollingHorizon(RollingHorizonController):
    """Execute a frozen rule with LP continuation or a diagnostic RH-REL."""

    def __init__(self, rule: Rule, *, continuation: str = "RH-ITER", max_iterations: int = 4,
                 planning_seconds: float = 6.0, **planning):
        positive_int(max_iterations, "RH-ITER maximum iterations")
        finite(planning_seconds, "Planning budget")
        if planning_seconds <= 0 or continuation not in ("RH-ITER", "RH-REL"):
            raise ValueError("Use a positive planning budget and RH-ITER or RH-REL")
        super().__init__(indexed_planning=True, **planning)
        self._rule = rule
        self._continuation = continuation
        self._max_iterations = max_iterations
        self._planning_seconds = planning_seconds

    @property
    def rule(self) -> Rule:
        return self._rule

    def pre_decision(self, instance: Instance, state: PreState) -> PreAction:
        if (len(self.rule.coefficients) != instance.horizon or len(self.rule.scales.lead) != len(instance.bom)
                or self.rule.prices != tuple(product.prices for product in instance.products)):
            raise ValueError("Rule must match the economic horizon, components and catalogs")
        return self._decide(instance, state)

    def post_decision(self, instance: Instance, state: PostState) -> tuple[float, ...]:
        return self._decide(instance, state.before, state)

    def _schedule(self, tree, before, root_price, available):
        schedule = {tree.pre[0].id: root_price}
        for node in tree.pre[1:]:
            period, history = _features(before, node)
            schedule[node.id] = self.rule.select(period, history, available[node.id]).prices
        return schedule

    def _decide(self, instance, before, after=None):
        start = perf_counter()
        phase = "pre" if after is None else "post"
        pricing_start = perf_counter()
        selection = self.rule.select_state(before)
        pricing_seconds = perf_counter() - pricing_start
        operational_seconds = 0.0
        prices = selection.prices
        if after is not None and after.action.prices != prices:
            raise ValueError("The executed prices differ from the frozen rule")
        window, tree = self.planning_window(instance, before, None if after is None else after.shock)
        root = tree.pre[0].id
        orders = None if after is None else after.action.orders
        method = self._continuation if self.rule.state_dependent else "exogenous-LP"
        attempts = []
        last_action, consistent, cycle, iterations = None, None, False, 0
        continuation, status = "zero_action", "no_plan"

        def schedule_prices(stock):
            nonlocal pricing_seconds
            selection_start = perf_counter()
            result = self._schedule(tree, before, prices, stock)
            pricing_seconds += perf_counter() - selection_start
            return result

        def attempt(*, schedule=None, relaxed=False):
            nonlocal operational_seconds
            remaining = self._planning_seconds - (perf_counter() - start)
            label = "relaxed" if relaxed else "fixed-price-LP"
            if remaining <= 0:
                return None, "budget_exhausted"
            try:
                from cplex.exceptions import CplexError
                from docplex.mp.utils import DOcplexException
            except (ImportError, OSError) as exc:
                attempts.append(Attempt(label, None, None, None, False, None, schedule, error=str(exc)))
                return None, "solver_error"
            optimization_start = perf_counter()
            try:
                fit = _fit_window(window, tree,
                                  replace(self._options, time_limit=min(remaining, self._options.time_limit)),
                                  before, self.rule, prices, orders, prices=schedule, relaxed=relaxed)
            except (CplexError, DOcplexException, OSError) as exc:
                attempts.append(Attempt(label, None, None, None, False, None, schedule, error=str(exc)))
                return None, "solver_error"
            finally:
                operational_seconds += perf_counter() - optimization_start
            checked = fit.verification is not None and fit.verification.passed and fit.rule_residual <= 1e-7
            action = None
            reason = "invalid_incumbent" if fit.decisions is not None else "no_incumbent"
            if checked:
                try:
                    if after is None:
                        action = PreAction(prices, fit.decisions.pre[root].orders)
                        validate_pre_action(instance, action, before.action_tolerance)
                    else:
                        action = fit.decisions.post[tree.post[0].id].sales
                        validate_sales(instance, after, action, before.action_tolerance)
                except ValueError:
                    action = None
            induced = None
            if action is not None and schedule is not None:
                induced = schedule_prices(_state_by_pre(fit.verification))
            attempts.append(Attempt(label, fit.report, fit.integer_variables, fit.binary_variables,
                                    action is not None, fit.rule_residual, schedule, induced))
            if action is not None:
                return action, "optimal" if fit.report.optimal else "verified_incumbent"
            return None, reason

        if method == "RH-REL" and tree.horizon > 1:
            applicable = isinstance(self.rule, VectorRule) or all(
                a - b * p.prices[-1] >= 0
                for m in tree.post if m.parent != root
                for j, p in enumerate(instance.products) for a, b in (_demand_terms(p, m, j),)
            )
            if applicable:
                last_action, status = attempt(relaxed=True)
            else:
                status = "inapplicable_clipped_continuation"
                attempts.append(Attempt("relaxed", None, None, None, False, None, error=status))
            if last_action is not None:
                continuation = "relaxed_future"

        if last_action is None:
            reference_state = {n.id: before.available for n in tree.pre}
            schedule = schedule_prices(reference_state)
            seen = set()
            count = self._max_iterations if method != "exogenous-LP" else 1
            for _ in range(count):
                seen.add(tuple(schedule.values()))
                attempted_before = len(attempts)
                action, status = attempt(schedule=schedule)
                iterations += int(method != "exogenous-LP" and len(attempts) > attempted_before)
                if action is None:
                    break
                last_action = action
                if method == "exogenous-LP":
                    continuation = "fixed_exogenous_prices"
                    break
                schedule = attempts[-1].induced_prices
                consistent = schedule == attempts[-1].used_prices
                if consistent:
                    continuation, status = "consistent_catalog", "consistent"
                    break
                continuation = "last_feasible_fixed_schedule"
                if tuple(schedule.values()) in seen:
                    status, cycle = "price_cycle", True
                    break
                status = "iteration_limit"

        used_fallback = last_action is None or continuation == "last_feasible_fixed_schedule" or (
            method == "RH-REL" and tree.horizon > 1 and continuation != "relaxed_future")
        outside = selection.outside_simplex if isinstance(self.rule, VectorRule) else selection.saturated
        latent = selection.weights if isinstance(self.rule, VectorRule) else selection.latent
        self._planning_log.append(LDRPlanningRecord(
            before.period, phase, method, prices, status, consistent, cycle, iterations, used_fallback,
            continuation, tuple(attempts), perf_counter() - start, latent, outside, pricing_seconds, operational_seconds,
        ))
        if last_action is not None:
            return last_action
        return PreAction(prices, (0.0,) * len(instance.bom)) if after is None else (0.0,) * len(instance.products)


def verify_ldr_trajectory(instance: Instance, trajectory: TrajectoryResult, rule: Rule) -> Verification:
    """Check price choices again on physical states reconstructed from executed actions."""
    check = verify_trajectory(instance, trajectory)
    availability = {row.period: tuple(max(0.0, b) for b in row.available) for row in check.ledger.values()}
    history = ()
    consistent = True
    for row in trajectory.periods:
        t = row.state.before.period
        selection = rule.select(t, history, availability[t])
        consistent &= selection.prices == row.state.action.prices
        history += (row.state.shock,)
    return replace(check, passed=check.passed and consistent,
                   residuals=dict(check.residuals, frozen_rule_price=float(not consistent)))
