"""Selection within a family from a separate and fully verified validation panel."""

from math import fsum, isfinite


def select_validation(candidates, validation_scores, tolerance):
    if not isfinite(tolerance) or tolerance < 0:
        raise ValueError("Validation tie tolerance must be finite and nonnegative")
    if len({c["id"] for c in candidates}) != len(candidates):
        raise ValueError("Candidate identifiers must be unique")
    if {c["id"] for c in candidates} != validation_scores.keys() or not candidates:
        raise ValueError("Every training-verified candidate must have a validation result")
    means = {}
    count = None
    for candidate in candidates:
        key = candidate["id"]
        scores = validation_scores[key]
        if not scores or not all(isfinite(x) for x in scores):
            raise ValueError(f"{key}: incomplete or nonfinite validation profits")
        if count is not None and len(scores) != count:
            raise ValueError("Validation candidates must share the complete panel")
        count = len(scores)
        means[key] = fsum(scores) / count
    maximum = max(means.values())
    tied = [row for row in candidates if means[row["id"]] >= maximum - tolerance]
    chosen = min(tied, key=lambda row: (not row["gamma_zero_reference"], row["id"]))
    return chosen, {"means": means, "best_mean": maximum, "tolerance": tolerance,
                    "tied": sorted(row["id"] for row in tied), "selected": chosen["id"],
                    "reason": "gamma_zero_in_tie" if len(tied) > 1 and chosen["gamma_zero_reference"]
                    else "lexical_tie" if len(tied) > 1 else "highest_validation_mean"}
