"""Paired statistics from independent training blocks and common test paths."""

from math import fsum, isfinite, sqrt
from statistics import median, stdev


def _quantile(sorted_values, quantile):
    position = (len(sorted_values) - 1) * quantile
    low = int(position)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)


def describe(values, confidence=.95, *, infer=True):
    """Sample summaries and a Student interval for the mean of independent inputs."""
    data = sorted(values)
    if not data or not all(isfinite(x) for x in data) or not 0 < confidence < 1:
        raise ValueError("Statistics need finite observations and a valid confidence level")
    n = len(data)
    mean = fsum(data) / n
    sd = stdev(data) if n > 1 else None
    result = {"n": n, "mean": mean, "sd": sd, "median": median(data),
              "q05": _quantile(data, .05), "q25": _quantile(data, .25),
              "q75": _quantile(data, .75), "q95": _quantile(data, .95)}
    if not infer:
        return result
    se = sd / sqrt(n) if sd is not None else None
    if se is None:
        ci = None
    else:
        from scipy.stats import t
        critical = float(t.ppf((1 + confidence) / 2, n - 1))
        ci = (mean - critical * se, mean + critical * se)
    return dict(result, standard_error=se, confidence=confidence, interval=ci)


def by_training_block(blocks, confidence=.95):
    """Give each independent adjustment one vote. Pooled quantiles are descriptive."""
    conditional = {key: describe(values, confidence) for key, values in blocks.items()}
    across = describe([row["mean"] for row in conditional.values()], confidence)
    within = [row["sd"] ** 2 for row in conditional.values() if row["sd"] is not None]
    pooled = describe([x for values in blocks.values() for x in values], confidence, infer=False)
    return {"independent_training_blocks": across, "conditional_by_block": conditional,
            "average_within_block_sd": sqrt(fsum(within) / len(within)) if within else None,
            "pooled_descriptive": pooled}


def paired(left, right):
    def keyed(rows):
        result = {row["trajectory"]: row["metrics"]["profit"] for row in rows}
        if len(result) != len(rows):
            raise ValueError("Duplicate trajectory in paired observations")
        return result

    first, second = keyed(left), keyed(right)
    if first.keys() != second.keys() or not first:
        raise ValueError("Paired comparisons require the identical nonempty trajectory panel")
    return {i: first[i] - second[i] for i in sorted(first)}
