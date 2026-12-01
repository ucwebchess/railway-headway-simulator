"""Blocking-time stairway diagrams and seven-component stacked charts.

Milestone P13 — Engineering Visualization & Results Architecture (RHS-P13-001 § 11 & § 12).
Satisfies:
- P13-BTS-001: Leader and shifted follower blocking stairway diagram.
- P13-BTS-002 & 006: Resources ordered along route in actual direction of travel.
- P13-BTS-003: Highlight controlling conflict.
- P13-BTS-004: Required temporal shift annotation.
- P13-BTS-007: Consumes P08 blocking intervals without recalculation.
- P13-BTC-001 to 005: Seven-component stacked bar chart with reconciliation note.
"""

from typing import Any, Dict, List, Optional, Sequence, Union
import pandas as pd
import plotly.graph_objects as go

from headway.analysis.blocking_time import ResourceBlockingInterval, ResourceCategory
from headway.analysis.headway_results import HeadwayResult, ResourceConflict
from headway.infrastructure.direction import RunningDirection
from headway.reporting.chart_theme import (
    COMPONENT_COLOR_MAP,
    ChartColors,
    get_plotly_layout,
)
from headway.reporting.charts_capacity import create_block_sensitivity_figure
from headway.reporting.chart_overlays import TVS_FILL, add_tvs_overlay, add_station_overlay, apply_chart_overlays
from headway.reporting.visualization_adapters import VisualizationAdapter
from headway.simulation.trajectory import TrainTrajectory

# v2.2.1: KPI headway overlay colours (leader solid blue, ideal follower dashed red).
KPI_LEADER_COLOR = "#1F77B4"
KPI_IDEAL_FOLLOWER_COLOR = "#D62728"


def _trajectory_route_xy(
    traj: Optional[TrainTrajectory], route_length_m: Optional[float] = None
) -> Optional[tuple]:
    """v2.2.0: (x km, y s) of the train front for every trajectory sample, in the stairway frame.

    The stairway x axis is the route-relative distance from the run origin. FORWARD trajectories
    are already in that frame; REVERSE trajectories are exported on the forward axis (front
    decreasing), so they are converted with ``s_run = L - front``. Returns ``None`` when there is
    no trajectory or it has no samples (the overlay is then skipped). Simulation data is not changed.
    """
    samples = getattr(traj, "samples", None) if traj is not None else None
    if not samples:
        return None
    fronts = [float(smp.front_distance_m) for smp in samples]
    decreasing = len(fronts) >= 2 and fronts[-1] < fronts[0] - 1e-6
    if decreasing:
        total = float(route_length_m) if route_length_m else max(fronts)
        fronts = [total - f for f in fronts]
    xs = [round(f / 1000.0, 4) for f in fronts]
    ys = [round(float(smp.time_s), 3) for smp in samples]
    return xs, ys


def create_blocking_stairway_figure(
    headway_result: HeadwayResult,
    title: str = "Blocking-Time Stairway Diagram & Critical Conflict",
    blocking_intervals: Optional[Sequence[ResourceBlockingInterval]] = None,
    leader_label_id: Optional[str] = None,
    follower_label_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    leader_traj: Optional[TrainTrajectory] = None,
    follower_traj: Optional[TrainTrajectory] = None,
    show_kpi_headway_trajectories: bool = False,
    normal_headway_s: Optional[float] = None,
    kpi_leader_traj: Optional[TrainTrajectory] = None,
) -> go.Figure:
    """P13-BTS-001 to 007 & Task 1: Generate UIC 406 continuous blocking stairway along physical distance (km) with inverted time axis.

    v2.2.0: optional time-space trajectory overlay (OpenTrack style). When ``leader_traj`` and/or
    ``follower_traj`` are given, their train-front positions are drawn as lines on top of the
    stairs ("Leader Train (Trajectory)" dark blue, "Follower Train (Trajectory)" dark red), one
    point per trajectory sample, at the simulated times. With both ``None`` (default) the figure
    is unchanged.

    v2.2.1: optional KPI headway overlay. When ``show_kpi_headway_trajectories`` is set, exactly two
    lines are added last (on top of everything, including the TVS/station overlays): the leader
    front ("Leader Train (Trajectory)", solid #1F77B4) and a phantom ideal follower, the leader's
    path shifted by ``normal_headway_s`` (Technical Minimum Headway), ("Ideal Follower (Shifted by
    H_min)", dashed #D62728). The actual follower is not drawn by this overlay. Without
    ``normal_headway_s`` the normal headway of ``headway_result`` (the same KPI value) is used;
    without leader samples the overlay is skipped.

    DEF-17 / v1.10.2: Trace legend labels must reflect the actual service pattern or train
    identity. Labels resolve in the order: explicit label argument -> headway result service
    identifiers -> TRN_LEADER / TRN_FOLLOWER defaults. No hardcoded phantom labels.
    """
    fig = go.Figure()

    running_dir = headway_result.running_direction
    # v1.15.5: headway_result is the normal (block/route/platform) solution, so its own intervals
    # exclude the TVS sections; without explicit intervals, use the package's full set
    # (metadata["blocking_intervals"], incl. TVS) so the stairway keeps showing the TVS constraint.
    meta_intervals = (metadata or {}).get("blocking_intervals")
    intervals = (
        blocking_intervals
        if blocking_intervals is not None
        else (meta_intervals if meta_intervals is not None else (headway_result.blocking_intervals or []))
    )
    # v1.15.6: the follower is shifted by the normal headway (headway_result: blocks, routes,
    # platforms), so the block stairs touch at the controlling block. The stairs show TRACK_BLOCK
    # intervals only; the TVS_SECTION intervals of both trains are drawn as faint, unlabeled
    # background rectangles (no legend entry). The Pass 2 dispatch itself still uses
    # effective_dispatch_headway_s (simulation_runner); this is a visual shift only.
    shift_s = headway_result.headway_s

    controlling_res_ids = {
        c.leader_resource_id
        for c in (headway_result.controlling_conflicts or [])
        if getattr(getattr(getattr(c, "leader_usage", None), "resource_category", None), "value", None) != "TVS"
    }

    tvs_background = [bi for bi in intervals if getattr(bi, "resource_category", None) == ResourceCategory.TVS_SECTION]
    intervals = [bi for bi in intervals if getattr(bi, "resource_category", None) == ResourceCategory.TRACK_BLOCK]

    # Distinct leader intervals in route order
    seen = set()
    leader_intervals = []
    for bi in intervals:
        if getattr(bi, "train_id", None) == "TRN_FOLLOWER":
            continue
        if bi.resource_id not in seen:
            seen.add(bi.resource_id)
            leader_intervals.append(bi)

    if not leader_intervals:
        leader_intervals = list(intervals)

    # Ensure leader intervals are sorted in chronological order of occupation
    leader_intervals.sort(key=lambda b: (b.start_time_s, b.resource_id))

    # Build continuous distance array in km
    x_starts_km = []
    widths_km = []
    durations_s = []
    leader_starts_s = []
    follower_starts_s = []

    leader_colors = []
    leader_line_colors = []
    leader_line_widths = []

    follower_colors = []
    follower_line_colors = []
    follower_line_widths = []

    leader_customdata = []
    follower_customdata = []

    cum_dist_km = 0.0

    for idx, bi in enumerate(leader_intervals):
        if bi.physical_start_offset_m is not None and bi.physical_end_offset_m is not None:
            s_m = float(bi.physical_start_offset_m)
            e_m = float(bi.physical_end_offset_m)
            start_km = round(min(s_m, e_m) / 1000.0, 3)
            end_km = round(max(s_m, e_m) / 1000.0, 3)
            w_km = max(0.05, round(end_km - start_km, 3))
        else:
            start_km = round(cum_dist_km, 3)
            w_km = 1.0
            end_km = start_km + w_km
            cum_dist_km += w_km

        dur = round(bi.duration_s, 2)
        start_t = round(bi.start_time_s, 2)
        end_t = round(bi.end_time_s, 2)
        shifted_start_t = round(start_t + shift_s, 2)
        shifted_end_t = round(shifted_start_t + dur, 2)

        is_controlling = bi.resource_id in controlling_res_ids

        d = bi.decomposition
        setup = d.setup_time_s if d else 0.0
        appr = d.approach_time_s if d else 0.0
        rel = d.release_time_s if d else 0.0

        x_starts_km.append(start_km)
        widths_km.append(w_km)
        durations_s.append(dur)
        leader_starts_s.append(start_t)
        follower_starts_s.append(shifted_start_t)

        # Leader styling
        if is_controlling:
            leader_colors.append(ChartColors.CONTROLLING_BORDER)
            leader_line_colors.append(ChartColors.PRIMARY_NAVY)
            leader_line_widths.append(2.0)
        else:
            leader_colors.append(ChartColors.LEADER_TRAIN)
            leader_line_colors.append(ChartColors.PRIMARY_NAVY)
            leader_line_widths.append(0.75)

        # Follower styling
        if is_controlling:
            follower_colors.append(ChartColors.CRITICAL_RED)
            follower_line_colors.append(ChartColors.CRITICAL_RED)
            follower_line_widths.append(2.0)
        else:
            follower_colors.append(ChartColors.FOLLOWER_TRAIN)
            follower_line_colors.append(ChartColors.FOLLOWER_TRAIN)
            follower_line_widths.append(0.75)

        leader_customdata.append([
            bi.resource_id,
            start_km,
            end_km,
            start_t,
            end_t,
            dur,
            round(setup, 1),
            round(appr, 1),
            round(rel, 1),
            "CONTROLLING BOTTLENECK" if is_controlling else "Normal",
        ])

        follower_customdata.append([
            bi.resource_id,
            start_km,
            end_km,
            shifted_start_t,
            shifted_end_t,
            dur,
            round(setup, 1),
            round(appr, 1),
            round(rel, 1),
            "CONTROLLING BOTTLENECK" if is_controlling else "Normal",
        ])

    leader_id = (
        leader_label_id
        or getattr(headway_result, "leader_service_id", None)
        or "TRN_LEADER"
    )
    follower_id = (
        follower_label_id
        or getattr(headway_result, "follower_service_id", None)
        or "TRN_FOLLOWER"
    )

    # 1. Leader Train blocking stairway trace
    fig.add_trace(
        go.Bar(
            name=f"Leader Train ({leader_id})",
            x=x_starts_km,
            width=widths_km,
            y=durations_s,
            base=leader_starts_s,
            offset=0,
            opacity=0.65,
            marker=dict(
                color=leader_colors,
                line=dict(color=leader_line_colors, width=leader_line_widths),
            ),
            customdata=leader_customdata,
            hovertemplate=(
                f"<b>Leader Train ({leader_id})</b><br>"
                "Resource: %{customdata[0]} (%{customdata[9]})<br>"
                "Chainage: %{customdata[1]:.3f} km – %{customdata[2]:.3f} km<br>"
                "Start: %{customdata[3]:.1f} s<br>"
                "End: %{customdata[4]:.1f} s<br>"
                "Duration: %{customdata[5]:.1f} s<br>"
                "Setup: %{customdata[6]:.1f} s | Approach: %{customdata[7]:.1f} s | Release: %{customdata[8]:.1f} s<extra></extra>"
            ),
        )
    )

    # 2. Shifted Follower Train blocking stairway trace
    fig.add_trace(
        go.Bar(
            name=f"Follower Train ({follower_id}) [Shifted +{shift_s:.1f}s]",
            x=x_starts_km,
            width=widths_km,
            y=durations_s,
            base=follower_starts_s,
            offset=0,
            opacity=0.55,
            marker=dict(
                color=follower_colors,
                line=dict(color=follower_line_colors, width=follower_line_widths),
            ),
            customdata=follower_customdata,
            hovertemplate=(
                f"<b>Follower Train ({follower_id}) [Shifted +{shift_s:.1f}s]</b><br>"
                "Resource: %{customdata[0]} (%{customdata[9]})<br>"
                "Chainage: %{customdata[1]:.3f} km – %{customdata[2]:.3f} km<br>"
                "Start: %{customdata[3]:.1f} s<br>"
                "End: %{customdata[4]:.1f} s<br>"
                "Duration: %{customdata[5]:.1f} s<br>"
                "Setup: %{customdata[6]:.1f} s | Approach: %{customdata[7]:.1f} s | Release: %{customdata[8]:.1f} s<extra></extra>"
            ),
        )
    )

    # v1.15.6: TVS occupation of the leader and of the (visually shifted) follower as faint,
    # unlabeled background rectangles behind the stairs (layout shapes: no trace, no legend).
    seen_tvs = set()
    for bi in sorted(tvs_background, key=lambda b: (b.start_time_s, b.resource_id)):
        if getattr(bi, "train_id", None) == "TRN_FOLLOWER" or bi.resource_id in seen_tvs:
            continue
        if bi.physical_start_offset_m is None or bi.physical_end_offset_m is None:
            continue
        seen_tvs.add(bi.resource_id)
        x0 = round(min(float(bi.physical_start_offset_m), float(bi.physical_end_offset_m)) / 1000.0, 3)
        x1 = round(max(float(bi.physical_start_offset_m), float(bi.physical_end_offset_m)) / 1000.0, 3)
        for offset in (0.0, shift_s):
            fig.add_shape(
                type="rect",
                xref="x",
                yref="y",
                x0=x0,
                x1=x1,
                y0=round(bi.start_time_s + offset, 2),
                y1=round(bi.end_time_s + offset, 2),
                fillcolor=TVS_FILL,
                line=dict(width=0),
                layer="below",
            )

    # v2.2.0: optional trajectory overlay, drawn after (on top of) the stairway bars.
    route_len_m = (metadata or {}).get("route_length_m")
    for traj, name, color in (
        (leader_traj, "Leader Train (Trajectory)", ChartColors.PRIMARY_NAVY),
        (follower_traj, "Follower Train (Trajectory)", ChartColors.CONTROLLING_BORDER),
    ):
        xy = _trajectory_route_xy(traj, route_len_m)
        if xy is None:
            continue
        fig.add_trace(
            go.Scatter(
                name=name,
                x=xy[0],
                y=xy[1],
                mode="lines",
                line=dict(color=color, width=2.0, dash="solid"),
                meta={"mpl_color": color},
                hovertemplate=f"<b>{name}</b><br>Front: %{{x:.3f}} km<br>Time: %{{y:.1f}} s<extra></extra>",
            )
        )

    # Annotate critical headway shift
    bn_desc = headway_result.controlling_bottleneck_description
    hw_annotation = (
        f"<b>Technical Minimum Headway: H = {shift_s:.1f} s</b><br>"
        f"Governing Bottleneck: {bn_desc}"
    )

    layout = get_plotly_layout(
        title=title,
        xaxis_title="Route Distance (km)",
        yaxis_title="Time [s]",
        running_direction=running_dir,
        barmode="overlay",
        height=550,
    )
    fig.update_layout(layout)
    fig.update_yaxes(autorange="reversed")
    if running_dir == RunningDirection.REVERSE:
        fig.update_xaxes(autorange="reversed")

    # v1.14.5 Task 4: horizontally centred at the top of the plot area (y=0.98, top-anchored, so it
    # stays inside the plot area below the title and the direction banner).
    fig.add_annotation(
        text=hw_annotation,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.98,
        xanchor="center",
        yanchor="top",
        showarrow=False,
        bgcolor="rgba(255, 255, 255, 0.9)",
        bordercolor=ChartColors.CRITICAL_RED,
        borderwidth=1.5,
        borderpad=6,
        font=dict(size=12, color=ChartColors.PRIMARY_NAVY),
    )

    fig = apply_chart_overlays(fig, metadata, "stairway")

    # v2.2.1: KPI headway overlay, added last so it sits on top of everything else.
    if show_kpi_headway_trajectories:
        kpi_xy = _trajectory_route_xy(kpi_leader_traj, route_len_m)
        if kpi_xy is not None:
            h_min = float(normal_headway_s) if normal_headway_s is not None else float(shift_s)
            kpi_x, leader_y = kpi_xy
            ideal_y = [y + h_min for y in leader_y]
            for name, ys, color, dash in (
                ("Leader Train (Trajectory)", leader_y, KPI_LEADER_COLOR, "solid"),
                ("Ideal Follower (Shifted by H_min)", ideal_y, KPI_IDEAL_FOLLOWER_COLOR, "dash"),
            ):
                fig.add_trace(
                    go.Scatter(
                        name=name,
                        x=kpi_x,
                        y=ys,
                        mode="lines",
                        line=dict(color=color, width=2.0, dash=dash),
                        meta={"mpl_color": color, "mpl_linestyle": "--" if dash == "dash" else "-"},
                        hovertemplate=f"<b>{name}</b><br>Front: %{{x:.3f}} km<br>Time: %{{y:.1f}} s<extra></extra>",
                    )
                )
    return fig


def create_seven_component_figure(
    intervals: Sequence[ResourceBlockingInterval],
    controlling_resource_ids: Optional[Sequence[str]] = None,
    running_direction: RunningDirection = RunningDirection.FORWARD,
    title: str = "Seven-Component Blocking Time Decomposition",
) -> go.Figure:
    """P13-BTC-001 to 005: Stacked bar chart showing the seven additive components per resource."""
    df = VisualizationAdapter.adapt_blocking_intervals(intervals, running_direction=running_direction)

    fig = go.Figure()

    if df.empty:
        layout = get_plotly_layout(
            title=title,
            xaxis_title="Signalling Block Resource",
            yaxis_title="Blocking Time [s]",
            running_direction=running_direction,
        )
        fig.update_layout(layout)
        return fig

    ctrl_set = set(controlling_resource_ids or [])

    component_specs = [
        ("Setup (t1)", "setup_time_s", COMPONENT_COLOR_MAP["SETUP"]),
        ("Approach (t2)", "approach_time_s", COMPONENT_COLOR_MAP["APPROACH"]),
        ("Running (t3)", "running_time_s", COMPONENT_COLOR_MAP["RUNNING"]),
        ("Dwell (t4)", "dwell_time_s", COMPONENT_COLOR_MAP["DWELL"]),
        ("Clearance (t5)", "geometric_clearance_time_s", COMPONENT_COLOR_MAP["GEOMETRIC_CLEARANCE"]),
        ("Residual Rear (t6)", "residual_rear_time_s", COMPONENT_COLOR_MAP["RESIDUAL_REAR"]),
        ("Release (t7)", "release_time_s", COMPONENT_COLOR_MAP["RELEASE"]),
    ]

    for comp_label, col_name, color in component_specs:
        fig.add_trace(
            go.Bar(
                name=comp_label,
                x=df["resource_id"],
                y=df[col_name],
                orientation="v",
                marker=dict(color=color),
                hovertemplate=f"Resource: %{{x}}<br>{comp_label}: %{{y:.2f}} s<extra></extra>",
            )
        )

    # Controlling resources highlighted on x-axis
    x_labels = []
    for rid in df["resource_id"]:
        if rid in ctrl_set:
            x_labels.append(f"★ {rid} (CRITICAL)")
        else:
            x_labels.append(rid)

    layout = get_plotly_layout(
        title=title,
        xaxis_title="Signalling Block Resource",
        yaxis_title="Blocking Time [s]",
        running_direction=running_direction,
        barmode="stack",
        width=max(800, len(df) * 45 + 200),
        height=550,
    )
    fig.update_layout(layout)
    fig.update_xaxes(categoryorder="array", categoryarray=list(df["resource_id"]))
    fig.update_yaxes(categoryarray=list(df["resource_id"]))

    return fig
