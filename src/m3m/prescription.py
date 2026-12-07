"""Parameterized NDRE prescription scenarios; not calibrated fertilizer advice.

The functions accept a grid table, so the UI can call the same engine.
Areas for totals are physical in-field polygon areas; valid image areas only
weight interpolation. No interpolated value becomes an observed source.
"""
from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PrescriptionParameters:
    n0_kg_n_ha: float
    response_k: float = 0.5
    maximum_adjustment: float = 0.2
    budget_mode: str = "equal_total"
    product_n_fraction: float = 0.46
    product_price_eur_kg: float = 0.5
    uniform_operation_eur_ha: float = 10.0
    variable_operation_eur_ha: float = 15.0
    balance_tolerance_kg_n: float = 1e-8
    balance_max_iterations: int = 90

    def validate(self):
        """检查情景参数是否有限、非负且处于允许范围，并验证预算模式、成本和求解器设置。"""
        values = list(self.__dict__.values())
        if not all(np.isfinite(x) for x in values if isinstance(x, (float, int))):
            raise ValueError("Parameters must be finite")
        if self.n0_kg_n_ha < 0 or self.response_k < 0:
            raise ValueError("N0 and response_k must be nonnegative")
        if not 0 <= self.maximum_adjustment < 1:
            raise ValueError("maximum_adjustment must be in [0, 1)")
        if not 0 < self.product_n_fraction <= 1:
            raise ValueError("product_n_fraction must be in (0, 1]")
        if min(self.product_price_eur_kg, self.uniform_operation_eur_ha,
               self.variable_operation_eur_ha) < 0:
            raise ValueError("Costs must be nonnegative")
        if self.budget_mode not in ("equal_total", "raw_ratio"):
            raise ValueError("Unknown budget_mode")
        if self.balance_tolerance_kg_n <= 0:
            raise ValueError("Balance tolerance must be positive, in kg N")
        if (isinstance(self.balance_max_iterations, bool)
                or not isinstance(self.balance_max_iterations, int)
                or self.balance_max_iterations < 1):
            raise ValueError("Balance maximum iterations must be a positive integer")


def baseline_budget(crop_need, yield_adjustment, credited_nmin,
                    other_credits, already_applied_n):
    """A transparent scenario budget. Unknown entries must not silently be zero."""
    vals = [crop_need, yield_adjustment, credited_nmin, other_credits, already_applied_n]
    if any(x is None or not np.isfinite(x) for x in vals):
        raise ValueError("Budget requires explicit scenario inputs for unknowns")
    if min(crop_need, credited_nmin, other_credits, already_applied_n) < 0:
        raise ValueError("Need and deductions must be nonnegative")
    return max(0.0, float(crop_need + yield_adjustment - credited_nmin
                          - other_credits - already_applied_n))


def neighbor_matrix(grid):
    """Eight-neighbor area weights, expanded to the first available ring.

    Columns refer only to original eligible grids. An expansion is explicitly
    recorded; there is no recursive filling or use of outside-field cells.
    """
    required = ["region_id", "grid_row", "grid_col", "eligible", "valid_area_m2",
                "field_area_m2", "ndre_median"]
    if any(c not in grid for c in required) or grid.region_id.duplicated().any():
        raise ValueError("Missing grid columns or duplicate region IDs")
    if not grid.eligible.isin([True, False]).all():
        raise ValueError("eligible must be boolean")
    src = np.flatnonzero(grid.eligible.to_numpy(dtype=bool))
    if len(src) == 0:
        raise ValueError("At least one eligible grid is required")
    areas = grid.valid_area_m2.to_numpy(dtype=float)[src]
    if (areas <= 0).any() or not np.isfinite(areas).all():
        raise ValueError("Source valid areas must be positive")
    if not np.isfinite(grid.ndre_median.to_numpy(dtype=float)[src]).all():
        raise ValueError("Source NDRE must be finite")
    if (grid.field_area_m2 <= 0).any() or not np.isfinite(grid.field_area_m2).all():
        raise ValueError("Physical field areas must be positive")
    weights = np.zeros((len(grid), len(src)), dtype=float)
    source_col = {int(i): col for col, i in enumerate(src)}
    rows = grid.grid_row.to_numpy(dtype=int)
    cols = grid.grid_col.to_numpy(dtype=int)
    ids = grid.region_id.to_numpy(dtype=int)
    details = []
    for i in range(len(grid)):
        if i in source_col:
            weights[i, source_col[i]] = 1.0
            continue
        dist = np.maximum(abs(rows[src] - rows[i]), abs(cols[src] - cols[i]))
        radius = int(dist.min())
        chosen = np.flatnonzero(dist == radius)
        w = areas[chosen] / areas[chosen].sum()
        weights[i, chosen] = w
        for j, v in zip(chosen, w):
            details.append({"target_id": int(ids[i]), "source_id": int(ids[src[j]]),
                            "search_radius_cells": radius, "source_valid_area_m2": areas[j],
                            "weight": float(v)})
    return src, weights, pd.DataFrame(details)


def _balance_offset(raw, weights, area_ha, p):
    """Solve the elemental-N budget residual, retaining a numerical audit."""
    diagnostic = dict(balance_method="not_requested", balance_converged=None,
        balance_status="not_requested", balance_iterations=0,
        balance_initial_lower=None, balance_initial_upper=None,
        balance_initial_lower_residual_kg_n=None, balance_initial_upper_residual_kg_n=None,
        balance_final_lower=None, balance_final_upper=None,
        balance_final_interval_width=None, balance_solver_residual_kg_n=None)
    trace = []
    if p.budget_mode != "equal_total":
        return 0.0, diagnostic, trace

    def residual(c):
        """对候选偏移量重新应用限幅和邻格权重，计算相对全田氮预算的有符号残差。"""
        delta = weights @ np.clip(raw + c, -p.maximum_adjustment, p.maximum_adjustment)
        return float(p.n0_kg_n_ha * np.dot(area_ha, delta))

    bound = float(np.abs(raw).max() + 2.0)
    low, high = -bound, bound
    f_low, f_high = residual(low), residual(high)
    diagnostic.update(balance_method="bisection", balance_initial_lower=low,
        balance_initial_upper=high, balance_initial_lower_residual_kg_n=f_low,
        balance_initial_upper_residual_kg_n=f_high)
    if f_low > 0 or f_high < 0:
        raise RuntimeError("Initial bisection interval does not bracket the budget target")
    offset, error = 0.0, residual(0.0)
    status = "already_balanced"
    iterations = 0
    if abs(error) > p.balance_tolerance_kg_n:
        status = "maximum_iterations"
        for iterations in range(1, p.balance_max_iterations + 1):
            offset = (low + high) / 2.0
            if offset == low or offset == high:
                status = "floating_point_limit"
                break
            error = residual(offset)
            trace.append(dict(iteration=iterations, lower=low, upper=high,
                interval_width=high-low, candidate_offset=offset, residual_kg_n=error))
            if error > 0:
                high = offset
            else:
                low = offset
            if abs(error) <= p.balance_tolerance_kg_n:
                status = "residual_tolerance"
                break
    converged = abs(error) <= p.balance_tolerance_kg_n
    diagnostic.update(balance_status=status, balance_iterations=iterations,
        balance_converged=converged, balance_final_lower=low,
        balance_final_upper=high, balance_final_interval_width=high-low,
        balance_solver_residual_kg_n=error)
    if not converged:
        raise RuntimeError(f"Budget balance did not converge: {diagnostic}")
    return offset, diagnostic, trace


def calculate_prescription(grid, parameters, prepared=None, balance_trace=None):
    """Return per-grid elemental-N/product amounts and a cost summary.

    Equal-total balancing solves an offset before clipping, including the
    effect of all interpolated cells, keeping both the cap and the N budget.
    """
    parameters.validate()
    src, weights, audit = prepared if prepared is not None else neighbor_matrix(grid)
    p = parameters
    source_ndre = grid.ndre_median.to_numpy(dtype=float)[src]
    ref = float(np.median(source_ndre))
    if ref <= 0:
        raise ValueError("Relative-ratio scenario requires a positive NDRE reference")
    score = (ref - source_ndre) / ref
    area_ha = grid.field_area_m2.to_numpy(dtype=float) / 10000.0
    raw = p.response_k * score
    offset, diagnostics, trace = _balance_offset(raw, weights, area_ha, p)
    if balance_trace is not None:
        balance_trace.extend(trace)
    source_delta = np.clip(raw + offset, -p.maximum_adjustment, p.maximum_adjustment)
    delta = weights @ source_delta
    rates = p.n0_kg_n_ha * (1 + delta)
    out = grid.copy()
    out["ndre_reference"] = ref
    out["adjustment_delta"] = delta
    out["rate_kg_n_ha"] = rates
    out["uniform_rate_kg_n_ha"] = p.n0_kg_n_ha
    out["amount_kg_n"] = rates * area_ha
    out["product_rate_kg_ha"] = rates / p.product_n_fraction
    out["product_amount_kg"] = out.amount_kg_n / p.product_n_fraction
    out["material_cost_eur"] = out.product_amount_kg * p.product_price_eur_kg
    out["assignment_method"] = np.where(grid.eligible, "ndre_scenario", "neighbor_interpolation")
    out["search_radius_cells"] = 0
    out["source_neighbor_count"] = 0
    out["source_neighbor_ids"] = ""
    out["source_neighbor_weights"] = ""
    for rid, sub in audit.groupby("target_id"):
        idx = out.index[out.region_id == rid][0]
        out.loc[idx, "search_radius_cells"] = int(sub.search_radius_cells.iloc[0])
        out.loc[idx, "source_neighbor_count"] = len(sub)
        out.loc[idx, "source_neighbor_ids"] = ";".join(str(int(x)) for x in sub.source_id)
        out.loc[idx, "source_neighbor_weights"] = ";".join(f"{x:.12g}" for x in sub.weight)
    area = float(area_ha.sum())
    mass = float(out.amount_kg_n.sum())
    uniform_n = area * p.n0_kg_n_ha
    material = float(out.material_cost_eur.sum())
    uniform_material = uniform_n / p.product_n_fraction * p.product_price_eur_kg
    summary = dict(p.__dict__)
    summary.update(diagnostics)
    summary.update(source_count=len(src),
        sources_at_lower_cap=int(np.isclose(source_delta, -p.maximum_adjustment, rtol=0, atol=1e-12).sum()),
        sources_at_upper_cap=int(np.isclose(source_delta, p.maximum_adjustment, rtol=0, atol=1e-12).sum()))
    summary.update(ndre_reference=ref, balancing_offset=offset, field_area_ha=area,
                   total_n_kg=mass, uniform_n_kg=uniform_n, n_difference_kg=mass-uniform_n,
                   product_amount_kg=float(out.product_amount_kg.sum()),
                   material_cost_eur=material, uniform_material_cost_eur=uniform_material,
                   variable_operation_cost_eur=area*p.variable_operation_eur_ha,
                   uniform_operation_cost_eur=area*p.uniform_operation_eur_ha,
                   total_cost_eur=material+area*p.variable_operation_eur_ha,
                   uniform_total_cost_eur=uniform_material+area*p.uniform_operation_eur_ha,
                   minimum_rate=float(rates.min()), maximum_rate=float(rates.max()),
                   minimum_delta=float(delta.min()), maximum_delta=float(delta.max()))
    summary["cost_difference_eur"] = summary["total_cost_eur"]-summary["uniform_total_cost_eur"]
    return out, summary
