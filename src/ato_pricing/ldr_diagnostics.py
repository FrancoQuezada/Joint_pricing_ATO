"""Finite-tree capacity and deterministic comparison of two vector rule exports."""

from dataclasses import dataclass
from itertools import combinations

from .scalar_rule import ScalarCoefficients, ScalarRule


@dataclass(frozen=True)
class FeatureRank:
    period: int
    nodes: int
    columns: int
    rank: int
    pivot_rank: int
    singular_values: tuple[float, ...]
    nullity: int
    condition_number: float | None
    tolerance: float

    @property
    def full_row_rank(self) -> bool:
        return self.rank == self.nodes


def _pivot_rank(matrix, tolerance):
    rows = [list(row) for row in matrix]
    pivot = 0
    for j in range(len(rows[0])):
        selected = max(range(pivot, len(rows)), key=lambda i: abs(rows[i][j]))
        if abs(rows[selected][j]) <= tolerance:
            continue
        rows[pivot], rows[selected] = rows[selected], rows[pivot]
        for i in range(pivot + 1, len(rows)):
            ratio = rows[i][j] / rows[pivot][j]
            rows[i][j:] = [a - ratio * b for a, b in zip(rows[i][j:], rows[pivot][j:])]
        pivot += 1
        if pivot == len(rows):
            break
    return pivot


def feature_ranks(tree, scales, availability=None):
    """Report SVD and an independent elimination check with the same threshold."""
    import numpy as np

    by_period = []
    for period in range(1, tree.horizon + 1):
        nodes = [n for n in tree.pre if n.period == period]
        matrix = []
        for n in nodes:
            state = () if availability is None else tuple(
                b / s for b, s in zip(availability[n.id], scales.inventory, strict=True))
            matrix.append((1.0, *scales.history_features(period, n.history), *state))
        singular = tuple(float(s) for s in np.linalg.svd(matrix, compute_uv=False))
        columns = len(matrix[0])
        tolerance = float(max(len(nodes), columns) * np.finfo(float).eps * singular[0])
        rank = sum(s > tolerance for s in singular)
        condition = singular[0] / singular[-1] if rank == min(len(nodes), columns) else None
        by_period.append(FeatureRank(period, len(nodes), columns, rank, _pivot_rank(matrix, tolerance),
                                     singular, columns - rank, condition, tolerance))
    return tuple(by_period)


def inventory_rank_diagnostics(tree, scales, availability, exogenous):
    """Measure which inventory columns can be recovered from the exogenous span."""
    import numpy as np

    augmented = feature_ranks(tree, scales, availability)
    result = []
    for phi_rank, psi_rank in zip(exogenous, augmented, strict=True):
        nodes = [n for n in tree.pre if n.period == phi_rank.period]
        phi = np.array([(1.0, *scales.history_features(n.period, n.history)) for n in nodes])
        states = np.array([availability[n.id] for n in nodes]) / scales.inventory
        u, s, vt = np.linalg.svd(phi, full_matrices=False)
        r = phi_rank.rank
        projection = vt[:r].T @ ((u[:, :r].T @ states) / s[:r, None])
        residual = states - phi @ projection
        orthogonal_norms = np.linalg.norm(residual, axis=0)
        threshold = max(phi_rank.tolerance, psi_rank.tolerance)
        result.append({
            "period": phi_rank.period, "augmented": psi_rank,
            "rank_increment": psi_rank.rank - r,
            "projection_coefficients_by_component": projection.T.tolist(),
            "residual_norm_by_component": orthogonal_norms.tolist(),
            "residual_singular_values": np.linalg.svd(residual, compute_uv=False).tolist(),
            "dependent_on_exogenous_by_component": (orthogonal_norms <= threshold).tolist(),
            "dependency_tolerance": threshold,
        })
    return tuple(result)


def binary_catalog_scalar(rule):
    """Represent the two-price argmax via a scalar threshold (exact arithmetic)."""
    if any(len(catalog) != 2 for catalog in rule.prices):
        raise ValueError("The equivalence requires two prices per product")
    stages = []
    for stage in rule.coefficients:
        row = []
        for (low, high), (p_low, p_high) in zip(stage, rule.prices, strict=True):
            c = (p_high - p_low) / 2
            row.append(ScalarCoefficients(
                p_low + c + c * (high.alpha - low.alpha),
                tuple(c * (b - a) for a, b in zip(low.beta, high.beta, strict=True)),
                tuple(c * (b - a) for a, b in zip(low.gamma, high.gamma, strict=True)),
            ))
        stages.append(tuple(row))
    return ScalarRule(tuple(stages), rule.prices, rule.scales)


def compare_vector_rules(left, right, cases):
    """Measure weight and selector shifts on common feature and state vectors."""
    observations = changes = 0
    weight_error = difference_error = 0.0
    domain = {side: {"sum_count": 0, "negative_count": 0, "max_sum_residual": 0.0,
                     "max_negative_residual": 0.0} for side in ("left", "right")}
    for period, history, available in cases:
        a = left.select(period, history, available)
        b = right.select(period, history, available)
        observations += len(a.prices)
        changes += sum(x != y for x, y in zip(a.prices, b.prices, strict=True))
        for selection, name in ((a, "left"), (b, "right")):
            sums, negative = selection.sum_residuals, selection.nonnegativity_residuals
            domain[name]["sum_count"] += sum(x > selection.simplex_tolerance for x in sums)
            domain[name]["negative_count"] += sum(x > selection.simplex_tolerance for x in negative)
            domain[name]["max_sum_residual"] = max(domain[name]["max_sum_residual"], *sums)
            domain[name]["max_negative_residual"] = max(domain[name]["max_negative_residual"], *negative)
        for x, y in zip(a.weights, b.weights, strict=True):
            weight_error = max(weight_error, *(abs(i - j) for i, j in zip(x, y, strict=True)))
            for i, j in combinations(range(len(x)), 2):
                difference_error = max(difference_error, abs((x[i] - x[j]) - (y[i] - y[j])))
    return {"observations": observations, "selector_changes": changes, "max_weight_change": weight_error,
            "max_pairwise_difference_change": difference_error, "domain": domain}
