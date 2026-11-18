"""TVS ventilation section occupation and comparison diagrams.

Milestone P13 — Engineering Visualization & Results Architecture (RHS-P13-001 § 19).
Satisfies:
- P13-TVS-001: Train occupation of TVS resources over time.
- P13-TVS-002: Consecutive TVS section representation.
- P13-TVS-003: Shared TVS group exclusivity visualization.
- P13-TVS-004: Waiting trains for TVS entry.
- P13-TVS-005: Signalling-only vs TVS-constrained headway comparison.
- P13-TVS-006: TVS journey-time impact display.
- P13-TVS-007: Reverse direction boundaries correctly displayed.
"""

from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
import plotly.graph_objects as go

from headway.infrastructure.direction import RunningDirection
from headway.reporting.chart_theme import ChartColors, get_plotly_layout


def create_tvs_occupation_figure(
    tvs_events: Sequence[Dict[str, Any]],
    running_direction: RunningDirection = RunningDirection.FORWARD,
    title: str = "Tunnel Ventilation Section (TVS) Exclusivity & Occupations",
) -> go.Figure:
    """P13-TVS-001 to 004: Generate interactive TVS section occupation timeline."""
    fig = go.Figure()

    if not tvs_events:
        layout = get_plotly_layout(
            title=title,
            xaxis_title="Simulation Time (s)",
            yaxis_title="Tunnel Ventilation Section (TVS)",
            running_direction=running_direction,
        )
        fig.update_layout(layout)
        return fig

    # Sort TVS events by physical chainage / entry time / natural key
    def _tvs_sort_key(e: Dict[str, Any]) -> Tuple[float, int, str]:
        t_id = str(e.get("tvs_id", "TVS"))
        chainage = e.get("start_chainage_m")
        if chainage is None:
            chainage = e.get("entry_time_s", e.get("start_time_s", 0.0))
        digits = "".join(ch for ch in t_id if ch.isdigit())
        num = int(digits) if digits else 0
        return (float(chainage), num, t_id)

    sorted_events = sorted(tvs_events, key=_tvs_sort_key)
    if running_direction == RunningDirection.REVERSE:
        sorted_events = list(reversed(sorted_events))

    seen = set()
    tvs_sections = []
    for e in sorted_events:
        tid = e.get("tvs_id", "TVS")
        if tid not in seen:
            seen.add(tid)
            tvs_sections.append(tid)

    for idx, event in enumerate(sorted_events):
        tvs_id = event.get("tvs_id", "TVS")
        train_id = event.get("train_id", "Train")
        entry_s = float(event.get("entry_time_s", event.get("start_time_s", 0.0)))
        exit_s = float(event.get("exit_time_s", event.get("end_time_s", entry_s)))
        release_s = float(event.get("release_time_s", exit_s))
        wait_s = float(event.get("waiting_duration_s", 0.0))

        # 1. Waiting at holding signal before TVS entry (if any)
        if wait_s > 0:
            fig.add_trace(
                go.Bar(
                    name="TVS Queue Wait",
                    x=[wait_s],
                    y=[tvs_id],
                    base=[entry_s - wait_s],
                    orientation="h",
                    marker=dict(color=ChartColors.WARNING_AMBER),
                    hovertemplate=f"Train: {train_id}<br>TVS Holding Wait: {wait_s:.1f} s<extra></extra>",
                    showlegend=False,
                )
            )

        # 2. In-Tunnel Occupancy
        occ_dur = max(0.0, exit_s - entry_s)
        rel_dur = max(0.0, release_s - exit_s)
        has_release = rel_dur > 0

        fig.add_trace(
            go.Bar(
                name="TVS In-Tunnel Physical Occupation",
                x=[occ_dur],
                y=[tvs_id],
                base=[entry_s],
                orientation="h",
                text=[tvs_id] if not has_release else None,
                textposition="outside" if not has_release else None,
                textfont=dict(size=10, color=ChartColors.PRIMARY_NAVY) if not has_release else None,
                cliponaxis=False,
                marker=dict(color=ChartColors.SECONDARY_BLUE),
                hovertemplate=(
                    f"<b>Train: {train_id}</b><br>"
                    f"TVS: {tvs_id}<br>"
                    f"Entry: {entry_s:.1f} s<br>"
                    f"Exit: {exit_s:.1f} s<br>"
                    f"Duration: {occ_dur:.1f} s<extra></extra>"
                ),
                showlegend=(idx == 0),
            )
        )

        # 3. Post-Clearance TVS Release Delay Timer
        if has_release:
            fig.add_trace(
                go.Bar(
                    name="TVS Post-Clearance Release Delay",
                    x=[rel_dur],
                    y=[tvs_id],
                    base=[exit_s],
                    orientation="h",
                    text=[tvs_id],
                    textposition="outside",
                    textfont=dict(size=10, color=ChartColors.PRIMARY_NAVY),
                    cliponaxis=False,
                    marker=dict(color=ChartColors.COMPONENT_RELEASE),
                    hovertemplate=f"TVS Release Timer: {rel_dur:.1f} s<br>Full Release: {release_s:.1f} s<extra></extra>",
                    showlegend=(idx == 0),
                )
            )

    layout = get_plotly_layout(
        title=title,
        xaxis_title="Simulation Time (s)",
        yaxis_title="Tunnel Ventilation Section (TVS)",
        running_direction=running_direction,
        barmode="overlay",
        height=max(450, len(tvs_sections) * 45 + 180),
    )
    fig.update_layout(layout)
    fig.update_yaxes(categoryorder="array", categoryarray=tvs_sections, autorange="reversed")
    return fig


def create_tvs_comparison_figure(
    signalling_headway_s: float,
    tvs_headway_s: float,
    combined_headway_s: float,
    running_direction: RunningDirection = RunningDirection.FORWARD,
    title: str = "Headway Constraint Comparison: Signalling vs TVS Safety Policy",
) -> go.Figure:
    """P13-TVS-005 & 006: Generate comparison bar chart between signalling and TVS constraints."""
    categories = [
        "Signalling Minimum Headway",
        "TVS Single-Train Headway",
        "Combined Operational Headway",
    ]
    values = [signalling_headway_s, tvs_headway_s, combined_headway_s]
    colors = [ChartColors.SECONDARY_BLUE, ChartColors.ACCENT_TEAL, ChartColors.CRITICAL_RED]

    fig = go.Figure(
        data=[
            go.Bar(
                x=categories,
                y=values,
                text=[f"{v:.1f} s" for v in values],
                textposition="outside",
                marker=dict(color=colors),
                hovertemplate="%{x}: %{y:.1f} s<extra></extra>",
            )
        ]
    )

    layout = get_plotly_layout(
        title=title,
        xaxis_title="Safety & Control Subsystem",
        yaxis_title="Minimum Headway (s)",
        running_direction=running_direction,
        showlegend=False,
        height=500,
    )
    fig.update_layout(layout)
    fig.update_yaxes(range=[0, max(values) * 1.25])
    return fig


SAFETY_GAP_FILL = "rgba(46, 125, 50, 0.35)"       # translucent SUCCESS_GREEN
SAFETY_GAP_BAND = "rgba(46, 125, 50, 0.10)"
VIOLATION_BAND = "rgba(198, 40, 40, 0.18)"


def create_tvs_safety_verification_figure(
    safety_row: Optional[Dict[str, Any]],
    running_direction: RunningDirection = RunningDirection.FORWARD,
    leader_label: str = "TRN_LEADER",
    follower_label: str = "TRN_FOLLOWER",
) -> go.Figure:
    """v2.1.0: comparative leader/follower Gantt chart for the governing TVS zone.

    ``safety_row`` is one row of ``tables.tvs_safety_rows`` (the governing zone). Bars:

    - Leader Train (blue): front entry -> rear clearance (solid), then the post-clearance ventilation
      release delay (rear clearance -> rear clearance + Required Delay), i.e. the leader's
      occupation of the zone including the release delay;
    - Follower Train (teal): front entry -> rear clearance (solid);
    - Safety Gap (green, only when the gap is positive): leader exit -> follower entry, labelled
      "Safety Gap: {gap} s (Ventilation Delay: {delay} s)";
    - Violation (red): when the row FAILs (follower entry before leader exit + Required Delay), the
      part of the follower's bar that overlaps the leader's occupation incl. the release delay.

    The gap and the violation are real bar traces (they also appear in the static matplotlib
    export); the shaded vertical bands are layout shapes for the interactive chart.
    """
    fig = go.Figure()
    tvs_id = (safety_row or {}).get("tvs_id", "TVS")
    title = f"TVS Single-Train Safety Verification: Governing Zone {tvs_id}"
    y_lead = f"Leader Train ({leader_label})"
    y_gap = "Safety Gap"
    y_foll = f"Follower Train ({follower_label})"

    if safety_row:
        l_in = float(safety_row["leader_entry_time_s"])
        l_out = float(safety_row["leader_exit_time_s"])
        delay = float(safety_row["required_delay_s"])
        l_rel = l_out + delay
        f_in = float(safety_row["follower_entry_time_s"])
        f_out = safety_row.get("follower_exit_time_s")
        f_out = float(f_out) if f_out is not None else f_in
        gap = float(safety_row["clearance_gap_s"])
        failed = safety_row.get("status") == "FAIL"

        def _bar(name, y, base, dur, color, text=None, opacity=1.0, line_color=None, mpl_color=None):
            fig.add_trace(go.Bar(
                meta={"mpl_color": mpl_color or color},
                name=name, y=[y], x=[round(max(0.0, dur), 3)], base=[round(base, 3)], orientation="h",
                marker=dict(color=color, line=dict(color=line_color or color, width=1)), opacity=opacity,
                text=[text] if text else None, textposition="inside" if text else None,
                insidetextanchor="middle" if text else None,
                hovertemplate=f"<b>{name}</b><br>From %{{base:.1f}} s, duration %{{x:.1f}} s<extra></extra>",
            ))

        _bar(f"Leader Train: {tvs_id} occupation (entry {l_in:.1f} s to exit {l_out:.1f} s)",
             y_lead, l_in, l_out - l_in, ChartColors.LEADER_TRAIN)
        _bar(f"Leader Train: ventilation release delay ({delay:.1f} s, released {l_rel:.1f} s)",
             y_lead, l_out, delay, ChartColors.COMPONENT_SETUP)

        # Traces are added in row order (Leader, Safety Gap, Follower) so the static matplotlib
        # export, which orders categories by first appearance, matches the interactive chart.
        # Red is reserved for a violation; the follower is drawn in teal.
        gap_label = f"Safety Gap: {gap:.1f} s (Ventilation Delay: {delay:.1f} s)"
        if gap > 0:
            _bar(gap_label, y_gap, l_out, gap, SAFETY_GAP_FILL, text=gap_label,
                 line_color=ChartColors.SUCCESS_GREEN, mpl_color=ChartColors.COMPONENT_RUNNING)
            fig.add_vrect(x0=l_out, x1=f_in, fillcolor=SAFETY_GAP_BAND, line_width=0, layer="below")

        _bar(f"Follower Train: {tvs_id} occupation (entry {f_in:.1f} s to exit {f_out:.1f} s)",
             y_foll, f_in, f_out - f_in, ChartColors.ACCENT_TEAL)

        if failed:
            ov_end = max(f_in, min(l_rel, f_out if f_out > f_in else l_rel))
            ov = ov_end - f_in
            _bar(f"TVS VIOLATION: Follower overlaps Leader occupation by {ov:.1f} s",
                 y_foll, f_in, ov, ChartColors.CRITICAL_RED, text=f"VIOLATION {ov:.1f} s",
                 line_color=ChartColors.CONTROLLING_BORDER)
            fig.add_vrect(x0=f_in, x1=ov_end, fillcolor=VIOLATION_BAND, line_width=0, layer="below")

        verdict = dict(
            xref="paper", yref="paper", x=0.0, y=1.0, xanchor="left", yanchor="bottom", showarrow=False,
            text=(f"<b>{'FAIL' if failed else 'PASS'}</b>: follower entry {f_in:.1f} s; leader exit {l_out:.1f} s; "
                  f"{gap_label}"),
            font=dict(size=11, color=ChartColors.CRITICAL_RED if failed else ChartColors.SUCCESS_GREEN),
        )
    else:
        verdict = None

    layout = get_plotly_layout(
        title=title,
        xaxis_title="Simulation Time (s)",
        yaxis_title="Train",
        running_direction=running_direction,
        barmode="overlay",
        height=420,
    )
    fig.update_layout(layout)
    fig.update_layout(meta={"mpl_invert_y": True})
    fig.update_yaxes(categoryorder="array", categoryarray=[y_lead, y_gap, y_foll], autorange="reversed")
    if verdict:
        fig.add_annotation(**verdict)
    return fig
