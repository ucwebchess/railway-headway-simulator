"""v1.15.6: Section 10 TRACK_BLOCK filter, stairway normal-headway shift with TVS background,
and the "Hide Speed Profile Outside Station Limits" visual mask (FORWARD and REVERSE)."""
from __future__ import annotations

import warnings

import pytest

from headway.infrastructure.direction import RunningDirection
from headway.reporting.chart_overlays import TVS_FILL
from headway.reporting.report_models import ReportSectionId
from headway.ui.simulation_runner import SimulationRunner
from tests.corrected_variants import _load, load_corrected_variant

FWD, REV = RunningDirection.FORWARD, RunningDirection.REVERSE
DIRS = pytest.mark.parametrize("direction", [FWD, REV], ids=lambda d: d.name)

_CACHE: dict = {}


def run(example, direction, **kwargs):
    key = (example, direction, tuple(sorted(kwargs.items())))
    if key not in _CACHE:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                proj = load_corrected_variant(example)[0]
            except KeyError:  # e.g. 03_station_platform is only available via _load
                proj = _load(example)[0]
            _CACHE[key] = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction, **kwargs)
    return _CACHE[key]


def _rid(value) -> str:
    return str(value).replace("★", "").strip()


# --- Task 1: Section 10 lists TRACK_BLOCK rows only ------------------------------------------

@DIRS
def test_04_section10_has_track_blocks_only(direction):
    pkg, doc = run("04_tunnel_tvs", direction)
    assert {iv.resource_id for iv in pkg.metadata["blocking_intervals"]} >= {"TVS_01", "TVS_02"}
    df = doc.sections[ReportSectionId.DETAILED_RESOURCE_TIMING].tables[0].raw_dataframe
    ids = [_rid(r) for r in df["Resource ID"]]
    assert sorted(ids) == ["BLK_T01", "BLK_T02"]
    assert not any(r.startswith("TVS_") for r in ids)
    assert set(df["Category"]) == {"TRACK_BLOCK"}


# --- Task 2: stairway, normal-headway shift, TVS as unlabeled background ---------------------

@pytest.mark.parametrize(
    "direction, normal_s, bottleneck",
    [(FWD, 121.0, "BLK_T01"), (REV, 118.0, "BLK_T02")],
    ids=["FORWARD", "REVERSE"],
)
def test_04_stairway_shifted_by_normal_headway_with_tvs_background(direction, normal_s, bottleneck):
    pkg, doc = run("04_tunnel_tvs", direction)
    metrics = pkg.metadata["technical_headway_metrics"]
    assert metrics["effective_dispatch_headway_s"] == pytest.approx(140.0)  # Pass 2 dispatch unchanged
    assert metrics["normal_headway_s"] == pytest.approx(normal_s)
    fig = doc.figures_data["fig_blocking_stairway"]

    # Legend: exactly the two trains, follower shifted by the normal headway; no TVS entry.
    assert [t.name for t in fig.data] == [
        "Leader Train (SRV_TNL_01)",
        f"Follower Train (SRV_TNL_01) [Shifted +{normal_s:.1f}s]",
    ]
    assert not any("TVS" in (t.name or "") for t in fig.data)

    # Stairs: TRACK_BLOCK only; follower bars = leader bars + normal headway; the controlling
    # block's follower start touches the leader's release (bottlenecks touch).
    leader, follower = fig.data[0], fig.data[1]
    assert [cd[0] for cd in leader.customdata] == [cd[0] for cd in follower.customdata]
    assert set(cd[0] for cd in leader.customdata) == {"BLK_T01", "BLK_T02"}
    for lb, fb in zip(leader.base, follower.base):
        assert fb == pytest.approx(lb + normal_s)
    ctrl = [i for i, cd in enumerate(leader.customdata) if cd[9] == "CONTROLLING BOTTLENECK"]
    assert [leader.customdata[i][0] for i in ctrl] == [bottleneck]
    (i,) = ctrl
    assert follower.base[i] == pytest.approx(leader.base[i] + leader.y[i])

    # Annotation: normal H and normal bottleneck.
    (ann,) = [a.text for a in fig.layout.annotations if "Technical Minimum Headway" in (a.text or "")]
    assert f"H = {normal_s:.1f} s" in ann and bottleneck in ann and "TVS" not in ann

    # TVS background: faint rectangles below the traces, leader + follower (shifted) per TVS.
    rects = [s for s in fig.layout.shapes if s.type == "rect" and s.fillcolor == TVS_FILL]
    tvs = {iv.resource_id: iv for iv in pkg.metadata["blocking_intervals"]
           if iv.resource_category.value == "TVS" and iv.train_id != "TRN_FOLLOWER"}
    assert len(rects) == 2 * len(tvs) == 4
    assert all(s.layer == "below" and s.line.width == 0 for s in rects)
    expected = sorted(
        (round(iv.start_time_s + off, 2), round(iv.end_time_s + off, 2))
        for iv in tvs.values() for off in (0.0, normal_s)
    )
    assert sorted((s.y0, s.y1) for s in rects) == expected
    # The follower's TVS occupation visibly overlaps the leader's (TVS needs 140 s > normal H).
    for iv in tvs.values():
        assert iv.end_time_s > iv.start_time_s + normal_s


# --- Task 3: Hide Speed Profile Outside Station Limits (visual mask) -------------------------

def _speed_fig(example, direction, flag):
    pkg, doc = run(example, direction, hide_profile_outside_stations=flag)
    assert pkg.metadata["hide_profile_outside_stations"] is flag
    return pkg, doc.figures_data["fig_speed_alignment"]


def _envelope(fig):
    (env,) = [t for t in fig.data if t.name == "Permissible Speed Envelope"]
    return env


@DIRS
def test_07_mask_starts_and_ends_at_first_and_last_station_stop(direction):
    pkg_off, off = _speed_fig("07_hsr_140km", direction, False)
    pkg_on, on = _speed_fig("07_hsr_140km", direction, True)
    L = pkg_on.metadata["route_length_m"]
    assert L == pkg_off.metadata["route_length_m"] == pytest.approx(140000.0)

    # Unchanged: x data (axis), autorange/range, envelope, all other traces, station shapes.
    assert list(on.data[0].x) == list(off.data[0].x)
    assert on.layout.xaxis.range == off.layout.xaxis.range
    assert on.layout.xaxis.autorange == off.layout.xaxis.autorange == ("reversed" if direction == REV else None)
    assert _envelope(on).to_plotly_json() == _envelope(off).to_plotly_json()
    assert [t.to_plotly_json() for t in on.data[1:]] == [t.to_plotly_json() for t in off.data[1:]]
    assert on.layout.shapes == off.layout.shapes
    assert all(y is not None for y in off.data[0].y)

    # Masked: visible curve runs from the first to the last station stop, at 0 km/h at both ends.
    stops = sorted((s for s in pkg_on.metadata["station_stops"] if s.train_id == "TRN_LEADER"),
                   key=lambda s: s.arrival_time_s)
    assert len(stops) == 5
    to_chart = (lambda m: (L - m) / 1000.0) if direction == REV else (lambda m: m / 1000.0)
    first_km, last_km = to_chart(stops[0].front_stopping_position_m), to_chart(stops[-1].front_stopping_position_m)
    visible = [(x, y) for x, y in zip(on.data[0].x, on.data[0].y) if y is not None]
    assert visible[0][0] == pytest.approx(first_km, abs=1e-3)
    assert visible[-1][0] == pytest.approx(last_km, abs=1e-3)
    assert visible[0][1] == 0.0 and visible[-1][1] == 0.0
    # Every point between the two standstill positions is kept, every point outside is masked.
    lo, hi = min(visible[0][0], visible[-1][0]), max(visible[0][0], visible[-1][0])
    for x, y_on, y_off in zip(on.data[0].x, on.data[0].y, off.data[0].y):
        if lo <= x <= hi:
            assert y_on == y_off
        else:
            assert y_on is None
    assert 0 < len(visible) < len(on.data[0].x)
    # Points before the first stop (start) and after the last stop were removed.
    assert on.data[0].y[0] is None and off.data[0].y[0] > 0.0


@DIRS
def test_03_single_stop_mask_is_a_silent_noop(direction):
    pkg_off, off = _speed_fig("03_station_platform", direction, False)
    pkg_on, on = _speed_fig("03_station_platform", direction, True)
    assert len([s for s in pkg_on.metadata["station_stops"] if s.train_id == "TRN_LEADER"]) == 1
    assert on.to_plotly_json() == off.to_plotly_json()
    assert [w["code"] for w in pkg_on.metadata["warnings"]] == [w["code"] for w in pkg_off.metadata["warnings"]]


def test_mask_default_is_off():
    pkg, _ = run("03_station_platform", FWD)
    assert pkg.metadata["hide_profile_outside_stations"] is False
