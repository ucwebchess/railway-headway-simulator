"""v1.15.3: the rolling-stock performance curves are drawn at the simulated (effective)
Operational Performance Factor, not at the nominal 100 % rating.

The engine (traction.py, unchanged) scales the whole raw traction curve by PF; service braking
is PF-scaled (braking.py, unchanged) while emergency braking is not. The Executive Summary
charts and their caption must say the same thing:

* Tractive Effort: main trace F(v)*PF, faint dotted nominal F_max (100 % rated), dotted
  F_max*PF, nominal y-range, PF-invariant v_transition, title "(Effective at X% PF)".
* Davis: A / B*v / C*v^2 / total traces are PF-invariant; a faint dashed F(v)*PF trace and, if
  inside 0..v_max, the balancing speed F(v)*PF = R(v) (meta["balancing_speed_kmh"]).
* Caption under "Rolling Stock Characteristics — Performance Curves" (HTML + PDF).
* Neither chart carries a braking element (meta["braking"] == "not plotted").

Real pipeline runs on corrected example 07 (TRN_HSR, F_max 320 kN, P 8.8 MW): explicit PF 0.80
and analysis AN_HSR_HSR_UP_95 (PF 0.95), both directions.
"""
from __future__ import annotations

import json

import numpy as np
import pytest
from reportlab import rl_config

from headway.infrastructure.direction import RunningDirection
from headway.reporting.charts_rolling_stock import (
    AVAILABLE_TE_TRACE_NAME,
    BALANCING_TRACE_NAME,
    BRAKING_NOT_PLOTTED,
    DAVIS_TRACE_NAMES,
    TRACTIVE_TRACE_NAME,
    create_davis_resistance_figure,
    create_tractive_effort_figure,
)
from headway.reporting.html_renderer import HtmlReportRenderer
from headway.reporting.pdf_renderer import PdfReportRenderer
from headway.ui.simulation_runner import SimulationRunner
from tests.corrected_variants import load_corrected_variant

FWD, REV = RunningDirection.FORWARD, RunningDirection.REVERSE
DIRECTIONS = (FWD, REV)
HSR_F_MAX_KN = 320.0
HSR_V_TRANSITION_MS = 8.8e6 / 320_000.0  # 27.5 m/s, PF-invariant
CAPTION = ("The performance curves below reflect the effective traction and service-braking capabilities "
           "at the simulated Operational Performance Factor of {pct}%; emergency braking is unscaled (100%).")


@pytest.fixture(scope="module")
def project():
    return load_corrected_variant("07_hsr_140km")[0]


@pytest.fixture(scope="module")
def hsr_tt(project):
    return next(t for t in project.rolling_stock.train_types if t.train_type_id == "TRN_HSR")


def _runs(project, **kw):
    return {d: SimulationRunner.run_simulation_pipeline(project, running_direction=d, **kw) for d in DIRECTIONS}


@pytest.fixture(scope="module")
def pf80(project):
    return _runs(project, performance_factor=0.80)


@pytest.fixture(scope="module")
def pf95(project):
    return _runs(project, analysis_id="AN_HSR_HSR_UP_95")


def _trace_json(trace) -> str:
    return json.dumps(trace.to_plotly_json(), sort_keys=True, default=str)


def _hlines(fig):
    return sorted((s for s in fig.layout.shapes if s.y0 == s.y1), key=lambda s: s.y0)


def test_tractive_curve_scales_with_pf(pf80, hsr_tt):
    nominal = create_tractive_effort_figure(hsr_tt)  # PF 1.0 reference
    assert max(nominal.data[0].y) == pytest.approx(HSR_F_MAX_KN)
    assert nominal.layout.title.text == "<b>Tractive Effort Curve — TRN_HSR (Effective at 100% PF)</b>"
    assert [s.y0 for s in _hlines(nominal)] == [pytest.approx(HSR_F_MAX_KN)]

    for d in DIRECTIONS:
        pkg, doc = pf80[d][0], pf80[d][1]
        assert pkg.metadata["performance_factor"] == pytest.approx(0.80)
        assert doc.executive_kpis.performance_factor == pytest.approx(0.80)
        fig = doc.figures_data["fig_tractive_effort"]
        assert [t.name for t in fig.data] == [TRACTIVE_TRACE_NAME]
        assert fig.layout.title.text == "<b>Tractive Effort Curve — TRN_HSR (Effective at 80% PF)</b>"
        # Max Y is exactly 80 % of the nominal maximum (256 of 320 kN) ...
        assert max(fig.data[0].y) == pytest.approx(0.80 * max(nominal.data[0].y), rel=1e-12)
        assert max(fig.data[0].y) == pytest.approx(256.0, rel=1e-12)
        # ... and so is every point (constant torque and constant power alike), on the same grid.
        assert tuple(fig.data[0].x) == tuple(nominal.data[0].x)
        for f, f_nom in zip(fig.data[0].y, nominal.data[0].y):
            assert f == pytest.approx(0.80 * f_nom, rel=1e-12, abs=1e-12)
        # Faint nominal reference + dotted F_max*PF; nominal y-range; v_transition unchanged.
        nom_line, eff_line = _hlines(fig)[::-1]
        assert nom_line.y0 == pytest.approx(HSR_F_MAX_KN) and nom_line.line.dash == "dot"
        assert eff_line.y0 == pytest.approx(256.0) and eff_line.line.dash == "dot"
        assert nom_line.opacity < 1.0
        texts = [a.text or "" for a in fig.layout.annotations]
        assert "F_max = 320 kN (100% rated)" in texts and "F_max·PF = 256 kN (80% PF)" in texts
        assert tuple(fig.layout.yaxis.range) == tuple(nominal.layout.yaxis.range) == (0.0, pytest.approx(368.0))
        vline = [s for s in fig.layout.shapes if s.x0 == s.x1]
        assert len(vline) == 1 and vline[0].x0 == pytest.approx(HSR_V_TRANSITION_MS * 3.6)
        assert fig.layout.meta["v_transition_ms"] == pytest.approx(HSR_V_TRANSITION_MS)
        assert fig.layout.meta["performance_factor"] == pytest.approx(0.80)
        assert fig.layout.meta["f_max_kn"] == pytest.approx(HSR_F_MAX_KN)
        assert fig.layout.meta["f_max_eff_kn"] == pytest.approx(256.0)
    # Direction symmetry: the curve depends on train type and PF only.
    assert pf80[FWD][1].figures_data["fig_tractive_effort"].to_json() == \
        pf80[REV][1].figures_data["fig_tractive_effort"].to_json()


def test_davis_curve_is_invariant(pf80, hsr_tt):
    full, half = create_davis_resistance_figure(hsr_tt, 1.0), create_davis_resistance_figure(hsr_tt, 0.50)
    # A, B*v, C*v^2 and total R(v) are byte-identical at PF 1.0 and 0.50 ...
    assert tuple(t.name for t in full.data[:4]) == tuple(t.name for t in half.data[:4]) == DAVIS_TRACE_NAMES
    for a, b in zip(full.data[:4], half.data[:4]):
        assert _trace_json(a) == _trace_json(b)
    # ... as are the R_total annotation and the y-range; only the title and F(v)*PF move.
    assert full.layout.annotations[0].to_plotly_json() == half.layout.annotations[0].to_plotly_json()
    assert tuple(full.layout.yaxis.range) == tuple(half.layout.yaxis.range)
    assert full.layout.title.text == "<b>Davis Resistance Decomposition — TRN_HSR (at 100% PF)</b>"
    assert half.layout.title.text == "<b>Davis Resistance Decomposition — TRN_HSR (at 50% PF)</b>"
    avail_full, avail_half = full.data[4], half.data[4]
    assert avail_full.name == avail_half.name == AVAILABLE_TE_TRACE_NAME
    assert avail_full.line.dash == "longdash" and avail_full.opacity < 1.0
    te = create_tractive_effort_figure(hsr_tt, 0.50).data[0]
    assert tuple(avail_half.x) == tuple(te.x) and tuple(avail_half.y) == tuple(te.y)  # same curve as TE chart
    for f, f_full in zip(avail_half.y, avail_full.y):
        assert f == pytest.approx(0.5 * f_full, rel=1e-12, abs=1e-12)

    # Balancing speed: none in range at PF 1.0 (F(320) = 99 kN > R = 59.5 kN); at PF 0.50 it is the
    # root of 0.5 * P / v = A + B v + C v^2  <=>  C v^3 + B v^2 + A v - 0.5 P = 0 (v in m/s).
    assert full.layout.meta["balancing_speed_kmh"] is None
    assert [t.name for t in full.data] == [*DAVIS_TRACE_NAMES, AVAILABLE_TE_TRACE_NAME]
    roots = np.roots([hsr_tt.davis_c_ns2_m2, hsr_tt.davis_b_ns_m, hsr_tt.davis_a_n, -0.5 * hsr_tt.power_w])
    v_expected_kmh = 3.6 * float(next(r.real for r in roots if abs(r.imag) < 1e-9 and r.real > 0))
    assert v_expected_kmh > HSR_V_TRANSITION_MS * 3.6  # in the constant-power region
    assert half.layout.meta["balancing_speed_kmh"] == pytest.approx(v_expected_kmh, abs=1e-6)
    assert half.layout.meta["balancing_speed_kmh"] == pytest.approx(298.7, abs=0.1)
    marker = half.data[5]
    assert marker.name == BALANCING_TRACE_NAME and marker.mode == "markers"
    assert marker.x[0] == pytest.approx(v_expected_kmh, abs=1e-6)
    assert any("Balancing speed ≈ 299 km/h" in (a.text or "") for a in half.layout.annotations)

    # Real pipeline at PF 0.80 (both directions): resistance traces identical to the PF 1.0 build.
    for d in DIRECTIONS:
        fig = pf80[d][1].figures_data["fig_davis_resistance"]
        assert fig.layout.title.text == "<b>Davis Resistance Decomposition — TRN_HSR (at 80% PF)</b>"
        for a, b in zip(fig.data[:4], full.data[:4]):
            assert _trace_json(a) == _trace_json(b)
        assert fig.layout.meta["performance_factor"] == pytest.approx(0.80)
        assert fig.layout.meta["balancing_speed_kmh"] is None  # F(320)*0.8 = 79.2 kN > 59.5 kN
        assert fig.layout.meta["available_te_at_max_kn"] == pytest.approx(0.80 * 99.0)


def test_narrative_includes_pf(pf95, tmp_path):
    expected = CAPTION.format(pct=95)
    saved = rl_config.pageCompression
    rl_config.pageCompression = 0
    try:
        for d in DIRECTIONS:
            pkg, doc = pf95[d][0], pf95[d][1]
            assert pkg.metadata["performance_factor"] == pytest.approx(0.95)
            assert doc.executive_kpis.performance_factor == pytest.approx(0.95)
            assert doc.rolling_stock_curves_caption == expected
            assert doc.to_dict()["rolling_stock_curves_caption"] == expected
            assert "(Effective at 95% PF)" in doc.figures_data["fig_tractive_effort"].layout.title.text
            assert "(at 95% PF)" in doc.figures_data["fig_davis_resistance"].layout.title.text
            # HTML: directly under the box title, before the two charts.
            html = HtmlReportRenderer.render(doc, embed_interactive_plotly=True)
            block = html.split("Rolling Stock Characteristics — Performance Curves</h3>", 1)[1]
            assert block.index(expected) < block.index("rs-chart")
            assert "rs-curves-caption" in block.split("rs-chart", 1)[0]
            # PDF: the caption paragraph is present (wrapped lines -> check both ends of the sentence).
            pdf = tmp_path / f"{d.name}.pdf"
            PdfReportRenderer.render(doc, output_path=pdf)
            raw = pdf.read_bytes().decode("latin-1")
            assert "The performance curves below reflect the effective traction" in raw
            assert "emergency braking is unscaled \\(100%\\)." in raw
    finally:
        rl_config.pageCompression = saved


def test_emergency_braking_not_scaled(pf80, pf95, hsr_tt):
    """Neither chart has a braking element to scale; the caption states emergency braking stays at
    100 %, and the reported emergency deceleration is the rated value whatever the PF."""
    rated_emergency = hsr_tt.emergency_deceleration_ms2
    for runs, pct in ((pf80, 80), (pf95, 95)):
        for d in DIRECTIONS:
            doc = runs[d][1]
            for key in ("fig_tractive_effort", "fig_davis_resistance"):
                fig = doc.figures_data[key]
                assert fig.layout.meta["braking"] == BRAKING_NOT_PLOTTED
                labels = [str(t.name) for t in fig.data] + [str(a.text) for a in fig.layout.annotations]
                assert not any("brak" in s.lower() or "emergency" in s.lower() for s in labels), labels
            assert doc.rolling_stock_curves_caption.endswith("emergency braking is unscaled (100%).")
            assert f"Factor of {pct}%" in doc.rolling_stock_curves_caption
            assert doc.rolling_stock.emergency_braking_deceleration_ms2 == pytest.approx(round(rated_emergency, 2))
