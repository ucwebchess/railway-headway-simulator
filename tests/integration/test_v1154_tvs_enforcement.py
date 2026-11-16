"""v1.15.4: TVS single-train enforcement in the simulation pipeline.

The v1.15.4 audit showed that ``SimulationRunner._run_multitrain_simulation`` never registered
the infrastructure TVS sections, so the engine's TVS entry gate was inert in every UI/report run,
and that the fixed 500 m TVS lookahead forced the protective ATP clamp (instantaneous speed drop)
for fast approaches. These tests pin the fix:

* TVS sections are registered with the coordinator in Pass 1 and Pass 2.
* A follower dispatched too early is held at the TVS entry until the leader's rear clearance
  plus the TVS release delay (FORWARD and REVERSE).
* TVS_SECTION blocking intervals carry geometry (no ERR_SEC05_GEOMETRY_MISSING) and end at rear
  clearance + release delay, so the Technical Headway now accounts for the TVS.
* A 300 km/h follower held at a TVS brakes smoothly within the physical braking capability.

v1.15.5: the TVS headway is reported separately as the emergency TVS headway. The Technical
Minimum Headway is the normal (block) headway, and the Pass 2 dispatch uses
effective_dispatch_headway_s = max(normal, emergency TVS), so on 04 the TVS drives the dispatch.
"""

from __future__ import annotations

import pytest

import headway.ui.simulation_runner as sr
from headway.data.canonical import ResourceInterval, TrackLink, TVSSection
from headway.infrastructure.direction import RunningDirection
from headway.infrastructure.route import LinkTraversal, Route
from headway.data.canonical import TractionModelType
from headway.rolling_stock.train import RollingStockParameters
from headway.signalling.coordinator import SignallingCoordinator
from headway.signalling.resource_types import ResourceEventType
from headway.simulation.events import CrossingEventType
from headway.simulation.multi_train_engine import MultiTrainSimulator
from headway.simulation.service_instance import ServiceType, TrainGenerator
from tests.corrected_variants import load_corrected_variant

DIRECTIONS = [RunningDirection.FORWARD, RunningDirection.REVERSE]
# Below the normal (block) Technical Headway of 04_tunnel_tvs (121 s FWD / 118 s REV).
FORCED_DISPATCH_S = 100.0
# v1.15.5: normal (block) headway and controlling block of 04_tunnel_tvs; emergency TVS headway.
NORMAL_04 = {RunningDirection.FORWARD: (121.0, "BLK_T01"), RunningDirection.REVERSE: (118.0, "BLK_T02")}
TVS_HEADWAY_04_S = 140.0


def _run_04(monkeypatch, direction, forced_dispatch_s=None, release_delay_s=None, register_tvs=True):
    """Run the production pipeline on 04_tunnel_tvs; capture every _run_multitrain_simulation call.

    ``forced_dispatch_s`` overrides the Pass 2 follower dispatch (Pass 1 has required_hw_s=None).
    ``release_delay_s`` is an in-memory TVS release-delay override (shipped data untouched).
    ``register_tvs=False`` reproduces the pre-v1.15.4 behaviour (control experiment).
    """
    project = load_corrected_variant("04_tunnel_tvs")[0]
    if release_delay_s is not None:
        infra = project.infrastructure
        infra = infra.model_copy(update={
            "tvs_sections": [t.model_copy(update={"release_delay_s": release_delay_s}) for t in infra.tvs_sections]
        })
        project = project.model_copy(update={"infrastructure": infra})

    calls = []
    orig = sr.SimulationRunner._run_multitrain_simulation.__func__

    def spy(cls, *args, **kwargs):
        if forced_dispatch_s is not None and kwargs.get("required_hw_s") is not None:
            kwargs["required_hw_s"] = forced_dispatch_s
        out = orig(cls, *args, **kwargs)
        calls.append((kwargs.get("required_hw_s"), out))
        return out

    monkeypatch.setattr(sr.SimulationRunner, "_run_multitrain_simulation", classmethod(spy))
    if not register_tvs:
        monkeypatch.setattr(sr.SimulationRunner, "_register_tvs_sections", staticmethod(lambda *a, **k: None))
    pkg, _doc = sr.SimulationRunner.run_simulation_pipeline(project, running_direction=direction)
    return project, pkg, calls


def _tvs_times(coord, tvs_id, train_id, event_type):
    return [
        float(e.timestamp_s)
        for e in coord.tvs_controller.event_log
        if e.resource_id == tvs_id and e.train_id == train_id and e.event_type == event_type
    ]


def _cross(samples, attr, x, decreasing):
    """First time ``attr`` (front/rear position) crosses x.

    Pipeline trajectories use the alignment frame: positions increase in FORWARD and decrease
    in REVERSE (v1.15.0.1).
    """
    prev = None
    for s in samples:
        v = float(getattr(s, attr))
        if (v <= x) if decreasing else (v >= x):
            if prev is None:
                return float(s.time_s)
            pv = float(getattr(prev, attr))
            frac = (pv - x) / (pv - v) if decreasing else (x - pv) / (v - pv)
            return float(prev.time_s) + frac * (float(s.time_s) - float(prev.time_s))
        prev = s
    return None


@pytest.mark.parametrize("direction", DIRECTIONS, ids=lambda d: d.value)
def test_tvs_registered_in_both_passes(monkeypatch, direction):
    project, _pkg, calls = _run_04(monkeypatch, direction)
    expected = sorted(t.tvs_id for t in project.infrastructure.tvs_sections)
    assert expected == ["TVS_01", "TVS_02"]
    passes = {("P1" if hw is None else "P2"): out[4] for hw, out in calls}
    assert set(passes) == {"P1", "P2"}
    for name, coord in passes.items():
        assert sorted(coord.tvs_controller.configs) == expected, name
        assert coord.tvs_controller.event_log, f"{name}: TVS gate never engaged"
        for tid in expected:
            assert coord.tvs_controller.configs[tid].release_delay_s == pytest.approx(20.0)
            assert _tvs_times(coord, tid, "TRN_LEADER", ResourceEventType.TVS_FRONT_ENTERED), (name, tid)


@pytest.mark.parametrize("direction", DIRECTIONS, ids=lambda d: d.value)
def test_dispatch_headway_driven_by_tvs(monkeypatch, direction):
    """v1.15.5: the Pass 2 dispatch gap is effective_dispatch_headway_s, driven by the TVS
    (140 s > block headway), while the Technical Minimum Headway and bottleneck stay normal."""
    project, pkg, calls = _run_04(monkeypatch, direction)
    normal_s, block_id = NORMAL_04[direction]
    m = pkg.metadata["technical_headway_metrics"]
    assert m["normal_headway_s"] == pytest.approx(normal_s)
    assert m["emergency_tvs_headway_s"] == pytest.approx(TVS_HEADWAY_04_S)
    assert m["emergency_tvs_headway_s"] > m["normal_headway_s"]
    assert m["effective_dispatch_headway_s"] == pytest.approx(max(m["normal_headway_s"], m["emergency_tvs_headway_s"]))
    assert m["effective_dispatch_headway_s"] == pytest.approx(TVS_HEADWAY_04_S)
    assert pkg.metadata["technical_minimum_headway_s"] == pytest.approx(normal_s)
    assert pkg.metadata["controlling_bottleneck_id"] == block_id

    # Pass 2 follower is dispatched at the TVS-driven effective dispatch headway ...
    (hw, out), = [c for c in calls if c[0] is not None]
    assert hw == pytest.approx(m["effective_dispatch_headway_s"])
    assert float(out[1].samples[0].time_s) == pytest.approx(TVS_HEADWAY_04_S)
    # ... and the v1.15.4 TVS rule still holds in the simulation.
    coord = out[4]
    for tvs in project.infrastructure.tvs_sections:
        (leader_clear,) = _tvs_times(coord, tvs.tvs_id, "TRN_LEADER", ResourceEventType.TVS_REAR_CLEARED)
        (follower_entry,) = _tvs_times(coord, tvs.tvs_id, "TRN_FOLLOWER", ResourceEventType.TVS_FRONT_ENTERED)
        assert follower_entry >= leader_clear + float(tvs.release_delay_s)


@pytest.mark.parametrize("release_delay_s", [None, 60.0], ids=["shipped_20s", "inmemory_60s"])
@pytest.mark.parametrize("direction", DIRECTIONS, ids=lambda d: d.value)
def test_tvs_follower_is_held(monkeypatch, direction, release_delay_s):
    """Follower dispatched FORCED_DISPATCH_S after the leader (below the TVS headway)."""
    project, _pkg, calls = _run_04(monkeypatch, direction, FORCED_DISPATCH_S, release_delay_s)
    (hw, out), = [c for c in calls if c[0] is not None]
    assert hw == FORCED_DISPATCH_S
    coord = out[4]
    for tvs in project.infrastructure.tvs_sections:
        delay = float(tvs.release_delay_s)
        (leader_clear,) = _tvs_times(coord, tvs.tvs_id, "TRN_LEADER", ResourceEventType.TVS_REAR_CLEARED)
        (leader_release,) = _tvs_times(coord, tvs.tvs_id, "TRN_LEADER", ResourceEventType.TVS_RELEASED)
        (follower_auth,) = _tvs_times(coord, tvs.tvs_id, "TRN_FOLLOWER", ResourceEventType.TVS_ENTRY_AUTHORIZED)
        (follower_entry,) = _tvs_times(coord, tvs.tvs_id, "TRN_FOLLOWER", ResourceEventType.TVS_FRONT_ENTERED)
        assert leader_release == pytest.approx(leader_clear + delay, abs=1.0)
        assert follower_auth >= leader_release
        assert follower_entry >= leader_clear + delay, (tvs.tvs_id, follower_entry, leader_clear, delay)

    # Control experiment for the 60 s variant: without TVS registration (pre-v1.15.4 pipeline)
    # the same dispatch violates the single-train rule, so the hold above is the TVS gate's doing.
    if release_delay_s is not None:
        project_c, _pkg_c, calls_c = _run_04(
            monkeypatch, direction, FORCED_DISPATCH_S, release_delay_s, register_tvs=False
        )
        (_hw_c, out_c), = [c for c in calls_c if c[0] is not None]
        assert out_c[4].tvs_controller.configs == {}
        leader_c, follower_c = out_c[0].samples, out_c[1].samples
        decreasing = direction == RunningDirection.REVERSE
        link_start, cum = {}, 0.0
        for lnk in project_c.infrastructure.track_links:
            link_start[lnk.link_id] = cum
            cum += float(lnk.length_m)
        violated = False
        for tvs in project_c.infrastructure.tvs_sections:
            pts = [link_start[iv.link_id] + o for iv in tvs.link_intervals for o in (iv.start_offset_m, iv.end_offset_m)]
            entry_x = max(pts) if decreasing else min(pts)
            exit_x = min(pts) if decreasing else max(pts)
            leader_clear = _cross(leader_c, "rear_distance_m", exit_x, decreasing)
            follower_entry = _cross(follower_c, "front_distance_m", entry_x, decreasing)
            assert leader_clear is not None and follower_entry is not None
            if follower_entry < leader_clear + release_delay_s:
                violated = True
        assert violated, "control run without TVS registration should violate the 60 s TVS rule"


@pytest.mark.parametrize("direction", DIRECTIONS, ids=lambda d: d.value)
def test_tvs_blocking_intervals_have_geometry_and_release_delay(monkeypatch, direction):
    """Task 2: TVS_SECTION intervals get alignment/route spans (min/max over link intervals) and
    end at rear clearance + RELEASE_DELAY_S; the pipeline no longer raises ERR_SEC05."""
    _project, pkg, _calls = _run_04(monkeypatch, direction)
    tvs_ivs = {iv.resource_id: iv for iv in pkg.blocking_intervals if iv.resource_id.startswith("TVS_")}
    assert sorted(tvs_ivs) == ["TVS_01", "TVS_02"]
    assert (tvs_ivs["TVS_01"].alignment_start_m, tvs_ivs["TVS_01"].alignment_end_m) == (200.0, 2400.0)
    assert (tvs_ivs["TVS_02"].alignment_start_m, tvs_ivs["TVS_02"].alignment_end_m) == (2600.0, 4800.0)
    for iv in tvs_ivs.values():
        assert iv.physical_start_offset_m is not None and iv.physical_end_offset_m is not None
        assert iv.end_time_s == pytest.approx(iv.rear_clearance_time_s + 20.0)
        assert iv.decomposition.release_time_s == pytest.approx(20.0)
        assert iv.decomposition.setup_time_s == 0.0
    assert pkg.metadata["signalling_timing"]["tvs_release_delay_s"] == {"TVS_01": 20.0, "TVS_02": 20.0}


# ---------------------------------------------------------------------------------------------
# High-speed braking (Task 3)
# ---------------------------------------------------------------------------------------------
V_LINE_KMH = 300.0
EMERGENCY_DECEL = 1.2
SERVICE_DECEL = 0.8
HS_RELEASE_DELAY_S = 60.0  # long enough that the follower must come to a standstill


def _hs_params() -> RollingStockParameters:
    return RollingStockParameters(
        train_type_id="TT_HS",
        description="High-speed test train",
        length_m=200.0,
        mass_empty_kg=400_000.0,
        mass_loaded_kg=450_000.0,
        rotating_mass_factor=0.05,
        max_speed_ms=V_LINE_KMH / 3.6,
        max_acceleration_ms2=1.0,
        max_service_deceleration_ms2=SERVICE_DECEL,
        emergency_deceleration_ms2=EMERGENCY_DECEL,
        traction_model_type=TractionModelType.SIMPLIFIED_POWER_FORCE,
        davis_a_n=2000.0,
        davis_b_ns_m=40.0,
        davis_c_ns2_m2=4.0,
        power_w=20_000_000.0,
        max_tractive_effort_n=400_000.0,
        adhesion_coefficient=0.25,
        adhesive_mass_fraction=0.50,
    )


def _run_high_speed(dt_s: float):
    """20 km approach | 3 km TVS (release 60 s) | 5 km exit, no blocks; trains 20 s apart."""
    v_ms = V_LINE_KMH / 3.6
    spans = [("L_APP", 20_000.0), ("L_TUN", 3_000.0), ("L_EXIT", 5_000.0)]
    traversals, cum = [], 0.0
    for i, (lid, length) in enumerate(spans):
        link = TrackLink(link_id=lid, track_id="TRK_HS", start_node_id=f"N{i}", end_node_id=f"N{i + 1}",
                         length_m=length, max_speed_ms=v_ms)
        traversals.append(LinkTraversal(link=link, direction=RunningDirection.FORWARD, sequence_index=i,
                                        start_distance_m=cum, end_distance_m=cum + length))
        cum += length
    route = Route(route_id="RT_HS", traversals=traversals)
    coord = SignallingCoordinator()
    coord.tvs_controller.register_tvs_section(TVSSection(
        tvs_id="TVS_HS", tunnel_id="TUN_HS", track_id="TRK_HS",
        link_intervals=[ResourceInterval(link_id="L_TUN", start_offset_m=0.0, end_offset_m=3_000.0)],
        release_delay_s=HS_RELEASE_DELAY_S,
    ))
    st = ServiceType("SVC_HS", "TT_HS", _hs_params(), route)
    leader = TrainGenerator.create_instance(st, "LEADER", requested_departure_s=0.0)
    follower = TrainGenerator.create_instance(st, "FOLLOWER", requested_departure_s=20.0)
    sim = MultiTrainSimulator(coordinator=coord, dt_s=dt_s, storage_interval_s=dt_s)
    sim.register_trains([leader, follower])
    sim.run_simulation(max_duration_s=1500.0)
    return coord, leader, follower


@pytest.mark.parametrize("dt_s", [1.0, 0.2], ids=["dt1.0", "dt0.2"])
def test_tvs_high_speed_braking(dt_s):
    coord, leader, follower = _run_high_speed(dt_s)
    tvs_entry_m, holding_m = 20_000.0, 19_980.0
    samples = follower.trajectory_samples

    # The follower approaches at high speed (> 250 km/h) and is held at the holding point.
    braking_distance_m = (V_LINE_KMH / 3.6) ** 2 / (2.0 * SERVICE_DECEL)
    approach = [s for s in samples if tvs_entry_m - braking_distance_m - 1_000.0 <= s.front_distance_m < holding_m]
    assert max(s.speed_ms for s in approach) * 3.6 > 250.0
    held = [s for s in samples if s.speed_ms == 0.0 and holding_m - 2.0 <= s.front_distance_m <= holding_m]
    assert held, "follower was not held at the TVS holding point"

    # Single-train rule.
    (l_clear,) = _tvs_times(coord, "TVS_HS", "LEADER", ResourceEventType.TVS_REAR_CLEARED)
    (f_entry,) = _tvs_times(coord, "TVS_HS", "FOLLOWER", ResourceEventType.TVS_FRONT_ENTERED)
    assert f_entry >= l_clear + HS_RELEASE_DELAY_S

    # No instantaneous speed drop on the TVS approach (everything before the TVS entry):
    # deceleration between consecutive samples stays within the emergency braking capability
    # (in fact within service braking + numerical tolerance), and no protective ATP clamp fires.
    pre_tvs = [s for s in samples if float(s.front_distance_m) < tvs_entry_m]
    max_dec = 0.0
    for a, b in zip(pre_tvs, pre_tvs[1:]):
        dt = float(b.time_s) - float(a.time_s)
        if dt > 0:
            max_dec = max(max_dec, (float(a.speed_ms) - float(b.speed_ms)) / dt)
    assert max_dec <= EMERGENCY_DECEL + 1e-6, max_dec
    assert max_dec <= SERVICE_DECEL * 1.05, max_dec
    tvs_clamps = [e for e in follower.events
                  if e.event_type == CrossingEventType.WARNING_OVERSPEED_ARRIVAL and "cause=TVS" in (e.description or "")]
    assert tvs_clamps == []
