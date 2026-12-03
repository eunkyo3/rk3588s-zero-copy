#!/usr/bin/env python3
"""M9-H2's rules (prereg/M9.md §2, §5), in one place: tools/m9_coco.py (the evaluation, in the evaluation image)
and tools/m9_report.py (the report, standard library only) both call these.

  - h2_verdicts: the spec-literal and the practical verdict from D, the difference at the pipeline's settings and
    the five folds' differences, and the same three of C's second run when the pass ran C twice (§5 (iii)).
  - h2_unmet: which of the practical adoption's conditions do not hold, by name, for the report's note on what
    decided an indeterminate verdict.
  - audit_trigger: §5's check that results trigger: with YOLOv8n, AP_B below 15.0 or |AP_C − AP_B| above 5.
  - points: a difference of two of COCOeval's values in percentage points, as the evaluation writes it.
Differences are in percentage points, unrounded. A threshold met exactly counts as met (§2, A17's reading).
Standard library only.
"""
from fractions import Fraction

MARGIN = -0.5  # §2: D and the difference at the pipeline's settings, in percentage points
FOLD_LIMIT = -1.0  # §2: each fold's difference
AUDIT_AP_B = Fraction(15)  # §5: AP_B below it, in percent
AUDIT_D = Fraction(5)  # §5: |AP_C − AP_B| above it, in percentage points


def points(x, y):
    """§2, §3: x − y in percentage points, "each AP ... × 100, unrounded": (x − y) × 100 computed exactly on the two
    values as COCOeval gives them (doubles, each an exact rational), then the nearest double. In floating point
    (x − y) × 100 and x × 100 − y × 100 can differ in the last digit and fall on either side of a threshold (0.3
    and 0.305: −0.5000000000000004 and −0.5); the exact difference has one value, and one rounding."""
    return float((Fraction(float(x)) - Fraction(float(y))) * 100)


def h2_unmet(d, d_pipeline, d_folds, name="C"):
    """The conditions of §2's practical adoption that do not hold for one run of C, as text; [] if all hold."""
    out = []
    if not d >= MARGIN:
        out.append(f"{name}: D {d!r} is below {MARGIN}")
    if not d_pipeline >= MARGIN:
        out.append(f"{name}: the difference at the pipeline's settings, {d_pipeline!r}, is below {MARGIN}")
    out += [f"{name}: fold {k}'s difference, {f!r}, is below {FOLD_LIMIT}" for k, f in enumerate(d_folds)
            if not f >= FOLD_LIMIT]
    return out


def h2_verdicts(d, d_pipeline, d_folds, second=None):
    """M9-H2's (spec-literal, practical) verdicts (§2) from D, the same difference at the pipeline's settings and
    in the five folds with M4 §2.3's rule, all in percentage points, unrounded; second is the same three for C's
    second run when the pass ran C twice (§5 (iii)), else None. A threshold met exactly counts as met."""
    spec = "adopted" if d >= MARGIN else "rejected"
    if d < MARGIN and (second is None or second[0] < MARGIN):
        return spec, "rejected"
    if not h2_unmet(d, d_pipeline, d_folds) and (second is None or not h2_unmet(*second)):
        return spec, "adopted"
    return spec, "indeterminate"


def audit_trigger(ap_b, d):
    """§5, "AP through B is far from M4's 36.8": (whether the check of the code and data against §1 and §4 is
    triggered, AP_B in percent, |AP_C − AP_B| in percentage points), the last two as Fractions. ap_b: COCOeval's
    AP of B with M4 §2.3's rule as the evaluation's record prints it (a fraction of 1); d: D as it prints it
    (percentage points). Exact on the records' decimals: triggered if AP_B < 15.0 or |AP_C − AP_B| > 5, and at
    exactly 15.0 or 5 it is not. It is triggered by results, is reported as such, and cannot by itself void a
    pass."""
    ap_b_percent, d_abs = Fraction(str(ap_b)) * 100, abs(Fraction(str(d)))
    return ap_b_percent < AUDIT_AP_B or d_abs > AUDIT_D, ap_b_percent, d_abs
