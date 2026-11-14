"""v1.14.5: Rolling-stock characteristic charts for the Executive Summary.

* Tractive Effort Curve: the train type's nominal (rated) tractive effort characteristic.
  A tabulated curve (``traction_curve``) is plotted directly; otherwise the standard
  constant-torque / constant-power model is used:

      F(v) = F_max            for v <= v_transition
      F(v) = P / v            for v >  v_transition,   v_transition = P / F_max

  v1.15.3: the plotted curve is the *effective* characteristic F(v) * PF at the simulated
  Operational Performance Factor, matching the engine (``traction.py`` scales the whole raw
  curve, constant-torque and constant-power regions alike, so v_transition = P / F_max is
  PF-invariant). A faint dotted line keeps the nominal (100 % rated) F_max as reference and a
  dotted line marks F_max * PF; the y-axis range stays at the nominal F_max * 1.15 so charts at
  different PFs are directly comparable. The acceleration limit and adhesion remain run-time
  limits applied by the simulation and are not drawn.

* Davis Resistance Decomposition: R(v) = A + B*v + C*v^2 (v in m/s), with each component.
  The A / B*v / C*v^2 / total traces are PF-invariant. v1.15.3 adds a faint dashed trace of the
  available tractive effort F(v) * PF (the same curve as the Tractive Effort chart); where it
  crosses R(v) inside 0..v_max the balancing speed is marked and recorded in the figure meta.

Neither chart shows braking (service braking is PF-scaled by the engine, emergency braking is
not; see the caption rendered above the charts). Both charts depend only on the train type and
the PF, so they are identical in FORWARD and REVERSE.
"""
from __future__ import annotations

import math
from typing import Any, List, Optional, Sequence, Tuple

import plotly.graph_objects as go

from headway.reporting.chart_theme import ChartColors, get_plotly_layout

KMH_PER_MS = 3.6
TRACTIVE_TRACE_NAME = "Tractive Effort F(v)"
DAVIS_TRACE_NAMES = ("A (rolling)", "B·v (mechanical)", "C·v² (aerodynamic)", "Total R(v)")
AVAILABLE_TE_TRACE_NAME = "Available Tractive Effort F(v)·PF"
BALANCING_TRACE_NAME = "Balancing speed"
BRAKING_NOT_PLOTTED = "not plotted"  # meta marker: neither chart carries a braking element
_SAMPLES = 200


def _get(obj: Any, name: str, default: Any = None) -> Any:
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _speed_grid_kmh(max_speed_kmh: float, extra: Sequence[float] = ()) -> List[float]:
    """Uniform 0..max grid plus exact break-points (e.g. v_transition) so knees are not smeared."""
    grid = {round(max_speed_kmh * i / _SAMPLES, 9) for i in range(_SAMPLES + 1)}
    grid.update(round(float(v), 9) for v in extra if 0.0 <= float(v) <= max_speed_kmh)
    return sorted(grid)


def max_speed_kmh_of(train_type: Any) -> float:
    v_ms = _get(train_type, "max_speed_ms")
    if v_ms is not None:
        return float(v_ms) * KMH_PER_MS
    return float(_get(train_type, "max_speed_kmh"))


def transition_speed_ms(train_type: Any) -> Optional[float]:
    """v_transition = P / F_max (m/s), or None when power or F_max is not defined."""
    p_w = _get(train_type, "power_w")
    f_n = _get(train_type, "max_tractive_effort_n")
    if not p_w or not f_n or float(p_w) <= 0 or float(f_n) <= 0:
        return None
    return float(p_w) / float(f_n)


def nominal_tractive_effort_n(train_type: Any, speed_ms: float) -> float:
    """Rated tractive effort at ``speed_ms``: min(F_max, P / v); F(0) = F_max."""
    f_max = float(_get(train_type, "max_tractive_effort_n"))
    p_w = float(_get(train_type, "power_w"))
    return f_max if speed_ms <= 0.0 else min(f_max, p_w / speed_ms)


def _pf(performance_factor: Any) -> float:
    """Effective PF as float; a missing value (None) is the nominal 1.0."""
    return 1.0 if performance_factor is None else float(performance_factor)


def _pf_pct(pf: float) -> str:
    return f"{pf * 100:.0f}"


def nominal_tractive_curve_kn(train_type: Any) -> Tuple[List[float], List[float], float, str]:
    """Nominal (100 % rated) curve: (x km/h, y kN, F_max kN, source). Shared by both charts."""
    v_max_kmh = max_speed_kmh_of(train_type)
    curve = list(_get(train_type, "traction_curve", None) or [])
    if curve:
        pts = sorted((float(_get(p, "speed_ms")) * KMH_PER_MS, float(_get(p, "force_n")) / 1000.0) for p in curve)
        x_kmh = [v for v, _ in pts]
        y_kn = [f for _, f in pts]
        return x_kmh, y_kn, max(y_kn), "tabulated traction curve"
    v_t_ms = transition_speed_ms(train_type)
    extra = [v_t_ms * KMH_PER_MS] if v_t_ms is not None else []
    x_kmh = _speed_grid_kmh(v_max_kmh, extra)
    y_kn = [nominal_tractive_effort_n(train_type, v / KMH_PER_MS) / 1000.0 for v in x_kmh]
    return x_kmh, y_kn, float(_get(train_type, "max_tractive_effort_n")) / 1000.0, "F(v) = min(F_max, P / v)"


def create_tractive_effort_figure(train_type: Any, performance_factor: float = 1.0) -> go.Figure:
    """Tractive Effort Curve at the effective PF: main trace F(v)*PF, faint dotted nominal F_max
    (100 % rated) line, dotted F_max*PF line, dashed v_transition line (PF-invariant)."""
    pf = _pf(performance_factor)
    tt_id = str(_get(train_type, "train_type_id", "TRAIN"))
    v_max_kmh = max_speed_kmh_of(train_type)
    v_t_ms = transition_speed_ms(train_type)
    x_kmh, y_nom_kn, f_max_kn, source = nominal_tractive_curve_kn(train_type)
    y_kn = [f * pf for f in y_nom_kn]
    f_max_eff_kn = f_max_kn * pf
    nominal_only = math.isclose(pf, 1.0, rel_tol=0.0, abs_tol=1e-12)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x_kmh, y=y_kn, mode="lines", name=TRACTIVE_TRACE_NAME,
        line=dict(color=ChartColors.SPEED_PROFILE, width=2.5),
        hovertemplate=(f"Speed: %{{x:.1f}} km/h<br>Effective tractive effort ({_pf_pct(pf)}% PF): "
                       "%{y:.1f} kN<extra></extra>"),
    ))
    fig.update_layout(get_plotly_layout(
        title=f"Tractive Effort Curve — {tt_id} (Effective at {_pf_pct(pf)}% PF)",
        xaxis_title="Speed (km/h)",
        yaxis_title="Tractive Effort (kN)",
        height=400,
    ))
    fig.update_xaxes(range=[0.0, v_max_kmh])
    fig.update_yaxes(range=[0.0, f_max_kn * 1.15])  # nominal range: comparable across PFs
    # Nominal reference (faint). At PF = 100 % it coincides with F_max*PF, so only one line is drawn.
    fig.add_hline(y=f_max_kn, line_dash="dot", line_color=ChartColors.TEXT_MUTED,
                  line_width=1.5 if nominal_only else 1.0, opacity=1.0 if nominal_only else 0.45,
                  annotation_text=f"F_max = {f_max_kn:.0f} kN (100% rated)", annotation_position="top right")
    if not nominal_only:
        fig.add_hline(y=f_max_eff_kn, line_dash="dot", line_color=ChartColors.SPEED_PROFILE, line_width=1.5,
                      annotation_text=f"F_max·PF = {f_max_eff_kn:.0f} kN ({_pf_pct(pf)}% PF)",
                      annotation_position="bottom right")
    if v_t_ms is not None and v_t_ms * KMH_PER_MS <= v_max_kmh:
        v_t_kmh = v_t_ms * KMH_PER_MS
        fig.add_vline(x=v_t_kmh, line_dash="dash", line_color=ChartColors.WARNING_AMBER, line_width=1.5,
                      annotation_text=f"v_transition = P / F_max = {v_t_ms:.1f} m/s ({v_t_kmh:.0f} km/h)",
                      annotation_position="top right")
    fig.update_layout(meta={"source": source, "f_max_kn": f_max_kn, "f_max_eff_kn": f_max_eff_kn,
                            "performance_factor": pf, "v_transition_ms": v_t_ms,
                            "max_speed_kmh": v_max_kmh, "braking": BRAKING_NOT_PLOTTED})
    return fig


def available_tractive_effort_kn(train_type: Any, speed_kmh: float, performance_factor: float = 1.0) -> float:
    """F(v)*PF in kN at ``speed_kmh``, on the very curve the Tractive Effort chart draws.

    Simplified model: exact min(F_max, P / v) * PF. Tabulated curve: linear interpolation of the
    plotted points, clamped to the first point below it and 0 above the last (engine policy)."""
    pf = _pf(performance_factor)
    if list(_get(train_type, "traction_curve", None) or []):
        x_kmh, y_kn, _, _ = nominal_tractive_curve_kn(train_type)
        v = float(speed_kmh)
        if v <= x_kmh[0]:
            return y_kn[0] * pf
        for (x0, f0), (x1, f1) in zip(zip(x_kmh, y_kn), zip(x_kmh[1:], y_kn[1:])):
            if x0 <= v <= x1:
                return (f0 + (v - x0) / (x1 - x0) * (f1 - f0)) * pf if x1 > x0 else f1 * pf
        return 0.0
    return nominal_tractive_effort_n(train_type, float(speed_kmh) / KMH_PER_MS) / 1000.0 * pf


def balancing_speed_kmh(train_type: Any, performance_factor: float = 1.0) -> Optional[float]:
    """Lowest speed in (0, v_max] where F(v)*PF falls to R(v) (traction = resistance), else None.

    Scans the plotted grid plus the curve break-points for the first sign change of F*PF - R and
    refines it by bisection (F*PF - R is continuous on each scanned interval)."""
    pf = _pf(performance_factor)
    v_max_kmh = max_speed_kmh_of(train_type)
    x_te, _, _, _ = nominal_tractive_curve_kn(train_type)
    grid = _speed_grid_kmh(v_max_kmh, x_te)

    def g(v: float) -> float:
        return available_tractive_effort_kn(train_type, v, pf) - davis_components_kn(train_type, v)[3]

    prev_v, prev_g = grid[0], g(grid[0])
    if prev_g <= 0.0:
        return None  # no positive surplus even at standstill: the train cannot start
    for v in grid[1:]:
        gv = g(v)
        if gv <= 0.0:
            lo, hi = prev_v, v
            for _ in range(80):
                mid = 0.5 * (lo + hi)
                if g(mid) > 0.0:
                    lo = mid
                else:
                    hi = mid
            return 0.5 * (lo + hi)
        prev_v, prev_g = v, gv
    return None


def davis_components_kn(train_type: Any, speed_kmh: float) -> tuple:
    """(A, B*v, C*v^2, total) in kN at ``speed_kmh`` (v = speed_kmh / 3.6 m/s)."""
    v = float(speed_kmh) / KMH_PER_MS
    a = float(_get(train_type, "davis_a_n", 0.0) or 0.0)
    b = float(_get(train_type, "davis_b_ns_m", _get(train_type, "davis_b_ns_per_m", 0.0)) or 0.0)
    c = float(_get(train_type, "davis_c_ns2_m2", _get(train_type, "davis_c_ns2_per_m2", 0.0)) or 0.0)
    ra, rb, rc = a / 1000.0, b * v / 1000.0, c * v * v / 1000.0
    return ra, rb, rc, ra + rb + rc


def create_davis_resistance_figure(train_type: Any, performance_factor: float = 1.0) -> go.Figure:
    """Davis Resistance Decomposition: three component traces plus the total (PF-invariant), a
    faint dashed available tractive effort F(v)*PF trace and, if inside 0..v_max, the balancing
    speed where F(v)*PF = R(v)."""
    pf = _pf(performance_factor)
    tt_id = str(_get(train_type, "train_type_id", "TRAIN"))
    v_max_kmh = max_speed_kmh_of(train_type)
    x_kmh = _speed_grid_kmh(v_max_kmh)
    comps = [davis_components_kn(train_type, v) for v in x_kmh]
    styles = (
        dict(dash="dot", color=ChartColors.TEXT_MUTED, width=1.8),
        dict(dash="dash", color=ChartColors.ACCENT_TEAL, width=1.8),
        dict(dash="dashdot", color=ChartColors.WARNING_AMBER, width=1.8),
        dict(dash="solid", color=ChartColors.PRIMARY_NAVY, width=2.8),
    )
    fig = go.Figure()
    for i, (name, line) in enumerate(zip(DAVIS_TRACE_NAMES, styles)):
        fig.add_trace(go.Scatter(
            x=x_kmh, y=[c[i] for c in comps], mode="lines", name=name, line=line,
            hovertemplate=f"{name}<br>Speed: %{{x:.1f}} km/h<br>R: %{{y:.2f}} kN<extra></extra>",
        ))
    # v1.15.3: available tractive effort F(v)*PF -- the Tractive Effort chart's own curve.
    x_te, y_te_nom, _, _ = nominal_tractive_curve_kn(train_type)
    fig.add_trace(go.Scatter(
        x=x_te, y=[f * pf for f in y_te_nom], mode="lines", name=AVAILABLE_TE_TRACE_NAME,
        line=dict(dash="longdash", color=ChartColors.SPEED_PROFILE, width=1.5), opacity=0.55,
        hovertemplate=(f"Available tractive effort ({_pf_pct(pf)}% PF)<br>Speed: %{{x:.1f}} km/h<br>"
                       "F: %{y:.1f} kN<extra></extra>"),
    ))
    fig.update_layout(get_plotly_layout(
        title=f"Davis Resistance Decomposition — {tt_id} (at {_pf_pct(pf)}% PF)",
        xaxis_title="Speed (km/h)",
        yaxis_title="Resistance / Tractive Effort (kN)",
        height=400,
    ))
    fig.update_xaxes(range=[0.0, v_max_kmh])
    ra, rb, rc, rt = davis_components_kn(train_type, v_max_kmh)
    # PF-invariant y-range: the resistance curves stay legible (the F*PF curve is clipped at low
    # speed), while the nominal F(v_max) is always in view so the traction curve never vanishes.
    r_peak = max(c[3] for c in comps)
    y_top = max(r_peak * 1.25, available_tractive_effort_kn(train_type, v_max_kmh, 1.0) * 1.15)
    fig.update_yaxes(range=[0.0, y_top])
    pct = [(100.0 * r / rt) if rt > 0 else 0.0 for r in (ra, rb, rc)]
    fig.add_annotation(
        x=v_max_kmh, y=rt, xref="x", yref="y", xanchor="right", yanchor="bottom", ax=-40, ay=-30,
        text=(f"<b>R_total = {rt:.1f} kN</b> at {v_max_kmh:.0f} km/h<br>"
              f"A {pct[0]:.0f}% · B·v {pct[1]:.0f}% · C·v² {pct[2]:.0f}%"),
        showarrow=True, arrowhead=2, bgcolor="rgba(255, 255, 255, 0.9)",
        bordercolor=ChartColors.PRIMARY_NAVY, borderwidth=1, font=dict(size=11, color=ChartColors.TEXT_DARK),
    )
    v_bal = balancing_speed_kmh(train_type, pf)
    if v_bal is not None:
        r_bal = davis_components_kn(train_type, v_bal)[3]
        fig.add_trace(go.Scatter(
            x=[v_bal], y=[r_bal], mode="markers", name=BALANCING_TRACE_NAME, showlegend=False,
            marker=dict(symbol="x", size=11, color=ChartColors.PRIMARY_NAVY, line=dict(width=2)),
            hovertemplate="Balancing speed: %{x:.1f} km/h<br>F·PF = R = %{y:.1f} kN<extra></extra>",
        ))
        fig.add_annotation(
            x=v_bal, y=r_bal, xref="x", yref="y", xanchor="right", yanchor="top", ax=-50, ay=35,
            text=f"Balancing speed ≈ {v_bal:.0f} km/h<br>F·PF = R = {r_bal:.1f} kN",
            showarrow=True, arrowhead=2, bgcolor="rgba(255, 255, 255, 0.9)",
            bordercolor=ChartColors.SPEED_PROFILE, borderwidth=1, font=dict(size=11, color=ChartColors.TEXT_DARK),
        )
    fig.update_layout(meta={"max_speed_kmh": v_max_kmh, "r_total_at_max_kn": rt,
                            "pct_a": pct[0], "pct_b": pct[1], "pct_c": pct[2],
                            "performance_factor": pf,
                            "available_te_at_max_kn": available_tractive_effort_kn(train_type, v_max_kmh, pf),
                            "balancing_speed_kmh": v_bal, "braking": BRAKING_NOT_PLOTTED})
    return fig


def rolling_stock_curves_caption(performance_factor: float = 1.0) -> str:
    """v1.15.3: caption rendered under the "Rolling Stock Characteristics — Performance Curves" title."""
    return ("The performance curves below reflect the effective traction and service-braking capabilities "
            f"at the simulated Operational Performance Factor of {_pf(performance_factor) * 100:.0f}%; "
            "emergency braking is unscaled (100%).")


def primary_train_type(package_metadata: dict) -> Optional[Any]:
    """The run's train type (metadata ``train_type_id``) from the project, else its first train type."""
    project = (package_metadata or {}).get("project")
    types = list(getattr(getattr(project, "rolling_stock", None), "train_types", None) or [])
    if not types:
        return None
    wanted = (package_metadata or {}).get("train_type_id")
    return next((t for t in types if _get(t, "train_type_id") == wanted), types[0])
