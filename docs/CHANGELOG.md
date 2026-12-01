## v1.14.2 — Chart overlays and acceleration CSV

- Four default-off simulation input checkboxes opt into TVS zone bands and station
  markers on speed profiles and blocking stairways (regenerated on run).
- Shared overlays consume route-frame TVS/station metadata without alignment offsets.
- Added in-memory acceleration/deceleration/cruise phase CSV export to Results and
  the HTML report, with signed finite-difference rates, duration-weighted averages,
  consecutive-phase merging, and a two-second minimum duration.
- Default-off chart JSON regression hashes verified against the v1.14.1 starting commit.
- No physics engine or importer changes.

# CHANGELOG
## Railway Headway & Capacity Simulator

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added

### Changed

### Deprecated

### Removed

### Fixed

### Security

---

## [2.2.1] — 2026-12-01

KPI headway trajectory overlay on the blocking-time stairway. Minor release (visual chart enhancement only). It compares the actual trains with the theoretical block capacity, the Technical Minimum Headway shown in the KPI.

### Added
- **Simulation input checkbox** "Show KPI Headway Trajectory Overlay" (`ui/tab_simulation.py`). It is **off by default** and is passed to `SimulationRunner.run_simulation_pipeline(show_kpi_headway_trajectories=...)`, which stores it in `package.metadata["show_kpi_headway_trajectories"]`.
- **`create_blocking_stairway_figure(..., show_kpi_headway_trajectories=False, normal_headway_s=None, kpi_leader_traj=None)`** (`reporting/charts_blocking.py`). When the flag is on, it adds exactly two lines **last**, on top of the bars, the v2.2.0 lines and the TVS/station overlay traces:
  - "Leader Train (Trajectory)": the leader front (km) vs `time_s`, solid #1F77B4.
  - "Ideal Follower (Shifted by H_min)": the leader front (km) vs `time_s + normal_headway_s`, dashed #D62728.
  - The actual follower is not drawn by this overlay.
  - X uses the stairway's route-relative frame (the v2.2.0 helper; REVERSE fronts are converted with `L − front`).
- **Report Section "Relative Blocking-Time Stairway"** and the Results-tab stairway pass the flag, `metadata["technical_headway_metrics"]["normal_headway_s"]` (= the KPI Technical Minimum Headway = `primary_hw.headway_s`) and the leader trajectory.

### Changed
- `export_static` (matplotlib fallback) honours `meta["mpl_linestyle"]` on scatter and line traces, so the ideal follower stays dashed in the static PNG.

### Notes
- The ideal follower uses the **normal** headway, not the effective dispatch headway. On 04_tunnel_tvs FWD it is 121 s, while the actual follower is dispatched at 140 s (TVS).
- If the flag is on but there is no leader trajectory, the overlay is skipped (same behaviour as the v2.2.0 overlay).
- If both the v2.2.0 and v2.2.1 overlays are on, the leader is drawn by each, so the legend shows "Leader Train (Trajectory)" twice (#1B365D and #1F77B4).
- With the flag off, the stairway is unchanged: byte-identical to `tests/fixtures/v1142_chart_hashes.json`.
- No physics engine or simulation data changes.
- Tests: `TestKpiHeadwayOverlayV221`, 7 tests:
  - `test_kpi_headway_overlay` [FWD, REV] and `test_kpi_headway_overlay_off_by_default` [FWD, REV];
  - normal vs dispatch headway with all overlays on (04);
  - the Results tab matching the report;
  - the graceful skip.
  - The UI wiring test also covers the new checkbox.

---

## [2.2.0] — 2026-11-28

Optional train trajectories on the blocking-time stairway. Minor release (visual chart enhancement only). The leader and follower time-space lines can be drawn over the blocking stairs, in the style of OpenTrack.

### Added
- **Simulation input checkbox** "Overlay Train Trajectories on Stairway Chart" (`ui/tab_simulation.py`). It is **off by default** and is passed to `SimulationRunner.run_simulation_pipeline(show_stairway_trajectories=...)`, which stores it in `package.metadata["show_stairway_trajectories"]`.
- **`create_blocking_stairway_figure(..., leader_traj=None, follower_traj=None)`** (`reporting/charts_blocking.py`) takes optional `TrainTrajectory` parameters. When given, it draws them as `go.Scatter` line traces on top of the bars:
  - X = route distance (km), Y = time (s), one point per raw trajectory sample.
  - Names "Leader Train (Trajectory)" (solid dark blue #1B365D) and "Follower Train (Trajectory)" (solid dark red #B71C1C).
  - X uses the stairway's route-relative frame from the run origin; REVERSE fronts are converted with `L − front`. Y is the simulated time, so the follower line already carries its dispatch offset.
- **Report Section "Relative Blocking-Time Stairway"** (`_build_section_blocking_stairway`) and the Results-tab stairway pass `package.trajectories["TRN_LEADER"/"TRN_FOLLOWER"]` when the flag is set.

### Changed
- `export_static` (matplotlib fallback) honours `meta["mpl_color"]` on scatter and line traces, so the static PNG keeps the trajectory colours.

### Notes
- If the flag is on but trajectories are missing or empty, the lines are skipped without error.
- With the flag off, the stairway is unchanged: byte-identical to `tests/fixtures/v1142_chart_hashes.json`.
- No physics engine or simulation data changes.
- Tests: `TestStairwayTrajectoryOverlayV220` (default off, ON in FWD/REV with point count = raw sample count, the Results tab matching the report, and the graceful skip). The UI wiring test now also covers the new checkbox.

---

## [2.1.0] — 2026-11-18

TVS single-train safety verification in Section 13. Minor release (new reporting verification). This release proves, from the simulation's own enforcement records, that the follower train stays outside a TVS zone until the leader has left it and the ventilation release delay has elapsed.

### Added
- **Pass 2 TVS records** (`SimulationRunner._export_tvs_safety_records`): `metadata["tvs_safety_records"]` is a read-only copy of the Pass 2 `TVSController.train_states`, the gate that physically enforces the single-train rule.
  - It holds one record per train and TVS: request, authorisation, front entry, rear clearance, release time and release delay.
- **`tables.tvs_safety_rows`** derives one row per TVS zone traversed, in leader entry order:
  - Leader Exit = the leader's rear clearance.
  - Follower Entry = the follower front's entry.
  - Clearance Gap = Follower Entry − Leader Exit.
  - Status = PASS if Gap ≥ Required Delay (the TVS release delay), FAIL otherwise.
  - A zone without both trains' records raises `ERR_REPORT_TVS_SAFETY_INCOMPLETE`.
- **`tables.create_tvs_safety_table`** builds `TBL_TVS_SAFETY` with the columns TVS ID, Leader Exit Time (s), Follower Entry Time (s), Clearance Gap (s), Required Delay (s) and Status.
- **`charts_tvs.create_tvs_safety_verification_figure`**: a leader/follower Gantt chart for the governing TVS zone (longest leader occupation, entry to release).
  - Leader bar: occupation plus the release delay.
  - Follower bar: occupation.
  - Green "Safety Gap: {gap} s (Ventilation Delay: {delay} s)" bar and band.
  - On FAIL, a red bar and band mark where the follower overlaps the leader's occupation, including the release delay.
- **Section 13** (`_build_section_tvs`) gains:
  - the "Single-Train Safety Invariant Verification" paragraph (a VIOLATION text when any row fails);
  - `TBL_TVS_SAFETY`;
  - the Gantt chart (`fig_tvs_safety_verification`, placed after the tables).
- **Static export** (`StaticFigureExporter._fallback_plotly_to_matplotlib`): opt-in hints `trace.meta["mpl_color"]` and `layout.meta["mpl_invert_y"]`. With them, the PDF image keeps the chart's colours (red = violation only) and row order. Charts without the hints are unchanged.

### Results
- **04_tunnel_tvs FWD:**
  - TVS_01: leader exit 109.0 s, follower entry 167.0 s, gap 58.0 s ≥ 20.0 s, PASS.
  - TVS_02: leader exit 201.0 s, follower entry 249.0 s, gap 48.0 s ≥ 20.0 s, PASS. This is the governing zone.
  - REV mirrors this, with TVS_02 and TVS_01 swapped.
- **06_multilink_blocks:** TVS_01 gap 122.0 s FWD and 120.0 s REV, against a 15.0 s delay: PASS.

### Physics engine changes
- None. `multi_train_engine.py`, the TVS controller and the Pass 2 dispatch are unchanged. The runner only copies the controller state into metadata.

### Tests
- `TestTvsSafetyVerificationV210` in `tests/integration/test_report_integration.py` (7 tests):
  - table, all PASS, values equal to the controller records, narrative, Gantt traces and HTML (FWD and REV);
  - negative test: follower artificially moved to 10 s after the leader's exit, giving FAIL and a red overlap (FWD and REV);
  - `ERR_REPORT_TVS_SAFETY_INCOMPLETE`;
  - supplementary: follower dispatched only 10 s behind through the unmodified engine is still held, so all rows PASS (FWD and REV).

## [1.15.6] — 2026-11-16

Headway visualization and speed-profile mask. Patch release (reporting and charts only).

### Changed
- **Section 10, Detailed Resource Blocking** (`ReportAssembler._build_section_detailed_timing`): lists TRACK_BLOCK intervals only. TVS_SECTION intervals (`TVS_*`) are no longer rows; Section 13 still assesses them.
- **Blocking-time stairway** (`create_blocking_stairway_figure`, report and Results tab):
  - The follower is shifted by the normal headway (`HeadwayResult.headway_s` = `normal_headway_s`), not by `effective_dispatch_headway_s`. The block stairs touch at the controlling block.
  - The legend reads "Leader Train (…)" and "Follower Train (…) [Shifted +{normal_headway_s}s]".
  - The stair traces contain TRACK_BLOCK intervals only.
  - The TVS_SECTION occupations of the leader and the shifted follower are drawn as faint, unlabeled background rectangles: layout shapes, with no trace and no legend entry. The follower's TVS rectangle visibly overlaps the leader's.
  - The annotation keeps the normal H and block bottleneck.

### Added
- **"Hide Speed Profile Outside Station Limits"** checkbox in the Simulation tab, default off:
  - It is passed as `SimulationRunner.run_simulation_pipeline(hide_profile_outside_stations=…)` and stored as `metadata["hide_profile_outside_stations"]`.
  - When it is on, `create_speed_distance_figure` masks the simulated-speed values (`None`) outside the leader's front standstill position at its first and last station stop. These positions are measured in the chart's own x frame, mirrored in REVERSE, so the visible curve starts and ends at 0 km/h.
  - The x axis (data, autorange and range), the permissible speed envelope, the station markers, the TVS bands and `metadata["route_length_m"]` are unchanged.
  - With fewer than 2 station stops nothing is masked. There is no warning and no error.
  - New helper: `charts_speed.station_limits_km`.

### Results
- **04_tunnel_tvs:**
  - Section 10 shows BLK_T01 and BLK_T02 only.
  - The stairway follower is shifted +121.0 s FWD and +118.0 s REV; it was +140.0 s before.
  - Pass 2 dispatch is still 140.0 s.
- **07_hsr_140km with the mask on:**
  - FWD: the visible curve runs from 0.565 to 139.224 km.
  - REV: the visible curve runs from 139.070 to 0.411 km, on the reversed axis.
  - In both directions the axis and envelope run from 0 to 140 km.

### Physics engine changes
- None. `multi_train_engine.py` and the Pass 2 dispatch (`effective_dispatch_headway_s`) are unchanged.

### Tests
- New: `tests/integration/test_v1156_headway_viz_and_mask.py` (9 tests). It covers:
  - the Section 10 TRACK_BLOCK filter;
  - the stairway shift, legend, annotation and TVS background, FWD and REV;
  - the 07 mask, FWD and REV;
  - the 03 single-stop no-op;
  - the default-off flag.
- Updated:
  - `TestTvsHeadwaySeparationV1155`: the stairway legend now expects `+{normal}s`.
  - `test_04_results_tab_stairway_keeps_tvs_intervals` is replaced by `test_04_results_tab_stairway_matches_report`: block stairs only, figure identical to the report.
  - The signalling-parameter test asserts that Section 10 has no TVS rows. TVS timing is still checked on the TVS interval.
  - `test_section5_and_section10_lengths_identical`: Section 5 TVS rows are checked against the TVS interval geometry.
  - The UI wiring test covers the 5th checkbox.
- Regenerated: the 04_tunnel_tvs FWD/REV `fig_blocking_stairway` fixtures (names, structure, sha256) in `v1142_chart_hashes.json` and `v1142_chart_structure.json`.

## [1.15.5] — 2026-11-15

Separate the TVS headway from the normal signalling headway. Patch release (reporting separation). v1.15.4 made the TVS single-train rule physically enforced. Its TVS headway then became the headline "Technical Minimum Headway" and "Controlling Bottleneck" whenever it exceeded the block headway. The TVS rule is an emergency restriction, so normal capacity is again driven by signalling resources.

### Changed
- **Two headways from the Pass 1 blocking intervals** (`SimulationRunner`):
  - `normal_headway_s`: TRACK_BLOCK, INTERLOCKING_ROUTE and PLATFORM intervals. This is the Technical Minimum Headway and the controlling bottleneck (never a TVS).
  - `emergency_tvs_headway_s`: TVS_SECTION intervals; `None` when the route has no TVS.
  - Any other resource category raises `ERR_HEADWAY_RESOURCE_UNCLASSIFIED`.
- **Pass 2 dispatch** uses `effective_dispatch_headway_s = max(normal, emergency TVS)`. The v1.15.4 TVS enforcement still holds the follower physically.
- **New metadata:** `metadata["technical_headway_metrics"] = {normal_headway_s, emergency_tvs_headway_s, effective_dispatch_headway_s}`.
- **Report metrics use the normal headway and block bottleneck:**
  - `technical_minimum_headway_s`, `controlling_bottleneck_id`, and the primary `HeadwayResult` (conflict tables, bottleneck diagnosis);
  - capacity (3600 / H), mixed-traffic matrix, block-length sensitivity, PF impact and Monte Carlo.
- **Executive KPIs** (`ReportAssembler._build_executive_kpis`): the Technical Minimum Headway card uses `normal_headway_s`. The Controlling Bottleneck card uses the first non-TVS controlling conflict. There are no new cards, footnotes or warnings.
- **Section 13:** H_sig is `normal_headway_s`. Section 13 still computes its own TVS headway and H_eff = max(H_tvs, H_sig).
- **Blocking-time stairway** (`create_blocking_stairway_figure`):
  - The follower is drawn at `effective_dispatch_headway_s`; the legend keeps "Shifted +X s". The TVS intervals show the physical constraint.
  - The "Technical Minimum Headway: H = …" annotation and the controlling-bottleneck highlight use the normal headway and block bottleneck.
  - Without explicit intervals (Results tab), the chart uses `metadata["blocking_intervals"]`, because the primary `HeadwayResult` is now block-only. This keeps the TVS bars in the UI too.

### Results
- **04_tunnel_tvs:** Technical Minimum Headway 140.0 / 140.0 s (TVS_02 / TVS_01) → **121.0 s (BLK_T01) FWD / 118.0 s (BLK_T02) REV**.
  - Emergency TVS headway: 140.0 s in both directions; Pass 2 dispatch 140.0 s.
- **Synthetic u8000-like layout:** 75.0 / 77.0 s → 57.0 s; the TVS dispatch stays at 75.0 / 77.0 s.
- All other examples are unchanged: their normal headway already governed.

### Physics engine changes
- None. `multi_train_engine.py` is unchanged; the Pass 2 dispatch is the same as in v1.15.4.

### Tests
- New:
  - `test_v1154_tvs_enforcement.py::test_dispatch_headway_driven_by_tvs` (FWD/REV): the Pass 2 dispatch gap equals `effective_dispatch_headway_s` = the TVS headway, and the TVS rule still holds.
  - `test_report_integration.py::TestTvsHeadwaySeparationV1155` (FWD/REV): KPI = normal block headway and bottleneck; rendered KPI cards have no TVS text and no extra card; Section 13 uses H_sig = normal; stairway shift +140 s with normal annotation and highlight. `test_04_results_tab_stairway_keeps_tvs_intervals` (FWD/REV) covers the Results-tab call.
- `test_simulation_runner_e2e.py`: `TestV1154TvsGovernedHeadway` → `TestV1155TvsSeparatedFromNormalHeadway`; it now asserts a block bottleneck.
- Pins restored to the normal headway in `test_v1150_dispatcher_entry_block.py` (04c, u8000-like 57 s plus the TVS metrics) and in `test_v1151_fit_check_wiring.py` (04c).
- Fixture: the 04_tunnel_tvs FWD/REV `fig_blocking_stairway` sha256 in `tests/fixtures/v1142_chart_hashes.json`, regenerated on the CI stack. The structure and trace names are unchanged.

## [1.15.4] — 2026-11-15

TVS enforcement in the simulation pipeline. Minor release (safety-critical fix): the v1.15.4 audit found that the single-train rule for Tunnel Ventilation Sections was never enforced in the simulation. The engine's TVS entry gate existed, but `SimulationRunner` never registered the sections with the coordinator's `TVSController`, so TVS was a reporting-only post-processing step.

### Fixed
- **TVS registered in both simulation passes** (`SimulationRunner._register_tvs_sections`, called from `_run_multitrain_simulation` after block registration):
  - Pass 1 (single-train run) and Pass 2 (leader + follower) both register `infra.tvs_sections`, honouring each section's `max_train_occupancy`.
  - Shared resource groups are registered with their TVS members only.
  - The follower is held at the TVS holding point until the leader's rear has cleared the TVS and the release delay has elapsed. The Technical Headway therefore includes TVS occupation.
- **TVS geometry in the usage records.** TVS_SECTION blocking intervals now carry route-frame and alignment chainage: min/max of the constituent link intervals, in both running directions. This removes the `ERR_SEC05_GEOMETRY_MISSING` path for TVS rows.
- **TVS interval timing.** TVS intervals have no setup or sighting extension. They end at rear clearance + the TVS `RELEASE_DELAY_S`. `signalling_timing.tvs_release_delay_s` discloses the delay per TVS.
- The TVS calculation in `report_assembly.py` is unchanged.

### Physics engine changes
- **`MultiTrainSimulator._find_downstream_eoa`: braking-distance TVS lookahead.** The fixed 500 m request window is replaced, per TVS, by:
  - `lookahead = max(500, v²/(2·b_service) + 20 + v·(auth_processing_delay_s + 2·dt) + 200)` m;
  - constants `TVS_LOOKAHEAD_MIN_M = 500`, `TVS_HOLDING_OFFSET_M = 20` (the existing holding point 20 m before the TVS entry) and `TVS_LOOKAHEAD_MARGIN_M = 200`.
  - A free TVS is therefore authorized before the train would have to brake. A train that is held brakes on the service curve. Previously, any approach faster than about 100 km/h hit the protective ATP clamp: an instant speed drop of up to 169.6 m/s² at 300 km/h in the audit stress test.
- **`_step_train`:** a TVS holding point (EOA cause `"TVS"`) is treated like a station stop.
  - It gets the one-step braking anticipation.
  - It uses the modulated stop controller, so a held train stops smoothly at the holding point.
- No other engine changes. Unheld trains are not affected: example 07 with 14 in-memory TVS has a leader trajectory byte-identical to v1.15.3.

### Changed (results)
- **04_tunnel_tvs Technical Headway: 121.0 s FWD / 118.0 s REV → 140.0 s FWD (TVS_02) / 140.0 s REV (TVS_01).**
- **Synthetic u8000-like layout** (06 without first-link blocks; `test_v1150`): 57.0 s → 75.0 s FWD / 77.0 s REV (TVS_01).
- Unchanged: 05_comprehensive_line (192 / 271 s; its 4 s TVS releases do not govern), 06_multilink_blocks (160 / 158 s, BLK_03), 07 with 14 TVS (251 s), and all examples without TVS (01, 02, 03, 07).
- `blocking_intervals` and the stairway chart now include the TVS_SECTION intervals.

### Tests
- New `tests/integration/test_v1154_tvs_enforcement.py` (10 tests, FWD and REV):
  - TVS registered in Pass 1 and Pass 2.
  - Follower held: with a forced dispatch gap of 100 s on 04, follower front entry ≥ leader rear exit + release delay, for the shipped 20 s and an in-memory 60 s delay. A control run without registration violates the rule.
  - TVS intervals carry geometry and the release delay.
  - 300 km/h braking at dt 1.0 and 0.2: hold at the holding point, no instantaneous speed drop, pre-TVS deceleration ≤ the service rate (+5 %) and ≤ the emergency limit, and no overspeed warnings.
- New `TestV1154TvsGovernedHeadway` in `test_simulation_runner_e2e.py` pins the 04 headway at 140 s and the TVS bottleneck.
- Updated pins:
  - 04c headway in `test_v1150_dispatcher_entry_block.py` and `test_v1151_fit_check_wiring.py`;
  - u8000-like synthetic headway in `test_v1150`.
- Updated fixtures: the 04_tunnel_tvs FWD/REV `fig_blocking_stairway` entries in `tests/fixtures/v1142_chart_{hashes,structure}.json`, regenerated on the CI stack (follower shift +140 s, TVS intervals drawn).
- Block-chain checks now filter `resource_category == TRACK_BLOCK`. TVS intervals overlap blocks and are not part of the block chain. Coverage moved as follows:
  - `TestSignallingParameterReconciliationV1113`: block rows as before; TVS rows are now checked to have setup 0 and release = the TVS delay (15 s).
  - `TestBidirectionalSymmetry::test_forward_reverse_symmetry`: block order mirror as before, plus a new TVS order-mirror check.
  - `test_v1112 TestTask4SpeedContinuity`: block boundaries.
- Known pre-existing behaviour, not TVS-related: at dt 0.2 the final route-end stop snaps 0.98 km/h → 0 in one step. The high-speed test therefore checks deceleration up to the TVS entry.

## [1.15.3] — 2026-11-14

Dynamic Performance Factor for the rolling-stock curves. Patch release (reporting correction): the Executive Summary performance curves showed the nominal 100 % rating (e.g. 320 kN) and ignored the Operational Performance Factor the simulation applies.

### Physics engine changes
- None. `multi_train_engine.py`, `integrator.py`, `traction.py` and `braking.py` are unchanged, and simulation results are unchanged. The charts now show what `traction.py` already computes: the whole raw curve `min(F_max, P/v)` (or the tabulated curve) × PF.

### Fixed
- **Tractive Effort Curve at the effective PF** (`create_tractive_effort_figure(train_type, performance_factor=1.0)`):
  - The main trace is F(v)·PF.
  - A faint dotted line marks the nominal F_max ("100% rated"), and a dotted line marks F_max·PF. At PF 100 % only the nominal line is drawn.
  - The y-range stays at nominal F_max·1.15, so charts at different PFs are comparable.
  - v_transition = P/F_max does not change.
  - Title: "Tractive Effort Curve — {id} (Effective at {PF}% PF)".
  - New meta keys: `performance_factor`, `f_max_eff_kn`, `braking`. `f_max_kn` stays nominal.
- **Davis Resistance Decomposition at the effective PF** (`create_davis_resistance_figure(train_type, performance_factor=1.0)`):
  - The A, B·v, C·v² and total R(v) traces do not depend on PF.
  - A new faint dashed trace "Available Tractive Effort F(v)·PF" uses the same curve as the Tractive Effort chart.
  - Where it crosses R(v) inside 0..v_max, the balancing speed is marked and recorded in `meta["balancing_speed_kmh"]` (`None` otherwise).
  - The y-range is fixed and does not depend on PF: max(1.25·peak R, 1.15·nominal F(v_max)).
  - Title: "Davis Resistance Decomposition — {id} (at {PF}% PF)".
- `ReportAssembler` passes `package.metadata["performance_factor"]` (default 1.0) to both builders.

### Added
- `ReportDocument.rolling_stock_curves_caption` (also in `to_dict()`), rendered under "Rolling Stock Characteristics — Performance Curves" in HTML and PDF: "The performance curves below reflect the effective traction and service-braking capabilities at the simulated Operational Performance Factor of {PF}%; emergency braking is unscaled (100%)."
- `charts_rolling_stock`: `nominal_tractive_curve_kn`, `available_tractive_effort_kn`, `balancing_speed_kmh`, `rolling_stock_curves_caption`, and the constants `AVAILABLE_TE_TRACE_NAME`, `BALANCING_TRACE_NAME`, `BRAKING_NOT_PLOTTED`. Neither chart has a braking element; `meta["braking"] == "not plotted"`.
- `tests/integration/test_v1153_rolling_stock_curves.py`: 4 tests, run end to end on example 07 at PF 0.80 and on analysis `AN_HSR_HSR_UP_95` (PF 0.95), FORWARD and REVERSE:
  - `test_tractive_curve_scales_with_pf`
  - `test_davis_curve_is_invariant`
  - `test_narrative_includes_pf`
  - `test_emergency_braking_not_scaled`

### Changed
- `tests/integration/test_v1145_report_graphics.py`:
  - The chart titles now include the PF suffix (07 default PF = 100 %).
  - The Davis trace assertions cover the first four traces, followed by the F(v)·PF trace.
  - No tolerance changed.
- Version 1.15.3.
- CI: `timeout-minutes` 20 → 30 in `.github/workflows/python-tests.yml`, landed on `main` separately (ac3068d) before this release. The suite had reached 18.7–19.8 min on CI.

---

## [1.15.2] — 2026-11-13

Test infrastructure and documentation polish. Patch release: reporting and test hygiene only.

### Physics engine changes
- None. No file under `src/headway/simulation/` and no importer or example data changed. Simulation results are unchanged.

### Changed
- **WARNING_TRAIN_OVERHANG message trimmed** (at the source, `SimulationRunner._fit_check_service_stops`, so the `metadata["warnings"]` record, the `TrainOverhangWarning`, the log line and the Section 0.0 Message column all agree):
  - before: "WARNING_TRAIN_OVERHANG: Train TRN_HSR (202.0 m) exceeds platform PLT_AUH (200.0 m) by 2.0 m. Simulation continues; overhang disclosed in Sections 6 and 11."
  - after: "WARNING_TRAIN_OVERHANG: Train TRN_HSR (202.0 m) exceeds platform PLT_AUH (200.0 m) by 2.0 m."
- **`VERSION_INFO` and `get_build_info()["phase"]` derived from `__version__`** (`docs/issues/version_info_stale.md`, resolved). `VERSION_INFO: Tuple[int, ...] = tuple(int(p) for p in __version__.split("."))` gives `(1, 15, 2)` here. The type widens from `Tuple[int, int, int]` to allow four-part versions. `phase` becomes `"Release 1.15.2"` (was the stale `(1, 11, 3)` / `"Release 1.11.2"`).
- **Test isolation** (`docs/issues/test_isolation_leak.md`, resolved): a new autouse fixture `tests/conftest.py::_isolated_session_state` restores the `session_state` singleton to a fresh `AppState()` before and after every test. The 20 report tests and 2 block-load tests named in the issue had already stopped failing in v1.14.5. No test assertion changed.
- **Chart regression tests are Plotly-version tolerant.** `test_v1143_chart_overlays.py::test_default_off_byte_identical_to_v1142` and `test_v1142_chart_overlays.py::test_tvs_overlay_absent_when_flag_false` compare a structural fingerprint (`tests/fixtures/v1142_chart_structure.json`: trace count, sorted names, x range, points per trace) on every Plotly version. They keep the SHA-256 byte identity only on the Plotly version the hashes were captured with (7.1.0). Neither hash fixture was deleted or modified.
- Version 1.15.2.

### Added
- `tests/chart_structure.py` (fingerprint and assertion helper) and `tests/fixtures/v1142_chart_structure.json`. Captured on v1.15.1 (ae5830f); each figure was verified against its SHA-256 at capture.
- `tests/integration/test_v1152_session_isolation.py`: `test_no_session_state_leak` (the 22 tests of `test_report_integration.py` that read `session_state.current_project`, in two seeded random orders: one with a clean session, one with example 01 open), `test_session_state_is_clean_at_test_start` and `test_restore_fresh_session_state_clears_everything`. `tests/session_pollution_plugin.py` is used only by the guard.
- `docs/issues/plotly_upgrade_checklist.md`: on a Plotly upgrade the structural tests must still pass; regenerate the hash fixtures and bump `hash_plotly_version`.

---

## [1.15.1] — 2026-11-13

Fit check wiring (`docs/issues/fit_check_not_wired.md`). The v1.14.1 platform fit rule (`RoutePlatformStop.check_train_fit`: a train fits iff `L <= parent platform length + 1 mm`) existed but was never called on the production pipeline, so a train longer than its platform was simulated without any notice. It now runs for every scheduled stop. Policy: **Option B, named warning.** The overhang is disclosed and the simulation continues unchanged.

### Physics engine changes
- None. No file under `simulation/` changed. The check runs in the runner before Pass 1 and only writes `package.metadata`. Chart tolerance and berth tolerance (`max(0, L - P) + 1 mm`, v1.14.6) are unchanged.

### Added
- `SimulationRunner._fit_check_service_stops` (`ui/simulation_runner.py`): before Pass 1, for every `StationStop` of the active service pattern, builds a `RoutePlatformStop` for the stop segment and calls `check_train_fit(train length)`. The production path holds no `RoutePlatformStop` (`resolve_route_stops` is not on it); the check uses only lengths. `ERR_TRAIN_OVERHANG` is caught, never raised.
- `WARNING_TRAIN_OVERHANG` (`TrainOverhangWarning`, a `UserWarning`): "WARNING_TRAIN_OVERHANG: Train {train type} ({L} m) exceeds platform {parent} ({P} m) by {L - P} m. Simulation continues; overhang disclosed in Sections 6 and 11." One record per (train type, parent platform, stop segment, direction) in `package.metadata["warnings"]`, with keys `code, train_id, platform_id, segment_id, train_length_m, platform_length_m, overhang_m, direction, message`. `train_id` is the train type ID because leader and follower share it. The v1.15.0 dedupe loop covers both codes.
- `package.metadata["platform_fit"]`: parent platform → `parent_platform_length_m, train_length_m, overhang_m, fits`, for the platforms with a stop in this run.
- Section 6 "Station Platform Track Occupation Breakdown": new last column **Overhang (m)**. It shows `L - P` when the train does not fit, 0.0 when it fits (within 1 mm), and "—" for a platform passed without a stop.
- Section 11 "Platform Segment Provenance": new last column **Train Fits**. It shows "Yes" or "No — overhang X.X m" for every segment of a parent platform with a stop in this run, and "—" otherwise. The Resource Geometry Provenance Register is unchanged.
- Section 0.0 Warnings now lists `WARNING_TRAIN_OVERHANG` alongside `WARNING_ENTRY_GAP` (same Code | Train | Direction | Message table; the renderer was already code-agnostic).
- `report_config.TRAIN_OVERHANG_ERROR_LIMIT_M: Optional[float] = None`: reserved for escalation to `ERR_TRAIN_OVERHANG` above a threshold, **not read or enforced** in v1.15.1 (`docs/issues/train_overhang_error_escalation.md`, v1.15.2).
- `tests/integration/test_v1151_fit_check_wiring.py`: 11 tests, FORWARD and REVERSE (32 cases). The u8000 tests use an in-memory stand-in (shipped example 06 with a 202 m train) because the user project is never committed.

### Changed
- Version 1.15.1 (`VERSION_INFO` still untouched, see `docs/issues/version_info_stale.md`).
- `tests/integration/test_report_integration.py`: the Section 6 exact-column assertion includes "Overhang (m)" (07c: 0.0 on all five platforms).
- Shipped examples (14 runs): headway, journey time and existing warnings unchanged; no `WARNING_TRAIN_OVERHANG` (no shipped train overhangs a stop platform).
- u8000 (user project, not shipped): headway 130 / 130 s and journey 1229 / 1234 s unchanged. TRN_HSR (202 m) overhangs **three** 200 m platforms by 2.0 m in each direction: PLT_ADS (200.00 m), PLT_YAS (123.12 + 76.88 m), PLT_AUH (61.08 + 138.92 m). Three warnings per direction, previously silent.

---

## [1.15.0.1] — 2026-11-13

Report direction in a UI session. Tab 10 (template, section selection, Generate) stores a `ReportConfig` carrying the current run's direction in the session, and the next Tab 8 run passed it to `ReportAssembler.assemble_report`, which used `cfg.running_direction or package.running_direction`. After switching the direction radio and re-running, the report was assembled in the **previous** run's frame: platform extents in the stale frame, stops from the new run. Run 2 then failed with `ERR_CHART_ALIGNMENT_FRAME` (shipped 03, 05c, 06, 07c, both orders) or was silently labelled with the wrong direction (01c, 02-bidirectional, 04c). No cache or mutation was involved. Simulation results (headway, journey time) were never affected.

### Physics engine changes
- None. No file under `simulation/` changed. The fix is in report assembly and the UI handlers.

### Fixed
- `ReportAssembler.assemble_report` (`reporting/report_assembly.py`): `package.running_direction` is authoritative for its report (new `ReportAssembler.resolve_report_direction`). A `ReportConfig.running_direction` that is set and differs from the package now raises `ERR_REPORT_DIRECTION_MISMATCH` (`ReportDirectionMismatchError`, a `ReportingError`) naming both values and the rule, instead of being silently preferred. `None` or an equal value behaves as before.
- `ui/simulation_runner.py`: the automatic post-run report uses the session `ReportConfig` with `running_direction=None` (`dataclasses.replace`), so a stale session direction can no longer reach the assembler.
- `ui/tab_reports.py`: the template and section-selection handlers store `ReportConfig(..., running_direction=None)`. Generate is unchanged and still passes `pkg.running_direction`.
- `ui/tab_results.py`: the speed-profile CSV export uses `pkg.running_direction` instead of the direction radio (`session_state.selected_running_direction`), so changing the radio without re-running no longer exports the CSV in the wrong frame.

### Added
- `tests/integration/test_v11501_report_direction_session.py` (8 tests): emulated UI session in both orders (FWD→REV, REV→FWD on 07c), mismatch raises (04c, both directions), no config direction unchanged, speed CSV uses the package direction (both directions).
- Issue draft targeting v1.15.2: `docs/issues/version_info_stale.md`.

### Changed
- Version 1.15.0.1. `VERSION_INFO` is intentionally left untouched (see `docs/issues/version_info_stale.md`).
- Shipped examples: all 14 separate runs (7 datasets × FWD/REV) give identical headway, journey time and report fingerprints. In a paired UI session, run 2 now succeeds with the same results as a fresh single run in that direction, and every report has `doc.running_direction == package.running_direction`.

---

## [1.15.0] — 2026-11-12

Dispatcher entry block selection (#69). At departure the dispatcher reserved the first TRACK_BLOCK registered on the first route link (or `BLK_<link>`), ignoring running direction and offset. In REVERSE that is the block the train reaches **last** on its first link, so three shipped runs had an inflated technical headway: 01c 266 → 159 s, 02-bidirectional 153 → 87 s, 04c 220 → 118 s. All other runs, including every FORWARD run, are unchanged, as are all journey times.

### Physics engine changes
- None. `simulation/multi_train_engine.py` and the integrator are unchanged. The fix is in the origin dispatcher (`simulation/dispatching.py`) and in the runner's origin-block choice (`ui/simulation_runner.py`, the origin pick only).

### Fixed
- New `select_entry_block(route, resources, entry_point_m, train_length_m) -> EntryBlockSelection` (`simulation/dispatching.py`). It searches the **first route link only**, among TRACK_BLOCKs with an interval on that link plus the `BLK_<link>` name fallback, which is preserved. A block's entry in the direction of travel is its smallest start offset (FORWARD traversal) or its largest end offset (REVERSE traversal). The selected block is the one whose entry is nearest at or beyond the entry point. Ties break by resource ID, so registration order no longer matters.
- `OriginDepartureQueue.can_authorize_entry` checks the selected block: `ENTRY_BLOCK_OCCUPIED_<id>` if it is unavailable.
- `OriginDepartureQueue.dispatch_candidate` now reserves the selected block **before** any state change. A `ResourceConflictError` leaves the train queued, not RUNNING and without a departure time. Previously the train was set RUNNING first.
- No block on the first route link: the train is dispatched without a reservation, with no error and no warning (u8000 user project).
- The runner's origin block (Section 10 "origin block carries no approach allowance") uses the same helper with Pass 1 resources and entry point 0.0, so the runner and the dispatcher always agree. When there is no block on the first link, there is no origin block and no error. `ERR_ORIGIN_BLOCK_UNDETERMINED` is unchanged for routes without any route block.

### Added
- `WARNING_ENTRY_GAP` (`EntryGapWarning`, a `UserWarning`): issued when the selected block's entry is more than `max(train length, 100 m)` from the entry point. Message: "WARNING_ENTRY_GAP: Train {id} in {direction} entered route at {entry} m; first block {block} at {block entry} m; gap {gap} m exceeds threshold {threshold} m." Recorded once per (train, block, direction) across both runner passes in `package.metadata["warnings"]`. On the shipped examples only 03 REVERSE warns: BLK_STN_01 750 m ahead, one record each for leader and follower; headway unchanged at 179 s.
- Report Section **0.0 Warnings** (`ReportSectionId.WARNINGS`): the first section, always included, never excluded by template or user selection, and not offered as a checkbox. It shows "No warnings." or a Code | Train | Direction | Message table. Reports now have 19 sections instead of 18.
- Issue drafts targeting v1.15.2: `docs/issues/blk_link_name_fallback.md`, `docs/issues/start_signal_direction.md`, `docs/issues/entry_offset_aware_reservation.md`.
- `tests/integration/test_v1150_dispatcher_entry_block.py`: 14 tests, FORWARD and REVERSE.

### Changed
- Section 10 timing note when there is no origin block: "for every block; the first route link carries no block, so there is no origin block".
- u8000 (user project, not shipped): headway 130 s / 130 s unchanged, no warnings. Section 10 row 1 (BLK_UP_00 FORWARD, BLK_UP_34 REVERSE) is no longer treated as an origin block. Its Approach is now 5.0 s (sighting + reaction) instead of 0.0 s, and the interval starts 5 s earlier: FORWARD 27.0 → 22.0 s, REVERSE 44.0 → 39.0 s.

### Tests
- `tests/integration/test_report_integration.py`: `len(doc.sections)` 18 → 19.
- `tests/fixtures/v1142_chart_hashes.json`: `04_tunnel_tvs` `REVERSE/fig_blocking_stairway` regenerated. The follower shift is +118.0 s instead of +220.0 s.

---

## [1.14.6] — 2026-11-12

Reverse berth rear overhang. A train longer than its stop segment (the `<PLATFORM_ID>@s<N>` segment selected by `SEGMENT_HINT_OFFSET_M`) berthed one segment length past that segment's entry. Its rear could hang off the platform by up to `L - segment length`, for example 63.08 m for u8000 `PLT_AUH` REVERSE (202 m train, 61.08 m + 138.92 m segments). Such a train now berths against the parent platform end in the direction of travel. Trains that fit their stop segment are unchanged: shipped-example baselines (headway, journey time, every stop's front/rear) are identical in FORWARD and REVERSE.

### Physics engine changes
- Only the berth-position call site was modified (`simulation/multi_train_engine.py`, stop-target block). All physics (integration, resistance, signalling) is unchanged.

### Breaking
- `StationPlatformModel.resolve_route_stops(route, train_length_m=...)` and `InfrastructurePreprocessor.preprocess_route(..., train_length_m=...)` now require a positive train length; there is no default. A missing or non-positive length raises `ERR_ROUTE_STOPS_NO_TRAIN_LENGTH` (`RouteStopsNoTrainLengthError`). The preprocessor cache key now includes the train length.
- `resolve_route_stops` stopping positions now come from the central berth rule instead of the stopping-point hint or the segment exit end. This path is not used by the production engine (`station_views=[]`).

### Fixed
- One berth rule, `stations.berth_front_offset(segment, parent_extent, train_length_m, direction) -> BerthPosition(link_id, offset_m, fits_segment)`, replaces three independent copies: the engine stop target, the runner occupation window and the runner station-stop fallback, plus `resolve_route_stops`. If the train fits its stop segment, the previous rule applies (front one train length past the segment entry). If it is longer, the front stops at the parent platform end in the direction of travel. Because the berth can lie on a sibling segment's link, `BerthPosition` carries a `link_id`.
- A train longer than its stop segment issues `BerthFallbackWarning`: "Train {L}m exceeds segment {N} ({seg}m); berthing against parent platform". The segment hint stays advisory and the stop is still reported on the stop segment.
- Berth containment: a footprint that leaves the parent platform by more than the unavoidable overhang `max(0, L - P) + 1 mm` raises `ERR_PLATFORM_BERTH_OVERHANG` (`PlatformBerthOverhangError`).
- Platform occupation window (`simulation_runner`): a berth is matched against the **parent** platform extent ±5 m, not the stop segment's own span. The occupation is credited to the stop segment and attributed to the parent platform (Section 6 and Section 11), consistent with the v1.14.1 fit check.
- Service Alignment Diagram check: both the train front **and rear** are checked against the parent platform extent. It uses the recorded 0.01 m front/rear stopping positions instead of the 1 m `route_chainage_km`, with allowance `max(0, L - P) + 1.0 m`. Records without positions fall back to the front-only check.

### Changed
- u8000 (user project, not shipped):
  - `PLT_AUH` REVERSE: front 35,570.08 → 35,509 m, rear 35,772.08 → 35,711 m.
  - `PLT_YAS` FORWARD, the mirror case (123.12 m + 76.88 m segments, stop on `@s1`): front 24,231.97 → 24,308.85 m, rear 24,029.97 → 24,106.85 m.
  - Both overhangs are now `L - P` = 2 m.

### Added
- `tests/unit/test_v1146_berth_overhang.py`: AUH-geometry berth tests in both directions, required train length, cache key, and end-to-end berth / occupation / Section 11 on a modified example 06.
- Issue draft targeting v1.15.0: `docs/issues/fit_check_not_wired.md`. The v1.14.1 fit check (`ERR_TRAIN_OVERHANG`) is not called on the simulation path, so a train longer than its parent platform is not rejected.

### Tests
- Callers of `resolve_route_stops` / `preprocess_route` pass `train_length_m`.
- `tests/unit/test_infrastructure.py::TestStationsAndPlatforms::test_train_stopping_geometry_and_platform_bounds`: stopping position 850 → 700 m (berth rule instead of the stopping-point hint).
- `tests/unit/test_v1140_platform_fit.py::test_stopping_interval_uses_parent_platform_bounds`: front 300 → 400 m, rear 98 → 198 m.

---

## [1.14.5] — 2026-11-07

Report graphics and labeling corrections. Presentation only; no physics engine, importer, schema or example-data changes. New charts render in both FORWARD and REVERSE.

### Breaking
- **Report assembly now requires a project ID.** The report header shows "Project: {PROJECT_ID}" from the workbook METADATA `PROJECT_ID`, instead of `scenario_id.split("_")[0]`. A missing or blank ID, or the converter placeholder `PRJ_DEFAULT`, raises `ERR_REPORT_PROJECT_ID_MISSING` (`ReportProjectIdMissingError`); there is no fallback. All 7 shipped examples define `PROJECT_ID`.

### Changed
- Header "Software: OpenTrack-2026" in HTML, PDF (new for parity) and Excel; the Section 12 audit KPI uses the same label. Replaces the stale "1.3.0".
- "Project: {PROJECT_ID}" shown in the HTML, PDF and Excel headers.
- Footer reads "Headway & Capacity Simulation - OpenTrack 2026" (HTML and PDF).
- "Download Acceleration Phases CSV" uses the same style as "Download Speed Profile CSV", side by side in one panel.
- Blocking-stairway summary box moved to the top centre of the plot (paper x 0.5, y 0.98); styling unchanged.
- TVS zone labels sit at the bottom of their band, just above the x-axis, on both the speed profile and the stairway. Band shading unchanged.
- TVS legend entries read "TVS_XX" (one per zone) instead of "TVS zone: TVS_XX".

### Removed
- Section 5 "Longest Resource Occupation Durations": `Resource Category` column.
- Section 11 provenance register: `Geometry Source`, `Dataset ID`, `Version` and `Baseline Invariant` columns. The section heading is now "Resource Geometry Provenance" and the table "Resource Geometry Provenance Register" (no baseline-integrity claim). The Platform Segment Provenance table keeps its `Geometry Source` column (how each platform was derived).
- Section 12: the sentence about recording software build versions for calculation auditability (heading and table kept).

### Added
- `reporting/charts_rolling_stock.py`: "Tractive Effort Curve" (workbook curve, else F = min(F_max, P/v), with F_max and v_transition = P/F_max markers) and "Davis Resistance Decomposition" (A, B·v, C·v², total R(v), annotated at max speed). Rendered under Rolling Stock Characteristics, side by side in HTML and PDF.
- `reporting/charts_alignment.py`: "Service Alignment Diagram" (route line, stations, platform bars, served and unused stops, TVS bands, service-direction arrow) below the Section 6 platform table. A platform that cannot be placed in the route frame raises `ERR_CHART_ALIGNMENT_FRAME`.
- `reporting/html_widgets.py`: shared CSV download button and panel.
- `tests/integration/test_v1145_report_graphics.py`.
- Issue draft targeting v1.15.0: `docs/issues/test_isolation_leak.md`. Report tests can depend on a project left open in `session_state` by earlier tests; fixtures should be self-contained.

### Tests
- Synthetic report packages in the benchmark and negative-test builders carry a `project_id`.
- Tests asserting the removed columns and the "1.3.0" label were updated.
- The `fig_blocking_stairway` chart hashes in `tests/fixtures/v1141_chart_hashes.json` and `v1142_chart_hashes.json` were regenerated in the CI environment. The JSON differs from main only in the moved annotation.

---

## [1.14.4] — 2026-11-07

Duration reference-frame labeling. The Total Service Duration KPI (origin departure → terminus arrival) was labeled inconsistently across report surfaces. Its value is unchanged. Reporting only; no physics engine or importer changes.

### Changed
- **PDF** KPI card subtext: "End-to-End Line Traversal" → "Origin departure to terminus arrival", matching the HTML card.
- **Excel** Executive_Summary: the Total Service Duration note reads "…s service duration (origin departure to terminus arrival)" instead of "…s journey time".

### Added
- **Section 8** (Station Stopping) table footnote in HTML, PDF and Excel. It states that the times are absolute simulation time from the start of the run, gives the origin departure time the KPI starts from, and states how long the trajectory continues past the final station arrival to the physical end of track. That terminal clearing movement is not in the KPI. The clearing sentence is omitted when it is under 0.5 s, and the KPI sentence when there are fewer than 2 stops.
- **Excel** Executive_Summary row "Trajectory Duration" (start of run to end of track, leader `samples[-1] − samples[0]`), directly below "Total Service Duration (End-to-End)". The block now reads Total Service Duration | Trajectory Duration | Total Track Length | Controlling Bottleneck Resource. HTML/PDF cards unchanged.
- `trajectory_duration_s` / `trajectory_duration_str` on `ExecutiveKpis`, included in the report data and the JSON export (`to_dict()`). Additive field; not a breaking change.
- Issue drafts targeting v1.15.0 (observations, not fixed here):
  - `docs/issues/dual_duration_kpi.md`: dual passenger-journey / full-train-movement KPI.
  - `docs/issues/terminal_crawl_track.md`: track beyond the terminus stopping point on the u8000 project; intent to be confirmed.
  - `docs/issues/terminal_crawl_asymmetry.md`: FORWARD/REVERSE terminal clearing times differ (88 s vs 52 s); follow-up investigation.
- `tests/unit/test_v1144_duration_labels.py` (FORWARD + REVERSE, corrected 07_hsr_140km).

---

## [1.14.3] — 2026-11-07

Follow-up to v1.14.2 (#72): chart overlays in REVERSE, default-off identity tests, and acceleration-phase physics checks. Reporting only; no physics engine or importer changes.

### Fixed
- **REVERSE Speed Profile overlays were mirrored.** That chart plots a REVERSE run on the forward (physical) axis, as its permissible-speed envelope does, but the TVS bands and station lines were drawn at route-frame chainage. For example, the route-origin station appeared at the far end of the line. Overlays are now mapped with `x = route_length_m − chainage` (`mirror=True`). TVS bands coincide with FORWARD, and station lines sit on the train's standstill. FORWARD and the Blocking Stairway, which plots route-frame chainage in both directions, are unchanged.

### Added
- `ERR_CHART_OVERLAY_FRAME` (`ChartOverlayFrameError`) is raised when an overlay must be mirrored but `route_length_m` is missing, non-positive or non-finite, instead of drawing it in the wrong place.
- `tests/integration/test_v1143_chart_overlays.py` (24 tests):
  - default-off chart output byte-identical to v1.14.2, for both charts in FORWARD and REVERSE on 04_tunnel_tvs and 07_hsr_140km (`tests/fixtures/v1142_chart_hashes.json`);
  - REVERSE overlay frame tests and mirror unit tests;
  - physics checks on the acceleration phases in both directions: every standstill is reached through a decel phase, peak braking ≤ the train's emergency limit, typical stopping rate ≈ its service limit, and the run starts by accelerating from rest.

### Changed
- `add_tvs_overlay`, `add_station_overlay` and `apply_chart_overlays` take an optional `mirror=False` keyword argument. Existing calls behave as before.

## [1.14.1] — 2026-11-06

### ⚠️ BREAKING CHANGE — `PlatformSpans.NOMINAL_STOP_OFFSET_M` renamed to `SEGMENT_HINT_OFFSET_M`

The optional `PlatformSpans` column only selects **which segment** the train berths on; it does
not set the exact stop position, so the v1.14.0 name was misleading. Workbooks migrated with
v1.14.0 must rename the column header (values unchanged). A `PlatformSpans` sheet that still has
a `NOMINAL_STOP_OFFSET_M` column is **rejected** with the new code
`ERR_PLATFORM_SPAN_DEPRECATED_COLUMN` ("Column NOMINAL_STOP_OFFSET_M is deprecated. Rename it to
SEGMENT_HINT_OFFSET_M. See docs/MIGRATION_v1.14.0.md."). It is not silently ignored.

### Added
- `ERR_PLATFORM_SPAN_DEPRECATED_COLUMN` (CRITICAL on upload; shown in the platform-schema banner).
- `ERR_TRAIN_OVERHANG` (`TrainOverhangError`, `RoutePlatformStop.check_train_fit`): a train longer
  than the physical platform it stops at.

### Changed
- **BREAKING:** column `NOMINAL_STOP_OFFSET_M` → `SEGMENT_HINT_OFFSET_M`; canonical field
  `PlatformSpan.nominal_stop_offset_m` → `segment_hint_offset_m`; error code
  `ERR_PLATFORM_NOMINAL_STOP_INVALID` → `ERR_PLATFORM_SEGMENT_HINT_INVALID`.
  `ERR_PLATFORM_SPAN_INVALID` stays specific to span validation.
- Template, all 7 examples, migration helper (incl. the INSTRUCTIONS sheet text) and
  `docs/MIGRATION_v1.14.0.md` use the new name.

### Fixed
- **Train fit is checked against the whole physical platform**, not the single segment the train
  berths on: `RoutePlatformStop` (`infrastructure/stations.py`) and
  `PlatformController.validate_platform_compatibility` use `parent_platform_length_m` (sum of the
  parent platform's segment lengths). A 202 m train on a 200 m segment of a 400 m platform fits.
  The stopping-interval check uses the parent platform's extent on the route.

Simulation results are unchanged (all examples, both directions).

---

## [1.14.0] — 2026-11-06

### ⚠️ BREAKING CHANGE — Platform schema replacement (`Platforms` → `PlatformSpans`)

The Infrastructure workbook's **`Platforms` and `StoppingPoints` sheets are removed** and replaced
by a single **`PlatformSpans`** sheet with one row per physical platform. **There is no backward
compatibility:** an Infrastructure workbook that still contains a `Platforms` sheet is rejected
with `ERR_PLATFORMS_DEPRECATED`, one with a `StoppingPoints` sheet with
`ERR_STOPPINGPOINTS_DEPRECATED` (no project is loaded). The importer does **not** auto-migrate —
convert with `docs/migrate_platforms.py` and see **`docs/MIGRATION_v1.14.0.md`**.

### Added
- **`PlatformSpans` sheet**: `PLATFORM_ID`, `STATION_ID`, `TRACK_ID`, `START_CHAINAGE_KM`,
  `END_CHAINAGE_KM` (required), `NOMINAL_STOP_OFFSET_M` (optional, metres from START; blank =
  mid-platform), `DESCRIPTION`. Chainage is per-track (0 km at the track's first link).
- **Auto-segmentation** (`headway.data.platform_spans`): each span becomes link-level platform
  segments `<PLATFORM_ID>@s<N>` (N = 1-based link order — a stable, deterministic ID contract)
  with the new canonical field `Platform.parent_platform_id`; the nominal stop resolves to the
  segment containing it (generated stopping point `<PLATFORM_ID>@stop`).
- New error codes, each naming the offending sheet/ID and pointing to the migration guide:
  `ERR_PLATFORM_SPAN_INVALID`, `ERR_PLATFORM_SPAN_EXCEEDS_TRACK`, `ERR_PLATFORM_SPAN_DUPLICATE`,
  `ERR_PLATFORMS_DEPRECATED`, `ERR_STOPPINGPOINTS_DEPRECATED`,
  `ERR_STOPPING_PATTERN_REFERENCES_SEGMENT`, `ERR_PLATFORM_NOMINAL_STOP_INVALID`.
- `docs/MIGRATION_v1.14.0.md` (worked example, steps, StoppingPoints migration, error reference)
  and `docs/migrate_platforms.py` (Platforms + StoppingPoints → PlatformSpans using TrackLinks
  lengths; rewrites StoppingPatterns references; writes copies, originals untouched).
- Upload panel: a prominent banner for platform-schema errors with the migration-guide link.
- Section 11 (Provenance): new *Platform Segment Provenance* table — one row per segment with its
  **Parent Platform**, link offsets, per-track chainage and stop-segment flag.

### Changed
- **StoppingPatterns reference the `PLATFORM_ID`** of `PlatformSpans`; referencing a generated
  segment ID raises `ERR_STOPPING_PATTERN_REFERENCES_SEGMENT`. The runner points each stop at the
  platform's stop segment internally.
- **Section 6** (Station Platform Occupation): one row per platform with columns Platform ID,
  Station, Total Occupation (s), Arrival Approach (s), Passenger Dwell (s), Departure Clearance (s),
  Segments; a footnote lists each platform's segment IDs (HTML, PDF and Excel). The *Train ID*
  column is dropped. The occupation chart and narrative use the same per-platform values.
- Parent platform IDs replace segment IDs in user-facing output (station-stop table,
  recommendations, platform counts; the Infrastructure tab shows Platform + Segment).
- Template `HEADWAY_INFRASTRUCTURE_v1.0.xlsx` and all 7 examples migrated to `PlatformSpans`.
  Simulation results are unchanged: every example (both directions) reproduces the pre-change
  headway, journey time, block count, stop and platform timings exactly.

### Removed
- `Platforms` and `StoppingPoints` worksheets (Infrastructure workbook).

---

## [1.13.0] — 2026-11-03

New executive KPI: **Total Track Length (km)**. Reporting and runner metadata only — the physics
engine is untouched and no simulated value changes.

### Added
- **Total Track Length (km)** headline KPI in the executive summary of the HTML, PDF and Excel
  reports, placed between *Total Service Duration (End-to-End)* and *Controlling Bottleneck*.
  - Value = length of the **simulated route** (the active service pattern's
    `ROUTE_LINK_SEQUENCE`, i.e. `metadata["route_length_m"]` — the same length the simulation,
    envelope and speed chart use since v1.12.0). Shown as `36.25 km`; Excel stores the number
    in km (3 decimals) with unit `km`.
  - Subtext: `Simulated route • <n> links • <length> m`; when the route is a subset of the
    network the whole-network track length is disclosed, e.g. `(network 90.50 km)`.
  - Source priority: `metadata["route_length_m"]`, else the sum of the route's
    `metadata["track_links"]` lengths; when neither is available the card is omitted (same
    behaviour as Total Service Duration).
- `ExecutiveKpis.total_track_length_m`, `route_link_count`, `network_track_length_m` and the
  `total_track_length_km` / `total_track_length_str` / `total_track_length_subtext`
  properties; exported in `to_dict()`.
- Section 1 KPI dict: `total_track_length_km` and `"Total Track Length (km)"`, right after the
  Total Service Duration keys.
- Runner metadata `network_track_length_m` (sum of all `TrackLink` lengths).
- Tests: `tests/unit/test_total_track_length_kpi_v1130.py` (model formatting, source priority,
  FORWARD and REVERSE pipeline value plus placement in HTML, PDF and Excel on the synthetic
  route-subset project).

### Changed
- Version 1.12.0 → 1.13.0.

---

## [1.12.0] — 2026-11-02

Route scoping: the simulation, the permissible-speed envelope and the speed–distance chart now
honour the active service pattern's `ROUTE_LINK_SEQUENCE`, and the run direction is validated
against the route's track directionality. Runner link selection only — **the
physics engine is unchanged**; no example-data change. Minor version because simulated results
change for any project whose route is not the whole network.

### Fixed
- **Route ignored by the simulation:** the runner simulated every TrackLink of the network,
  concatenated in sheet order, whatever `ROUTE_LINK_SEQUENCE` said. A route trimmed to
  `LNK_21..LNK_148` (27 335.6 m) on a 178-link network was simulated, charted and headway-assessed
  over all 36 251.8 m. Now the trajectory, blocking intervals, TVS events, envelope, chart and
  headway cover the route only: FORWARD traverses the sequence as listed, REVERSE traverses it
  backwards (unchanged convention). Absolute alignment chainage still uses the full network.
- **Speed chart / CSV:** x axis = route distance 0 … route length in both directions (REVERSE
  keeps the inverted axis); the envelope's REVERSE mapping uses the route length, not the sum of
  all links; the hidden fallback that built the envelope from the UI session's full network was
  removed.
- **Infrastructure summary (metadata-only reports):** "Total links" still counts the network.

### Added
- Named validations (loud, no auto-correction): `ERR_ROUTE_LINK_UNKNOWN` (route references a
  link not in TrackLinks), `ERR_ROUTE_NOT_CONTIGUOUS` (consecutive route links do not chain
  end node → start node; list routes in nominal order), `ERR_ROUTE_STOP_OFF_ROUTE` (a stop's
  platform link is not on the route). Without an Operations workbook the full network is used,
  as before.
- `ERR_ROUTE_DIRECTION_FORBIDDEN` (runner level, before any simulation): a REVERSE run whose
  route uses a track with `DIRECTIONALITY = NOMINAL` (forward-only), or a FORWARD run whose route
  uses a `REVERSE` (reverse-only) track. `BIDIRECTIONAL` tracks allow both. Only the tracks of
  the simulated route are checked. The message names each offending track and its links.
- Metadata: `route_link_ids`, `route_length_m`, `network_track_link_count`; `track_links` now
  holds the route links.

### Changed (simulated results)
- `02_double_track` (route `LNK_UP_01`, 3 000 m): previously 6 000 m (UP + DN concatenated).
- `05_comprehensive_line` corrected test variant: the HSR UP/DN services are given the explicit
  turnback route `LNK_01..LNK_17` (50 000 m) so the turnaround blocks stay covered; previously
  52 000 m including the disconnected siding `LNK_18`.
- Projects whose route is the whole network (01, 03, 04, 06, 07 and full-route user projects)
  are numerically unchanged.
- `02_double_track` and `05_comprehensive_line` now **raise `ERR_ROUTE_DIRECTION_FORBIDDEN` on
  REVERSE**: their service routes lie on one-way `NOMINAL` tracks. Previously REVERSE silently
  ran these routes the wrong way (02 REV headway 153 s vs 89 s FWD after route scoping). FORWARD
  is unaffected. (Shipped 05 still reports its v1.11.2 block-geometry errors first.)
- The `05` corrected test variant additionally declares `TRK_UP` / `TRK_DN` `BIDIRECTIONAL`, so
  its REVERSE coverage is kept.

### Known Issues
- **02 and 05 cannot be run in REVERSE** until their track directionality is corrected: set
  `Tracks.DIRECTIONALITY` to `BIDIRECTIONAL` (02: `TRK_UP`; 05: `TRK_UP`, `TRK_DN`) if REVERSE
  runs are intended. Otherwise REVERSE on those examples is a validation error by design.
  Shipped example data is not modified in this release.

---

## [1.11.3] — 2026-11-01

Phase 4c signalling-parameter reconciliation patch (reporting consistency). The Executive
Summary card and the 7-component blocking tables are now driven by the same signalling timing
values. Data-binding and reporting only: **no physics-engine change**, no example-data change.

### Fixed
- **Per-block release inheritance:** a blank `Blocks.RELEASE_DELAY_S` cell now inherits
  `SignallingSystem.RELEASE_DELAY_S`. Previously it became a hardcoded 4.0 s, so whenever the
  system value differed from 4.0 s the detailed table (4.0 s) silently diverged from the Summary
  card (system value). Explicit per-block values still take precedence.
- **Summary card / table reconciliation:** the card now reads the timing parameters actually
  applied to the blocking-time decomposition (`metadata["signalling_timing"]`), not a possibly
  different (e.g. UI-session) project object.

### Added
- `SimulationResultPackage.metadata["signalling_timing"]`: sighting, route setup, system release,
  driver reaction, approach allowance, origin block and the per-block release delay applied.
- `InfrastructureSummary.driver_reaction_time_s`, `block_release_overrides`, `timed_block_count`,
  plus the derived `approach_time_s`, `approach_footnote` and `release_override_note`.
- Executive Summary footnote (HTML, PDF, XLSX): "Approach time in detailed tables = Sighting +
  4.0s reaction" with the project's actual values; label "Sighting / Setup / Release" unchanged.
- Per-block release overrides are disclosed on the card (†) and in the Section 10 footnote, e.g.
  "5.0 s on 34 of 34 blocks".
- Section 10 table footnote: "Approach = Sighting (x s) + Driver Reaction (4.0s) = … for every
  non-origin block"; the origin block shows the physical pre-entry time; Setup and Release sources.
- `TestSignallingParameterReconciliationV1113` (9 tests, FORWARD and REVERSE).

### Changed
- `excel_registry`: `Blocks.RELEASE_DELAY_S` default is now *inherit* (was 4.0 s).

---

## [1.11.2] — 2026-10-31

Phase 4c bidirectional-integrity patch: 12-task remediation of block-geometry, exit-signal,
turnaround, boundary-speed, block-overlap, REVERSE residual-rear and report-narrative defects.
Every fix is direction-symmetric and verified in FORWARD and REVERSE. Code fixes only: **no
example data was modified.** Full suite: 1022/1022 passed.

### Breaking / behaviour change
- **Literal-strict block-geometry validation.** `SimulationRunner` now validates block geometry
  *before* any simulation and always raises (no opt-out, no auto-correction). Four shipped
  examples carry genuine geometry defects and now fail identically in FORWARD and REVERSE:

  | Example | Error code | Blocks |
  |---|---|---|
  | `01_single_track` | `ERR_BLOCK_GEOMETRY_MISMATCH` | BLK_01 (length 1900 m, signal span 2000 m) |
  | `04_tunnel_tvs` | `ERR_BLOCK_GEOMETRY_MISMATCH` | BLK_T01 (length 2300 m, signal span 2450 m) |
  | `05_comprehensive_line` | `ERR_BLOCK_NO_EXIT_SIGNAL` | BLK_UP_10, BLK_DN_07 (only cross-track signals in range) |
  | `07_hsr_140km` | `ERR_BLOCK_NO_EXIT_SIGNAL` | BLK_UP_091 (+ 20 `ERR_BLOCK_GEOMETRY_MISMATCH`, ±313 m) |

  `02_double_track`, `03_station_platform` and `06_multilink_blocks` validate cleanly. The raise
  for every example is asserted in FORWARD and REVERSE (`TestBidirectionalSymmetry`,
  `tests/unit/test_v1112_bidirectional_integrity.py`). The v1.11.1 feature tests that ran
  01/04/05/07 keep their original bodies and run on corrected **in-memory** variants
  (`tests/corrected_variants.py`; the shipped files are not modified), so no feature coverage
  is lost.
- **Report-level block-geometry audit is mandatory.** The v1.11.1 opt-in flag
  `ReportConfig.validate_block_geometry` and `VALIDATE_BLOCK_GEOMETRY_DEFAULT` are **removed**:
  passing the old keyword raises `TypeError`, and setting the attribute afterwards raises
  `ERR_REPORT_GEOMETRY_AUDIT_MANDATORY`. `ReportAssembler.assemble_report` validates every package
  it assembles:
  - a project bound to the call (`project=` or `package.metadata["project"]`) is validated with
    exactly the pipeline rules (`BlockGeometryValidationError`); the UI session-state fallback
    project is *not* audited (it is global state unrelated to the package);
  - the package's own TRACK_BLOCK provenance is always audited: no recorded exit boundary ->
    `ERR_BLOCK_NO_EXIT_SIGNAL`; |entry->exit span - length| > 1.0 m -> `ERR_BLOCK_LENGTH_MISMATCH`
    (turnaround blocks use the recorded along-track path span, `signal_path_span_m`).

### Added
- **`headway.signalling.block_geometry_validation`** (Tasks 1, 2, 3, 5): `BlockGeometryValidationError`
  (`SignallingError`; `.error_code`, `.findings` — every finding is listed, the code is the highest
  priority present: NO_EXIT > MISMATCH > OVERLAP), `validate_block_geometry`, `enforce_block_geometry`,
  `build_alignment_frame`, `along_track_distance`, `resolve_exit_boundary`, `resolve_entry_boundary`
  (`BlockGeometryReport.entry_boundaries` / `exit_boundaries` are the single source for both the
  span check and the Section 11 provenance).
  - `ERR_BLOCK_GEOMETRY_MISMATCH` — |entry→exit along-track path distance − reported block length|
    > 1.0 m; reports block, length, span and difference (Task 1).
  - `ERR_BLOCK_NO_EXIT_SIGNAL` — the exit-signal fallback is track-aware; a cross-track signal is
    never borrowed. Only a true terminal (ENDPOINT/BUFFER_STOP node with no onward link) is a
    valid signal-less exit. An explicit exit signal is honoured on any track; an unknown one raises
    (Task 2).
  - `ERR_BLOCK_OVERLAP` — two blocks claiming the same metres of the same link; reports both block
    IDs and the overlap distance (Task 5).
  - Turnaround spans use along-track **path** distance, not chainage difference (Task 3).
- `tests/unit/test_v1112_bidirectional_integrity.py` — per-task evidence (Tasks 1–11, FWD and REV).
- `TestBidirectionalSymmetry` (Task 12) and `TestCleanExampleErrorPaths` in
  `tests/integration/test_simulation_runner_e2e.py`. The symmetry test covers all 7 examples plus a
  05 turnaround variant built in memory (only the two turnaround exit signals made explicit).
- `ERR_RESIDUAL_COORDINATE_FRAME` guard on the residual-rear coordinate contract.
- `ResourceProvenanceRecord.signal_path_span_m` / `signal_path_is_turnaround`.
- `tests/corrected_variants.py` (01V, 04V, 05T, 07V: minimum correction of exactly the documented
  defect) and `tests/unit/test_v1112_corrected_variants.py` (variants validate, shipped raise the
  documented codes, only the named blocks/signals differ, shipped `.xlsx` never written).

### Fixed
- **Boundary speed continuity (Task 4)**: `v_out` of block *n* and `v_in` of block *n+1* are now
  sampled at the same boundary route position (`_speed_at_route_position`). This eliminates the
  01 BLK_01↔BLK_02 1.27 km/h discrepancy; 0 discrepancies > 0.1 km/h in either direction.
- **REVERSE residual-rear / station attribution (Task 6)**: the physical footprint is converted
  from the exported forward-axis REVERSE trajectory (front = total − s, rear = front + L) before
  comparing against block bounds. Example: 06 REV STN_01 rear was −20 m, now 4400–4560 m. FORWARD
  is unchanged.
- **Section 3 (Task 7)**: removed the "≈ baseline headway" claim. Headway components are shown as
  percentages that sum to exactly 100 % (largest-remainder rounding to 0.1 %). The old share
  double-counted Residual Rear.
- **Section 4 (Task 8)**: column renamed to "Route-Relative Location (m)"; "Alignment Chainage (km)"
  added.
- **Section 5 (Task 9)**: block lengths come from the same `blocking_intervals` source as Section 10
  (route-relative span, falling back to the alignment span).
- **Section 10 (Task 10)**: both coordinate conventions defined, with a REVERSE-run footnote.
- **Monte Carlo narrative (Task 11)**: states statistics only (no robustness claim) and adds:
  "Reactionary delay propagation under mixed traffic is not evaluated and requires a multi-train
  simulation."
- **Entry-signal fallback (track-aware, direction-symmetric)**: a block without an entry signal
  now resolves to the nearest signal **on its own track** within 0.5 km of its entry end *in its
  direction of travel*, else to the block's own entry end; an explicit entry id that does not
  exist raises `ERR_BLOCK_GEOMETRY_MISMATCH` (span cannot be verified). Validation and Section 11
  share this resolver. Previously Section 11 took the nearest signal on *any* track at the block's
  *low-chainage* end while validation measured from the block entry end: on 05 with signal ids
  stripped that produced 15 false +50 m mismatches, and blocks running against chainage (05 DN)
  were resolved at the wrong end. The report-level audit's missing-entry fallback is fixed the
  same way (recorded entry end, else the block end opposite the exit).
- **Section 18**: bottleneck location reads "alignment chainage X km (route-relative Y km)". REVERSE
  previously printed the unlabelled route-relative value.

### Changed
- Report-level audit mandatory (see Breaking). Benchmark fixture BLK_02 and the DEF-09 report test
  were corrected accordingly (both carried inconsistent block geometry).
- Test `test_reporting_blocking_intervals_hsr_corridor` pinned the defective 07 signal chainages
  (0.989 / 2.554 km: a 1565 m signal span for a 1252 m block); it now asserts 0.000 / 1.252 km on
  the corrected 07 variant, span = length, and terminal exit `ND_0448`.

### Known limitations
- Corridors declared NOMINAL (forward-only) reject REVERSE in direction validation, which runs before
  geometry validation. Such corridors are therefore geometry-validated in FORWARD only.

---

## [1.11.1] — 2026-10-31

Phase 4c sensitivity & geometry hotfix — 8-task remediation of sensitivity-curve, residual-rear,
platform-occupation, PF-derivation, provenance-chainage, block-length audit, and coordinate-convention
defects, plus a pre-merge review follow-up (journey-time publication, reversed-link alignment, Section 4
zero-chainage fallback, feature-flagged block-geometry audit). Full suite: 935/935 passed.

### Added
- **Physical Residual-Rear Attribution (Task 2)**: new module-level helper
  `_compute_residual_rear_durations` in `simulation_runner.py` — residual rear is attributed only
  while the standstill's tail physically fouls the block exit boundary, with an explicit positional
  guard (`front(s0) − train_length < block_end`) rejecting any dwell after the tail has already
  cleared. Covered by 5 unit tests (`tests/unit/test_v1111_hotfix.py`).
- **Block-Length Audit (Task 7)**: `ReportingError` `ERR_BLOCK_LENGTH_MISMATCH` raised in report
  assembly when a block's link-interval length disagrees with its entry/exit signal chainage span by
  more than 1.0 m, for ANY signal-chainage source (explicit or derived). Gated by the new feature flag
  `ReportConfig.validate_block_geometry` (module default `VALIDATE_BLOCK_GEOMETRY_DEFAULT`), which
  **ships OFF in 1.11.1**: with the flag on, bundled examples 01 (BLK_01, +100 m), 04 (BLK_T01,
  +150 m) and 07 (20 blocks, ±313 m; `generate.py` rounding drift) raise because their example data
  is defective, and 05 raises on BLK_UP_10 (turnaround: chainage difference 900 m vs 1000 m path
  length) — corrections and the default flip follow in 1.11.2. New `ResourceProvenanceRecord`
  fields `entry/exit_signal_chainage_source`. Covered by 10 unit tests.
- **Canonical Journey Time (review Q2)**: `metadata["journey_time_s"]` published from the leader
  trajectory (07_hsr FORWARD @ 100 % PF: 2969.0 s; test asserts [2900, 3100] s).
- **Coordinate-Convention Statement (Task 8)**: Section 10 narrative now states both conventions
  explicitly (Route-Relative vs Alignment chainage) and which sections use which.

### Fixed
- **Blocking-Journey Sensitivity Direction Wiring (Task 1)**: `block_length_sensitivity` receives the
  correct direction-specific baseline; delta-form curve verified on 07_hsr (244.5–289.0 s over
  25 m–2000 m block candidates).
- **Phantom Platform Occupation (Task 3)**: platform records are now emitted only for platforms that
  are both physically traversed AND the assigned stop (engine berthing-marker membership replicated in
  the runner). Non-assigned platforms emit zeroed records flagged `never_occupied=True`; the legacy
  15 s visual clearance fallback is neutralized for those records. 05_comprehensive now shows exactly
  one occupied platform per direction (PLT_B1 FWD 153.5 s / PLT_B3 REV 152.7 s).
- **PF Impact Single-Source (Task 4)**: runner publishes `metadata["performance_factor_results"]`
  (reference headway, position-dependent running time, controlling bottleneck, 0.90/0.95 scenarios);
  Sections 3 (Seven-Component callout) and 18 (Conclusions) render the identical sentence from this
  payload, raising `ERR_PF_RESULT_MISSING` when absent.
- **Section 11 Provenance Chainage (Task 5)**: provenance chainage now uses signal-aligned network
  stationing (`block_align_offsets`, `geometry_source="INPUT_MODEL_ALIGNMENT"`) matching Section 10;
  route-relative fallback explicitly marked `FALLBACK_ROUTE_RELATIVE`.
- **Section 5 Narrative Units (Task 6)**: block lengths in the longest-occupation narrative were
  printed as km values labelled "m" (e.g. "length 2 m"); now correctly rendered in metres
  (1654 m / 1252 m / 1565 m on 07_hsr).
- **Section 4 Conflict Chainage Convention (Task 8)**: conflict-ranking chainage column renamed to
  `Alignment Chainage (km)` and values sourced from the aligned provenance/usage offsets (identical
  convention to Sections 10/11).
- **Reversed-Link Alignment (review Q4)**: links whose end node lies at a lower alignment chainage
  than their start node (e.g. the 05_comprehensive DN line, `LNK_13` ND_09 @ 22.0 km → ND_08 @
  17.0 km) were projected forward from their start node, placing every DN block one block-length
  the wrong way (BLK_DN_03 reported 22.0–27.0 km) and every derived DN signal 100 m off. Link
  orientation is now derived from node chainage: BLK_DN_03 = 17.0–22.0 km, SIG_DN_03 @ 21.95 km →
  SIG_DN_04 @ 16.95 km. Only 05 geometry labels change; headways, journey times and all blocking
  timestamps are unchanged across all 7 examples × 2 directions.
- **Section 4 Zero-Chainage Fallback (review Q4)**: the conflict table treated a legitimate 0.0 km
  alignment chainage as missing and substituted the route-relative location (05 REV BLK_UP_01
  49.0 km and 07 REV BLK_UP_001 138.748 km; would have shown 46.0 km for 05 FWD BLK_DN_07 after the
  reversed-link fix). Only a missing value now falls back.


### Known Issues (deferred to 1.11.2)
- **Exit-signal fallback is track- and direction-blind**: blocks with no `EXIT_SIGNAL_ID` resolve the
  nearest signal to the block's high-chainage end within 0.5 km on any track. 05 BLK_DN_07 therefore
  shows `SIG_UP_03` @ 4.05 km (an UP-line signal; previously `SIG_UP_04` @ 8.05 km). Pre-existing.
- **Span audit at route turnarounds**: the Task 7 check compares |Δchainage| with block length, which is
  invalid where the path reverses direction inside a block (05 BLK_UP_10: path 1000 m, |Δchainage|
  900 m). Must be resolved before the flag default flips.

---

## [1.11.0] — 2026-10-31

Phase 4c physics & reporting integrity release — 12-task defect remediation programme.
Full-suite status: all tests green (rc=0); 7-example × 2-direction live audit clean
(zero blocking-arithmetic breaches, alignment chainage populated for every block).

### Added
- **Exact Station Stopping & Overspeed Guard (DEF-18 / Task 12)**: New modulated substep stop controller in both `integrator.py` and `multi_train_engine.py` (a_step = −v²/2D, 50 ms substeps). Braking regulation is capacity-limited at the configured service rate but escalates within the true physical emergency capability (`emergency_deceleration_ms2`) when late-approach corrections demand it — a hard clamp at the service rate mathematically guarantees overshoot; service-curve excursions are flagged with `WARNING_OVERSPEED_ARRIVAL` events. Arrival is accepted only at standstill within ±1.0 m / ≤0.5 km h⁻¹; overshoot standstills (|Δ| ≤ 50 m) terminate without position rewriting. Stop targets persist for 100 m of overshoot so station dwells cannot be skipped. Audited: **max platform-stop overshoot 0.000 m, max terminal overshoot 0.000 m across all 7 examples × 2 directions.**
- **Alignment (Network) Stationing on Blocking Intervals (Task 5)**: `ResourceBlockingInterval` gained `alignment_start_m` / `alignment_end_m` (absolute network chainage, link-start accumulated), populated by the runner for every block; `physical_*_offset_m` remain route-relative. Section 5 occupation ranking narrative/table and Section 10 resource timing now derive true block lengths and chainage from alignment offsets and fail loudly (`ERR_SEC05_GEOMETRY_MISSING`) when absent. New table columns: `Block Length (km)`, `Alignment Chainage (km)` (Section 5) and `Alignment Chainage (km)`, `Alignment Length (m)` (Section 10).
- **Single-Source Monte Carlo Payload (Task 2)**: Runner computes real numpy statistics from the replication sample array and publishes `metadata["monte_carlo_results"]` (samples/mean/std/p50/p90/p95/p99/replications/deterministic headway); Section 15 narrative, histogram and statistics table all consume this payload exclusively, raising `ReportingError` when missing (`ERR_MONTE_CARLO_EMPTY` for empty replication sets).
- **Platform Chronology & Trajectory-Derived Occupation (Task 4)**: Platform occupation records are rebuilt from the actual trajectory — arrival approach via interpolated front-crossing of the platform start, exact platform-matched dwell, rear clearance from the rear leaving the platform end, final release = clearance + system release delay. Residual-rear occupation comes from fouling usage records inside the dwell window only. Records are published in strict chronological order; platforms never reached by a truncated simulation produce no record; scheduled stops without a standstill raise `ERR_PLATFORM_STANDSTILL_MISSING`.
- **Residual-Pinned Sensitivity Model (Task 3)**: Block-length sensitivity refactored to `hw(bl) = R0_dir + K_kin(bl)` with the direction-specific residual overhead `R0_dir = H_base_dir − K_kin(bl_base)` preserved across all candidates ("residual-fade" through the kernel only); the as-built point reproduces the measured baseline exactly. Kernel/residual split exposed in point `details`.

### Changed
- **Fixed vs Variable Blocking Categorisation (Task 8)**: Mandated mapping applied in Sections 7/18 — Fixed Overhead = signalling setup + approach + release (dwell excluded); Position-Dependent Running is the performance-factor-sensitive component; variable share = Geometric Clearance (clearing + residual rear) + Passenger Dwell. PF-derating impact statement now derived from the position-dependent running time (0.95 → +5.5 s, +2.2 % at the 07_hsr baseline).
- **Slack-to-Second Semantics (Task 6)**: `BottleneckDiagnosis.slack_to_second_s` is now the headway margin between the #1 and #2 ranked conflicts (`conflict_ranking`, sorted by required headway), replacing stale per-conflict slack bookkeeping.
- **Signed Rear Trajectory Positions (Task 9)**: Removed erroneous `max(0.0, …)` clamping of rear positions in the runner's station-stop records and reverse-direction trajectory extraction; engine rear positions remain signed and unclipped.
- **Verification Verdict Wording (Task 11)**: Section 17 verdict now states "Numerical trajectory solver converged successfully. Engineering verification of reporting consistency is pending." instead of conflating solver convergence with reporting verification.
- **Resource Timing Table (Task 10)**: `Chainage (km)` renamed to `Route-Relative Chainage (km)` with an added `Alignment Chainage (km)` column; Section 11 provenance keeps the route-relative `physical_chainage_km`.

### Fixed
- **Blocking-Time Arithmetic Invariant (Task 1)**: Runner enforces a strict invariant — the seven decomposition components must sum exactly (±1 ms) to the reported Total Blocking duration; violations raise `ERR_BLOCKING_ARITHMETIC_MISMATCH` instead of silently publishing unreconciled rows. Audited live across all 7 example projects × 2 directions: zero breaches.
- **New physics baselines (07_hsr_140km FORWARD)**: journey time 2969 s, technical headway 251.0 s, BLK_UP_092 decomposition 3.0/10.0/110.0/120.0/4.0/0.0/4.0; station stops land exactly at platform markers (565.0/34,995/70,051/105,107/139,224 m, both directions); final-approach deceleration peaks at 0.866 m s⁻² (within the 1.2 m s⁻² emergency capability) in brief marker-convergence corrections; no >3 km h⁻¹ per-second speed discontinuities.
- **TVS Governorship (Task 7, verified)**: TVS minimum headway remains conditional — governing only when exceeding the signalling headway; examples without tunnel sections render Section 13 as explicitly not applicable.

---

## [1.10.2] — 2026-10-22

### Fixed
- **Remove Phantom `SVC_CORRIDOR` Legend Label (DEF-17)**: Eliminated hardcoded phantom service string from the Section 3 Blocking-Time Stairway chart legend. Leader/follower train trace names now dynamically reflect the actual service pattern ID, train type ID, or train ID from the simulation package metadata (e.g., `SRV_6000`, `TRN_HSR`), falling back to `TRN_LEADER` / `TRN_FOLLOWER` when metadata is unavailable.

---

## [1.10.1] — 2026-10-22

### Added
- **Physical End Chainage in Section 11**: Added `physical_end_chainage_km` to `ResourceProvenanceRecord` and a `Physical End Chainage (km)` column (immediately after `Length (m)`) to the Resource Geometry Provenance table, exposing the exact spatial gap between track geometry extents and signalling boundaries. Computed as `physical_chainage_km + length_m / 1000.0`, rounded to 3 decimal places.

---

## [1.10.0] — 2026-10-22

### Added
- **Signal Provenance in Resource Geometry Table (Section 11)**: Extended `ResourceProvenanceRecord` with entry/exit signal identifiers and physical chainages (`entry_signal_id`, `entry_signal_chainage_km`, `exit_signal_id`, `exit_signal_chainage_km`).
- **Section 11 Engineering Table Updates**: Added dedicated columns for Entry/Exit Signal ID and chainages in `create_resource_geometry_provenance_table` across HTML reports and A3 Landscape PDF rendering.

---

## [1.9.3] — 2026-10-22

### Fixed
- **Enforce Track Speed Limits & Speed Clamping (DEF-16 / v1.9.3)**: Fixed speed limit enforcement during microscopic train numerical integration so that simulated train speed strictly respects permissible speed envelope determined by track link geometry and curvature limits. Implemented hard clamping and resistance-balancing cruise equilibrium at track speed limits.

---

## [1.9.2] — 2026-10-22

### Changed
- **Wire & Audit Numerical and Operational UI Inputs (DEF-15 / v1.9.2)**: Bound Gradio inputs (Integration Step `dt_s`, Simulation Horizon `max_duration_s`, Planning Margin `planning_margin_s`, and Monte Carlo Replications `monte_carlo_reps`) to session state, propagating values through `SimulationRunner.run_simulation_pipeline`, microscopic simulator, and reporting layer.
- **Dynamic Planning Capacity & Margin Rendering**: Updated `_build_executive_kpis` to dynamically calculate planning capacity as $C_{plan} = 3600 / (H_{tech} + M)$ using the user-specified margin $M$, and rendered dynamic margin labels across UI KPI cards, PDF reports, and Section 15/18 narratives.
- **Section 15 Stochastic Parameter Propagation**: Configured Monte Carlo replications count from UI input to stochastic summaries, Section 15 reliability table, and narrative.

---

## [1.9.1] — 2026-10-22

### Changed
- **Custom Block Length Sensitivity X-Axis (v1.9.1)**: Updated Section 9 constrained block-length sensitivity analysis to evaluate a focused 16-case non-linear sequence (`AS-BUILT`, 25m, 50m, 75m, 100m, 150m, 200m, 400m, 600m, 800m, 1000m, 1200m, 1400m, 1600m, 1800m, 2000m) to accurately analyze short-block behavior, sub-train-length spanning, and mid-range scaling.
- **Sensitivity Chart Visual Alignment**: Adjusted dual Y-axis scaling and data label positioning to ensure short block length labels do not overlap.
- **Narrative & Regression Tests**: Updated Section 9 narrative and integration test assertions for 16-case evaluation.

---

## [1.9.0] — 2026-10-21

### Added
- **UIC 406 Track Clearance Split & Speeds (Part 1)**: Decomposed track block occupation into UIC 406 running time and clearance time (`running_time_s = front_exit_t - front_entry_t`, `clearance_time_s = rear_clear_t - front_exit_t`), populated entering and exiting speeds ($V_{in}, V_{out}$), updated Section 10 table, and mapped the split in Section 4 chart.
- **Constrained Block-Length Sensitivity Analysis (Part 2)**: Re-engineered Section 9 sensitivity analysis and chart to evaluate 26 pinned cases (`AS-BUILT` followed by 200m to 5000m in 200m increments) on a dual-axis chart (Headway vs Capacity) with exact baseline pinning.
- **Platform Occupation Decomposition (Part 3)**: Decomposed Section 6 station platform occupation into Arrival Approach, Passenger Dwell, and Departure Clearance across data models, narrative, table, and stacked chart.

---

## [1.8.2] — 2026-10-21

### Fixed
- **Forward Trajectory Station Stops (Task 1)**: Corrected station dwell registration and deceleration braking curves so all 5 stations (including `STN_ADS` at 4.4 km) are properly stopped at in the Forward direction.
- **Reverse Trajectory Direction & Mirrored Stops (Task 2)**: Aligned reverse trajectory simulation so stations and chainages are correctly mirrored from origin to destination across reverse operations.
- **Reverse Stairway Diagram Orientation (Task 3)**: Fixed Y-axis time direction and X-axis distance mapping in blocking stairway charts so time consistently increases downwards.

---

## [1.8.1] — 2026-10-21

### Fixed
- **Eliminate Phantom Data (DEF-12 & DEF-13)**: Removed hardcoded synthetic fallback strings (`SCEN_UPGRADE`, `METRO_COMMUTER`, `METRO_EXPRESS`) from simulation pipeline and UI runner. Section 16 (Scenario Comparison) and Section 7/9 (Mixed-Traffic Headway Matrix) are now strictly bound to actual project scenarios and operations service patterns, correctly marking them not-applicable when fewer than 2 distinct entries exist.
- **UI State Leakage Protection**: Ensured complete reset of previous simulation results and packages in session state upon workbook ingestion.

### Added
- **Rescaled Platform Occupation Chart (Part B)**: Transformed Section 6 Platform Track Occupation diagram from absolute-time Gantt into a Stacked Bar Chart (`barmode="stack"`) measuring `Occupation Duration (s)` by `Platform ID`, rendering Passenger Dwell and Residual Rear Invariant as stacked components.
- **Platform Track Occupation Table & Narrative**: Implemented `create_platform_occupation_table` generating structured columns (`Platform ID`, `Train ID`, `Arrival Time (s)`, `Departure Time (s)`, `Passenger Dwell (s)`, `Residual Rear (s)`, `Total Occupation (s)`) accompanied by dynamic governing berth narrative.

---

## [1.8.0] — 2026-10-21

### Added
- **TVS Chart Direct Annotations (Task 1)**: Displayed TVS zone identifiers (`TVS_01`, `TVS_02`, etc.) directly adjacent to the occupation bars (`textposition="outside"`) on Section 13 TVS occupation figure for instant readability.
- **TVS Capacity Impact Table (Task 2)**: Added `create_tvs_capacity_table` comparing TVS Ventilation minimum headway against Signalling minimum headway, with theoretical throughput (tph) and governing constraint status.
- **Dynamic TVS Narrative Generation (Task 2)**: Added dynamic operational assessment narrative beneath the TVS capacity table evaluating whether signalling or TVS single-train emergency clearance governs corridor throughput.

---

## [1.7.0] — 2026-10-19

### Added
- **Relative Blocking-Time Stairway Physical Chainage (Task 1)**: Converted X-axis from discrete block identifiers to continuous route distance (km) using `physical_start_offset_m` and `physical_end_offset_m`, with inverted Y-axis matching UIC 406 stairway standards.
- **Microscopic Speed Profile CSV Export (Task 2)**: Added memory-safe CSV export mechanism (`time_s`, `front_distance_m`, `speed_kmh`, `permissible_speed_kmh`) available for download in UI and embedded in reporting.
- **Section 13 TVS Assessment Data Table (Task 3)**: Added detailed engineering table underneath TVS chart containing TVS ID, Entry Time (s), Exit Time (s), Physical Occupation (s), Post-Clearance Delay (s), and Total Blocking (s).
- **Stochastic Operational Reliability Summary Table (Task 4)**: Added Monte Carlo statistics table summarizing Mean Headway, Standard Deviation, 5th Percentile, and 95th Percentile with operational capacity impact interpretations.

### Fixed
- **Permissible Speed Envelope Hard Clamping (Task 2)**: Enforced strict upper bound speed clamping ($v_{\text{current}} = \min(v_{\text{calc}}, v_{\text{perm}})$) and zeroed tractive effort at the civil speed limit across both forward and reverse directions.

---

## [1.6.1] — 2026-10-19

### Fixed
- **DEF-10 — Dynamic Analysis & Simulation Mode Dropdown (`tab_simulation`, `state`, `app`)**:
  - Dynamically populates the "Analysis & Simulation Mode" dropdown choices directly from `project.analysis.analyses` loaded from the Excel Analyses tab, formatted as `{analysis_id} (PF: {performance_factor:.2f})`.
  - Removed fragile token-matching logic (`"95"`, `"100"`) from `simulation_runner.py`.
  - Stored dropdown choice to performance factor mapping in Gradio state and reactive session state, immediately updating the explicit performance factor slider upon dropdown selection.
- **DEF-11 — Explicit Performance Factor Slider & Physics Override (`tab_simulation`, `simulation_runner`)**:
  - Added dedicated Gradio slider `param_performance_factor` (0.50 to 1.00, step 0.01, default 1.00) in the Simulation tab.
  - Wired slider directly into `SimulationRunner.run_simulation_pipeline`, making explicit user input the authoritative source of truth.
  - Simplified effective performance factor resolution in `simulation_runner.py`, removing convoluted Tier 1–6 precedence fallback logic.
- **Headway Sensitivity Callout & Fixed vs. Variable Breakdown (`report_assembly`)**:
  - Added dynamic narrative callout in Section 18 (Engineering Conclusions) and Section 3 (Seven-Component Blocking Time) decomposing the controlling bottleneck into fixed overhead (station dwell + signalling setup/approach/release) and variable running time.
  - Explains the physical damping effect where fixed dwell and signalling overhead (e.g., 137.0 s out of 244.0 s, 56.1%) dampen the sensitivity of line headway relative to full journey duration.

---

## [1.6.0] — 2026-10-19

### Added
- **Interactive Report Configuration & Assessment Templates**: Wired the Gradio "Included Report Sections" checkboxes and "Assessment Template" dropdowns to the `ReportAssembler`. Users can now generate custom report scopes (e.g., "Executive Summary Only" or "Capacity Focus") and exclude specific sections, which are cleanly marked as `is_applicable=False`.
- **Analysis & Simulation Mode Integration**: The "Analysis & Simulation Mode" dropdown now dynamically toggles the microscopic engine's performance factor between 1.00 (100%) and 0.95 (95%), altering the resulting trajectories and headway.
- **A3 Landscape PDF Rendering**: Transitioned the `PdfReportRenderer` from A4 Portrait to ISO A3 Landscape (`1190.55 × 841.89 pt`). Wide charts (Sections 4 and 13) and dense tables (Sections 5 and 10) are now scaled to a 1080 × 540 pt frame and 1118 pt printable width, matching the readability of the HTML report.
- **Dynamic Engineering Narratives**: Replaced static text with data-driven narrative generation for 7 core sections:
  - **Engineering Conclusions and Actionable Recommendations**: Dynamically synthesizes the controlling bottleneck, theoretical vs. planning capacity, and provides 5–8 actionable engineering recommendations based on the simulation.
  - **TVS Assessment**: Details tunnel lengths, governing TVS zones, occupancy durations, and compares them against the technical headway.
  - **Constrained Block-Length Sensitivity**, **Mixed-Traffic Matrix**, **Station Platform Occupation**, **Longest Resource Occupations**, and **Stochastic Reliability**: All now feature dynamic textual explanations generated from the `SimulationResultPackage` metadata.

---

## [1.5.1] — 2026-10-19

### Fixed
- **DEF-06 — UIC 406 Signalling Timing Components (`SimulationRunner`)**:
  - Enriched `BlockingTimeDecomposition` with `setup_time_s`, `approach_time_s`, and `release_time_s` from the signalling system per UIC 406. Trajectory-derived components are preserved byte-identically.
  - Origin blocks receive 0.0 s approach time (train starts from rest); non-origin blocks receive sighting + reaction time (e.g., 10.0 s on the HSR corridor).
  - Technical minimum headway on the reference 140 km corridor increased from 228.0 s (occupancy only) to **244.0 s** (UIC 406 blocking time), controlled by terminal block `BLK_UP_092`.
- **DEF-07 — Reporting Layer Audit & Rewire (`ReportAssembler`, `charts_blocking`, `tables`)**:
  - The reporting layer now acts as a strict consumer of `package.metadata["blocking_intervals"]`. Removed legacy fallback logic that defaulted chainage and length to 0.00.
  - **Section 4 (Chart)** now displays the full 7-component stack (including Setup, Approach, and Release) and correctly highlights the controlling resource.
  - **Section 10 (Table)** now populates physical geometry (Chainage, Length) and all 7 timing components from the enriched metadata. The controlling block is marked with a ★ and "YES".
  - Added loud failure `ERR_REPORT_MISSING_BLOCKING_INTERVALS` if the report assembly is invoked without blocking intervals.
- **DEF-08 — Pairwise Conflict Geometry Enrichment (`headway_solver`, `tables`)**:
  - Enriched Section 5 (Pairwise Critical Conflict Ranking) with physical geometry (Chainage, Length).
  - Added temporal columns (`Leader Release`, `Follower Start`, `Time Gap`, `Slack`, `Classification`) to explicitly show why identical single-track resources conflict (temporal separation) and identify the controlling bottleneck with a ★.
- **DEF-09 — Tunnel Ventilation Section (TVS) Assessment Physics (`simulation_runner`, `charts_tvs`)**:
  - Replaced static/synthetic TVS placeholders with dynamic physical occupancy calculations interpolated from the microscopic train trajectory.
  - TVS chart now renders sequential, overlapping Gantt-style bars, correctly accounting for train length, dynamic braking curves (durations lengthen near the terminal station), and post-clearance release delays.
  - Fixed Y-axis category ordering to render sequentially (`TVS_01` to `TVS_14`) rather than lexicographically.

---

## [1.5.0] — 2026-10-18

### Fixed

- **DEF-05 — Microscopic Technical Minimum Headway (`SimulationRunner`, `MultiTrainSimulator`)**:
  - Technical minimum headway is now derived from the leader train's microscopic trajectory via a two-pass pipeline: (1) simulate the leader alone, extract resource usage records, solve pairwise headway; (2) dispatch the follower at the solved headway and validate collision-free operation.
  - Removed the analytic `block_length / line_speed` headway formula. The undocumented `+15.0 s` fudge constant has been removed entirely. Technical headway now equals the maximum blocking-interval duration across all resources, with no additive margin embedded in the value.
  - Dwell and operational performance factor now propagate to headway, matching physical behavior.
- **Multi-Link Block Reservation Guard (`MultiTrainSimulator._update_resource_occupations`)**:
  - Corrected the reservation guard from `if res_id not in res.reservations` to `if train.train_id not in res.reservations`. Prior behavior re-reserved on entry to every constituent link of a multi-link block, overwriting `reservation_start_s` to the last-link entry time. This truncated multi-link block occupancy records to only the final link traversal and silently discarded station dwell — which on corridors where all blocks are multi-link caused headway to ignore dwell entirely.
- **Sensitivity regression tests**: headway response to dwell and performance factor now covered by dedicated tests on both single-link (`05_comprehensive_line`) and multi-link (`07_hsr_140km`) geometry.
- **Multi-train engine spatial indexing**: route-to-resource interval maps and block entry caches (`_get_route_resource_intervals`, `_get_route_block_eoa_entries`) replace per-step O(N) linear scans. Leader-only pass on 447 links / 92 blocks: **152 s → 3.5 s** (43.5×). Full two-train pipeline: **184 s → 8.9 s** (20.8×). Byte-identical `ResourceUsageRecord` output preserved.

### Changed

- **Technical minimum headway values are corrected upward.** On the reference 140 km HSR corridor (5 stations, `TRN_HSR`, dwell=120 s, PF=100%), the technical minimum headway is **228.0 s**, not the 52.9 s reported by `v1.4.0`. The prior value was an analytic approximation that ignored dwell; the new value reflects the actual blocking time of the controlling resource (`BLK_UP_001`). **Any capacity assessment or headway report produced with `v1.4.0` headway values should be regenerated.**

---

## [1.4.0] - 2026-10-17

### Fixed

- **DEF-01 — Microscopic Simulation Engine Wiring (`SimulationRunner`)**:
  - Replaced the 35-sample / 68-second synthetic trajectory stub with `MultiTrainSimulator` integration across all corridor track links.
  - Generates full microscopic trajectories (>1,000 samples) with physically realistic acceleration, cruising, and braking regimes spanning the full corridor.
  - Dynamically calculates platform occupation arrival, dwell, and departure timestamps according to actual train travel along the corridor.
  - Added corridor route traversal indexing and binary-search distance lookups in `Route` to maintain high computational performance across long networks.
- **DEF-02 — Speed Profile Chart Binding (`HtmlReportRenderer`)**:
  - Bound Speed Profile chart in interactive HTML reports directly to full-corridor microscopic simulation results.
  - Removed external CDN script dependency (`https://cdn.plot.ly/plotly-2.35.2.min.js`) in generated HTML reports; inlined Plotly JavaScript on the initial interactive figure (`include_plotlyjs=True`) to guarantee complete offline rendering in sandboxed viewers.
  - Note: Static Speed Profile chart rendering for PDF export remains an open item due to headless environment Plotly/Kaleido image generation constraints.
- **DEF-03 — Station Stopping Pattern Table**:
  - Multi-train station stop records correctly surfaced in Station Stopping Pattern table across HTML and PDF reports.
  - Populated comprehensive station stop metadata (arrival, dwell, departure) for all simulated trains in multi-train operational scenarios.
- **DEF-04 — Davis Formula Resistance Units Display**:
  - Davis formula displays complete physical units (`Ns/m` for B, `Ns²/m²` for C) and explicit velocity unit declaration (`(v in m/s)` / `[v in m/s]`) across HTML and PDF executive summaries.
- **Civil Speed Envelope Piecewise Discretization**:
  - Civil speed envelope reflects per-link `MAX_SPEED_KMH` limits with discrete step transitions at limit changes (delivered in Phase 2).

---

## [1.3.0] — Operational Performance Factor

### Fixed

- The Network Schematic in the Infrastructure Explorer tab now places
  station labels at their correct cumulative positions along the
  corridor. Previously, all stations were plotted at the same
  link-local offset (typically 100 m), causing them to stack on top of
  one another. The same fix is applied to service route platforms in
  the Operations tab.
- The Excel importer now handles empty cells in comma-separated list
  fields (such as `PROTECTED_BLOCKS` and `CONFLICTING_ROUTES` in the
  `InterlockingRoutes` worksheet). Previously, an empty cell caused
  `'NoneType' object is not iterable` during ingestion.
- The dataset validator now uses a millimetre-scale tolerance when
  comparing interval endpoints to link lengths. Previously, floating-
  point noise at the 10⁻¹⁴ m scale could cause physically continuous
  multi-link blocks to be rejected as discontinuous.

### Added

- **Operational Performance Factor (`performance_factor`)**:
  - Implemented configurable operational traction and service braking derating ($f_p \in [0.50, 1.00]$).
  - Precedence hierarchy: Analysis row setting > Scenario default (`default_performance_factor`) > Baseline fallback (1.0).
  - Derates operational traction force $F_{\text{traction, effective}} = f_p \cdot F_{\text{traction, nominal}}(v)$ in `DynamicMode.ACCELERATING`.
  - Derates operational service braking $b_{\text{service, effective}} = f_p \cdot b_{\text{service, nominal}}(v)$ in `DynamicMode.SERVICE_BRAKING`.
  - Wheel-rail adhesion limits applied to the derated traction force.
- **Safety Invariants Preserved**:
  - Emergency braking deceleration ($b_{\text{emergency}}$) strictly preserved at 100% unscaled capability.
  - Movement authority protection and supervised braking envelope calculation strictly computed from 100% unscaled nominal capability.
  - Cruising/coasting, running resistances (Davis equation), track gradients, curvature, civil speed restrictions, and rolling stock maximum speed remain unaffected.
- **Canonical Model & Excel Schema Extensions**:
  - `AnalysisConfig`: Added `performance_factor: float` and `performance_factor_source: str`.
  - `Scenario` / `ScenarioDefinition`: Added `default_performance_factor: Optional[float]`.
  - `AnalysisSettings` worksheet: Added optional `PERFORMANCE_FACTOR` column (FLOAT, [0.5, 1.0]).
  - `ScenarioDefinitions` worksheet: Added optional `DEFAULT_PERFORMANCE_FACTOR` column (FLOAT, [0.5, 1.0]).
  - Excel importer and dataset validator enforce `ERR_FIELD_RANGE` for values outside [0.5, 1.0].
  - JSON draft schemas (`analysis.schema.json`, `scenario.schema.json`) updated to support new attributes.
  - Regenerated all standard Excel templates in `templates/` with updated engineering guidance.
- **Reporting & Visualizations**:
  - Added Performance Factor headline KPI card across Gradio UI, interactive HTML reports, formal ReportLab PDF documents, and Excel assessment export.
  - Documented effective factor and resolution source in engineering report assumptions and audit log trail.
- **Verification Suite**:
  - Added dedicated test suite (`tests/engineering/test_performance_factor.py`) covering canonical models, precedence hierarchy, importer/validator checks, traction derating, braking distance scaling, emergency braking safety invariants, and reporting rendering.

---

## [1.2.0] — Multi-Link Signalling Blocks & Schema Extension

### Added

- **Multi-Link Signalling Blocks**: Formalized spatial decomposition of fixed signalling blocks across multiple contiguous physical track links via dedicated `BlockGeometry` worksheet (`BLOCK_ID`, `SEQUENCE`, `LINK_ID`, `START_OFFSET_M`, `END_OFFSET_M`).
- **Multi-Link TVS Sections**: Formalized spatial decomposition of Tunnel Ventilation Sections across multiple contiguous physical track links via dedicated `TVSGeometry` worksheet (`TVS_ID`, `SEQUENCE`, `LINK_ID`, `START_OFFSET_M`, `END_OFFSET_M`).
- **Topological & Geometric Validation**:
  - Sequence continuity starting at 1 with strict monotonic numbering (`ERR_GEOMETRY_SEQUENCE_DISCONTINUITY`).
  - Network link continuity verifying consecutive intervals connect at shared topology vertices (`ERR_ENG_LINK_DISCONTINUITY`).
  - Physical boundary continuity across links and on same link (`ERR_ENG_PHYSICAL_DISCONTINUITY`).
  - Link bounds clamping and coordinate order verification (`ERR_ENG_BLOCK_BOUNDS_INVALID`, `ERR_ENG_TVS_BOUNDS_INVALID`).
  - Referential integrity checks for `BLOCK_ID`, `TVS_ID`, and `LINK_ID`.
- **Dual Geometry Detection**: Emits `WARN_DUAL_GEOMETRY_SPECIFIED` when both geometry worksheets and legacy single-link columns are present, seamlessly giving precedence to geometry worksheets.
- **Reference Dataset `06_multilink_blocks`**: Reference 4.7 km corridor with 3 multi-link signalling blocks, multi-link TVS section, station platforms, and pairwise headway analysis validating with zero errors.
- **Template Updates**: Standard Excel templates updated to include `BlockGeometry` and `TVSGeometry` worksheets, omitting deprecated geometry columns from master tables.

### Fixed

- **Multi-Train Simulation Resource Clearance**: Corrected premature resource clearance in `multi_train_engine.py` (`_update_resource_occupations`). The engine now maintains per-train, per-resource active interval tracking; a resource is held whenever the train front intersects any interval and releases only after the train rear has cleared all traversed intervals and post-clearance delay timers expire.
- **Multi-Link EOA Calculation**: Corrected downstream End of Authority calculation in `_find_downstream_eoa` to accurately evaluate block entry distance for multi-link blocks.

---

## [1.1.0] — Comprehensive Demonstration Line

### Added

- **Comprehensive Demonstration Line** — new reference example dataset
  in `examples/05_comprehensive_line/`. A 26 km double-track railway
  corridor with:
  - 11 topology nodes, 3 tracks (Up, Down, Siding), 18 track links.
  - 3 passenger stations with 8 platform faces.
  - A 5.0 km twin-bore mountain tunnel with 4 sectional Tunnel
    Ventilation System (TVS) zones on the Up bore and a single
    cross-bore shared resource group.
  - Generic 3-aspect fixed-block signalling: 18 signals, 18 blocks,
    6 interlocking routes.
  - Heterogeneous rolling stock fleet: High-Speed Passenger, Regional
    Commuter, and Heavy Freight with full Davis resistance coefficients
    and multi-point traction and braking curves.
  - 6 service patterns covering express, all-stops, through-freight,
    and overtaking-loop duties.
  - 10 headway analysis cases covering homogeneous, heterogeneous,
    directional, TVS-constrained, and high-precision integration.
  - 5 study scenarios: baseline, block length subdivision, speed
    upgrade, dwell stress, and TVS safety-rule comparison.

  The example demonstrates FORWARD and REVERSE operation, mixed-traffic
  headway, tunnel ventilation restrictions, and scenario comparison in
  a single validated project.

### Fixed

- `TRK_DN` directionality corrected from `REVERSE` to `NOMINAL` so that
  the Down track's physical link orientation (South to North) matches
  the permitted traversal direction. Down-line analyses now resolve
  correctly.
- Down-line signal directionality aligned to match.

### Verified

- All six workbooks of the comprehensive example load with zero
  validation errors.
- All 10 analysis cases resolve to valid headway results.
- The example appears in the Data Import tab's example dropdown.

### Notes

- `05_comprehensive_line` is now the reference multi-scenario example
  for training, testing, and capability demonstration. The existing
  minimal examples (`01`–`04`) remain available for focused single-topic
  use.

---

## [1.0.3] — Template Example Consistency

### Fixed

- The six Excel workbook templates now load with zero validation errors.
  The example rows in the infrastructure, signalling, and scenario
  workbooks referenced identifiers that were not defined elsewhere in the
  example network. These missing definitions have been added, or the
  references removed where a single-resource example is sufficient.
- The INSTRUCTIONS worksheet no longer claims that example rows are
  prefixed with `EXAMPLE_`. The example is a runnable minimal network and
  now documents itself accurately.
- The SignallingSystem worksheet now accepts all five values defined in
  the canonical `SignallingTechnologyType` enum, including
  `ETCS_LEVEL_2_ENGINEERING_MODEL` and
  `CBTC_MOVING_BLOCK_ENGINEERING_MODEL`.
- Cross-reference validation now checks
  `SharedResourceGroups.resource_ids` against defined block and TVS
  resources.

### Added

- 8 regression tests that verify template integrity, ensuring that any
  future change to the schema registry triggers a test failure if the
  templates fall out of alignment.

### Verified

- All six templates from `templates/` load with 0 errors and 0 warnings.
- Test suite: 769 tests passing.

---

## [1.0.2] — Post-Release Fixes (Round 2)

### Fixed

- Download failure in Google Colab: report files are now served through
  an embedded base64 data URI so downloads work without exposing the
  internal Colab runtime hostname. The application continues to run with
  `share=False`.
- Total service duration for the complete line is now displayed in the
  engineering report summary.
- The Speed & Alignment chart now displays the permissible speed envelope
  as a red dashed line, matching the reference report.

### Verified

- All report download formats work in a real Google Colab session.

## [1.0.1] — Post-Release Fixes

### Fixed

- Action buttons: ensured visibility, correct positioning, and correct
  click handler binding for all UI buttons across tabs.
- HTML report preview: figures are now embedded correctly and appear in
  the interactive preview.
- Report download: PDF, HTML, Excel, CSV, JSON, and ZIP package downloads
  now return existing files.
- Data import: corrected a method call to `ScenarioManager` that caused
  `ERR_SIM_FAIL` during custom Excel workbook upload.

## [1.0.0] — Initial Release

### Summary

First formal release of the Railway Headway & Capacity Simulator — a
microscopic railway headway and capacity simulation application with a
Gradio interface running in Google Colab.

### Added

#### Project Foundation (P00)
- Python package architecture with a modular layout.
- Gradio application shell with ten navigation tabs.
- Google Colab launcher notebook.
- pytest test framework.
- Structured exception handling, logging, and centralized configuration.

#### Data Architecture (P01)
- Canonical engineering data models using SI units.
- JSON Schema Draft 2020-12 artifacts for all major data contracts.
- Six standardized Excel workbooks: Infrastructure, Signalling, Rolling
  Stock, Operations, Headway Analysis, and Scenarios.
- Excel import, validation, and canonical conversion.
- SHA-256 hashing of source files and canonical configurations.
- Basic scenario configuration and project ZIP export/import.
- Example datasets covering single-track, double-track, station, and tunnel
  scenarios.

#### Infrastructure (P02)
- Detailed 1D railway network with nodes and physical track links.
- FORWARD and REVERSE route traversal and position mapping.
- Engineering chainage independent of physical route distance.
- Gradient, curvature, speed restriction, switch, station, platform, and
  tunnel geometry.
- Multi-link resource geometry and train-length utilities.
- Infrastructure validation and route profiles.

#### Rolling Stock and Dynamics (P03, P04)
- Multiple rolling stock types with mass, length, and traction models.
- Davis running resistance, Roeckl curvature resistance, and distributed
  gradient resistance.
- Equivalent dynamic mass and longitudinal force balance.
- Service, supervised, and emergency braking models.
- Constant and speed-dependent braking curves.
- Forward traction and backward braking speed profile passes.
- Fixed-step microscopic numerical integration with event localization.
- Train-front and train-rear tracking across multiple links.
- Station stopping, dwell, and departure.
- Unconstrained journey-time calculation.

#### Signalling (P05, P06)
- Common resource management framework with separate physical occupation,
  reservation, locking, release eligibility, and availability.
- Interlocking route setup, locking, and sectional release.
- Generic two-, three-, and four-aspect fixed-block signalling.
- ETCS Level 2 engineering simulation model with RBC movement authority
  and communication delays.
- CBTC moving-block engineering simulation model with localization
  uncertainty and protected train envelope.
- Common movement authority interface shared across signalling systems.

#### Stations, Junctions, and TVS (P07)
- Platform reservation, occupation, and release with rear clearance.
- Residual stationary rear occupation detection.
- Multi-platform allocation and shared station throat handling.
- Junction, merge, diverge, and crossover conflict control.
- Tunnel Ventilation Section resources with one-train-per-section-per-track
  default.
- Shared TVS restrictions across tracks and whole-tunnel restrictions.
- TVS entry authorization with holding points.

#### Headway Analysis (P08)
- Event-derived resource blocking intervals.
- Seven-component blocking-time decomposition.
- Leader–follower conflict detection and analytical temporal shift.
- Microscopic joint-simulation verification.
- Homogeneous and heterogeneous technical headway.
- Directional mixed-traffic headway matrix.
- Controlling bottleneck identification and conflict ranking.
- Blocking-time stairway data for visualization.

#### Multi-Train Operations (P09)
- Simultaneous multi-train microscopic simulation with one shared clock.
- Deterministic event scheduler.
- Timetable, fixed-interval, and mixed-pattern train generation.
- Dispatching policies and train priorities.
- Junction sequencing and queue formation.
- TVS entry waiting and queue tracking.
- Constrained journey time and delay propagation.
- Deadlock detection.

#### Capacity (P10)
- Theoretical homogeneous and mixed-pattern capacity.
- Planning capacity with additive margin or utilization.
- Achieved operational throughput.
- Sustainable capacity search and stability assessment.
- UIC 406-inspired timetable compression and capacity consumption.
- Block-length, signalling, station, and TVS sensitivity analysis.
- Bottleneck migration detection.

#### Stochastic Simulation (P11)
- Eight probability distributions with validated parameters.
- Reproducible Monte Carlo execution with controlled seeds.
- Stochastic dwell, departure readiness, and driving variability.
- Signalling and TVS variability.
- Correlated stochastic variables and common random numbers.
- Statistical summaries, confidence intervals, and reliability criteria.
- Reliability-based capacity.

#### Scenario Management (P12)
- Immutable baseline protection.
- Scenario creation, duplication, and inheritance.
- Explicit parameter overrides with precedence rules.
- Effective configuration generation and hashing.
- Scenario validation and comparison.
- Result association with effective configuration hash.

#### Visualization (P13)
- Interactive Plotly charts for Gradio integration.
- Static figure export for reports.
- Speed, gradient, and curvature diagrams.
- Time–distance diagrams.
- Blocking-time stairway and seven-component charts.
- Mixed-traffic headway matrix heatmaps.
- Station, platform, and TVS occupation diagrams.
- Capacity sensitivity, stochastic distributions, and scenario comparison
  charts.
- FORWARD and REVERSE direction visualization.

#### Engineering Reporting (P14)
- Professional engineering report generator matching the reference
  document style.
- Executive KPI dashboard.
- Eighteen report sections covering all engineering domains.
- Rule-based engineering recommendations.
- PDF, HTML, Excel, CSV, and JSON export.
- Complete report package.
- Full calculation provenance and auditability.

#### Complete Application (P15)
- Full Gradio interface with ten functional tabs.
- **Running direction selector: FORWARD / REVERSE.**
- Background simulation execution with progress and cancellation.
- File upload and download management.
- Session state management.
- Google Colab launcher.
- End-to-end workflow verification.

### Engineering Constraints Maintained

- No hardcoded reference report values.
- No forward-only assumptions.
- No silent substitution of simplified models as certified systems.
- No baseline mutation.
- Full traceability of every KPI.

### Known Limitations

See `docs/KNOWN_LIMITATIONS.md` for the complete list.

### Notes

This is an engineering simulation tool for headway and capacity assessment.
It does not constitute a certified signalling safety system, and the ETCS
Level 2 and CBTC models are engineering approximations unless independently
verified against a specific specification.

---

## [1.0.0] - Milestone P15 (Final Milestone & Production Release)

### Added
- **Complete Ten-Tab Interactive Gradio User Interface (`headway.ui`):**
  - **Tab 1: Project Dashboard (`headway.ui.tab_dashboard`):** Project metadata, ID, dataset status, microscopic headline KPIs, live system diagnostics, and quick navigation actions.
  - **Tab 2: Data Import (`headway.ui.tab_data_import`):** Upload manager for 6 Excel workbooks, project ZIP archives, verified example project loader (4 official datasets), and template package exporter.
  - **Tab 3: Data Validation (`headway.ui.tab_validation`):** Simulation readiness indicator, severity filterable findings table (CRITICAL, ERROR, WARNING, INFO), and Excel findings report export.
  - **Tab 4: Infrastructure Explorer (`headway.ui.tab_infrastructure`):** Interactive Plotly network schematic, vertical gradient profile, FORWARD / REVERSE coordinate orientation toggle, and infrastructure registers.
  - **Tab 5: Rolling Stock & Signalling (`headway.ui.tab_rolling_stock_signalling`):** Microscopic physics inspector, tractive effort vs velocity curves, Davis train resistance, aspect progressions, and signals register.
  - **Tab 6: Services & Operations (`headway.ui.tab_operations`):** Commercial service pattern inspector, route link sequences, platform stopping schedules, dwell durations, and traversal schematic.
  - **Tab 7: Scenario Manager (`headway.ui.tab_scenarios`):** Immutable baseline scenario protection, branching/cloning/deletion, TVS evacuation policies, stochastic settings, and parameter diff tables.
  - **Tab 8: Simulation Control (`headway.ui.tab_simulation`):** **MANDATORY explicit FORWARD / REVERSE running direction selector**, numerical step size, margins, pre-simulation summary, background execution, progress reporting, and user cancellation.
  - **Tab 9: Results & Comparison (`headway.ui.tab_results`):** Prominent direction banner, executive KPI cards, 10 interactive Plotly chart views (speed, blocking stairway, 7-component, platforms, mixed-traffic, TVS, sensitivity, Monte Carlo, scenario comparison, bottleneck migration), and Excel/JSON result exporters.
  - **Tab 10: Reports & Export (`headway.ui.tab_reports`):** Assessment type dropdown, section selection toggles, publication-grade interactive HTML preview, multi-format deliverable downloads (PDF, Excel, CSVs, JSON, complete Assessment ZIP), and session state backup/restoration.
- **Mandatory Explicit FORWARD / REVERSE Running Direction Integration (`headway.ui.direction_selector`):**
  - Enforced mandatory selection of running direction before simulation execution.
  - Topological corridor validation rejecting simulation runs that conflict with track link directionality.
  - Full propagation of directional parameters to physics integration, headway solver, blocking stairway, and reports.
- **Asynchronous Non-Blocking Execution Manager (`headway.ui.background_executor`, `headway.ui.progress`):**
  - ThreadPool background executor executing microscopic simulations without freezing the Gradio UI.
  - Thread-safe cancellation token allowing instant user abort of ongoing simulation tasks.
  - Monotonic progress tracking with elapsed time, estimated remaining time, and stage logging.
- **Professional Engineering Error Boundaries (`headway.ui.error_handling`):**
  - Translation of internal exceptions into structured, actionable railway engineering feedback cards.
  - Complete suppression of raw unformatted Python tracebacks in user-facing components.
- **Google Colab Launcher Notebook (`colab/Railway_Headway_Simulator.ipynb`):**
  - Environment detection and hardware resource verification (CPU/RAM).
  - Dependency installation and official example dataset discovery.
  - In-line Gradio app launching with `share=False` default security compliance.
- **Comprehensive Verification Test Suites:**
  - `tests/unit/test_ui_benchmarks.py`: Full verification across all 40 UI benchmarks (`P15-B001` through `P15-B040`).
  - `tests/unit/test_ui_negative.py`: Negative testing verifying error boundaries without raw tracebacks.
  - `tests/integration/test_ui_e2e.py`: End-to-end integration workflows (`P15-E2E-001` to `P15-E2E-025`) across all example datasets.

---

## [0.1.0-dev] - Milestone P14 (Current Milestone)

### Added
- **Canonical Report Data Models & Configuration (`headway.reporting.report_models`, `headway.reporting.report_config`):**
  - Canonical `ReportDocument` container maintaining report metadata, executive KPIs, rolling stock parameters, infrastructure properties, bottleneck diagnosis, 18 standard engineering sections, figures, recommendations, and audit events.
  - Immutable headline KPI container (`ExecutiveKpis`) exposing technical headway (s and min), theoretical capacity (tph), planning capacity (tph), controlling bottleneck ID, type, and physical location.
  - Structured engineering metadata (`ReportMetadata`) with run ID, scenario ID, project ID, generation timestamp, software version, input configuration hash, and validation status.
  - Comprehensive configuration model (`ReportConfig`) supporting report types (FULL_ASSESSMENT, EXECUTIVE_SUMMARY, TECHNICAL_APPENDIX, DIRECTIONAL_ASSESSMENT), paper sizes (A4, LETTER), orientations (PORTRAIT, LANDSCAPE), section selection toggles, and formatting thresholds.
- **Deterministic Rule-Based Recommendation Engine (`headway.reporting.recommendations`):**
  - Six deterministic engineering recommendation rules (`RecommendationEngine`):
    1. Residual rear fouling: identifies station throat block clearance delays and recommends clearing point repositioning or berth adjustments.
    2. Long signal blocks: identifies open-line blocks exceeding 1200 m with occupation > 60 s and recommends intermediate block section splitting.
    3. Platform dwell bottleneck: detects platform dwell dominating line headway and recommends dual-berth operation or automated passenger management.
    4. Junction sectional release: detects interlocking approach locking and recommends intermediate route release sections.
    5. TVS single-train holding: detects tunnel ventilation headway constraints and recommends intermediate TVS section dividing.
    6. Stochastic operational delay buffering: evaluates P95 vs deterministic spread and recommends timetable planning margins.
  - Purely deterministic logic grounded strictly in microscopic simulation results; no unsupported or generative AI technical claims.
- **18-Section Automated Report Assembly Engine (`headway.reporting.report_assembly`):**
  - `ReportAssembler` assembling all 18 standard engineering sections directly from `SimulationResultPackage` without recalculating dynamics or headway:
    - Section 1: Executive Summary & Headline KPIs (4 KPI dashboard cards).
    - Section 2: Speed Profile, Gradient and Alignment Curvature (3-panel composite).
    - Section 3: Blocking-Time Stairway Diagram.
    - Section 4: Seven-Component Blocking Breakdown (stacked chart & reconciliation).
    - Section 5: Pairwise Headway Route-Conflict Ranking Table.
    - Section 6: Longest Individual Resource Occupations Table.
    - Section 7: Station Resource and Platform Track Occupation.
    - Section 8: Mixed-Traffic Directional Headway Matrix & Heatmap.
    - Section 9: Station Stopping, Dwell and Multi-Platform Allocation Table.
    - Section 10: Constrained Block-Length Sensitivity Analysis.
    - Section 11: Detailed Resource Occupation Timing Breakdown Table.
    - Section 12: Resource Geometry Provenance & Baseline Integrity Table.
    - Section 13: Assumptions, Methodology and Signalling Configuration Audit.
    - Section 14: Tunnel Ventilation System (TVS) Headway Assessment.
    - Section 15: Multi-Train Operational Assessment & Capacity Stability.
    - Section 16: Stochastic Headway & Operational Reliability (P90, P95, P99).
    - Section 17: Scenario Comparison & Capacity Improvement.
    - Section 18: Verification, Methodological Limits and Conclusions/Recommendations.
  - Transparent omission disclosure: unexecuted optional subsystems are retained with clear not-applicable notices rather than silently omitted.
  - Strict directional banner compliance: explicit `Running Direction: FORWARD` or `Running Direction: REVERSE` banner rendered prominently across all sections.
- **Publication-Grade HTML5 Renderer (`headway.reporting.html_renderer`):**
  - `HtmlReportRenderer` generating standalone publication-grade HTML matching the reference engineering report.
  - Embedded CSS with dark navy headers (`#1B365D`), light gray background (`#F8F9FA`), KPI dashboard cards, zebra-striped tables with red highlighting on controlling bottlenecks, callout boxes, and print `@media print` rules for A4 pagination.
- **Formal A4 Portrait PDF Renderer (`headway.reporting.pdf_renderer`):**
  - `PdfReportRenderer` utilizing ReportLab for formal engineering deliverable generation in A4 portrait format.
  - Numbered canvas with running header, title, date, running direction, page numbering (`Page X of Y`), KPI summary cards, embedded charts, styled engineering tables, and audit metadata.
- **Multi-Tab OOXML Excel Exporter (`headway.reporting.excel_export`):**
  - `ExcelReportExporter` generating multi-sheet `.xlsx` workbooks.
  - `Executive_Summary` tab with project metadata, headline KPIs, rolling stock parameters, and infrastructure properties.
  - `RECOMMENDATIONS` tab tabulating engineering interventions with rationale.
  - Dedicated worksheets for individual engineering tables with dark navy headers, bold text, freeze panes, auto-fitted column widths, and red highlighting on controlling rows.
- **Tabular CSV & JSON Exporters (`headway.reporting.csv_export`, `headway.reporting.json_export`):**
  - `CsvReportExporter` exporting individual CSV files for all applicable result tables.
  - `JsonReportExporter` serializing `ReportDocument` into versioned, schema-compliant JSON format.
- **Comprehensive Report Package Exporter (`headway.reporting.report_package`):**
  - `ReportPackageExporter` bundling HTML, PDF, Excel, CSVs, JSON, and SHA-256 metadata manifest into a consolidated ZIP assessment archive.
- **Report Validation & Audit Engine (`headway.reporting.report_validation`):**
  - `ReportValidator` enforcing criteria P14-RPT-VAL-001 through P14-RPT-VAL-008.
  - Mathematical capacity verification ($C = 3600 / H$).
  - Reconciliation between Executive KPIs and detailed conflict ranking tables.
  - Blocking duration component sum check ($t_1..t_7 = t_{\mathrm{total}}$).
  - Silent omission prevention and configuration hash integrity verification.

### Verification
- **Engineering Benchmarks:**
  - 35 mandatory benchmarks (`P14-B001` through `P14-B035`) verified in `tests/engineering/test_report_benchmarks.py`.
- **Negative & Integration Test Suites:**
  - 9 negative tests verifying formula mismatches, KPI discrepancies, hash mismatches, and omission detection in `tests/unit/test_report_negative.py`.
  - 3 end-to-end integration tests verifying cross-format rendering, ZIP packaging, and reverse-direction integrity in `tests/integration/test_report_integration.py`.
- **Regression:**
  - 693 total tests passing across all milestones (P01 through P14) with zero regressions.

---

## [0.1.0-dev] - Milestone P13

### Added
- **Canonical Simulation Result Architecture (`headway.reporting.result_models`):**
  - Authoritative result package container (`SimulationResultPackage`) consolidating microscopic train trajectories, speed envelopes, alignment profiles, blocking intervals, technical headway results, mixed-traffic matrices, platform occupations, TVS occupations, sensitivity studies, stochastic summaries, and scenario comparison reports.
  - Frozen, immutable display and provenance record models (`PlatformOccupationRecord`, `StationStopRecord`, `ConflictRankingRecord`, `ResourceTimingRecord`, `ResourceProvenanceRecord`).
  - Zero engineering recalculation guarantee: visualizers read directly from upstream simulation results without re-integrating train dynamics or recomputing blocking times.
  - Explicit running direction field (`RunningDirection`) on all visualization models and records.
- **Result Validation & Diagnostic Engine (`headway.reporting.result_validation`):**
  - Comprehensive pre-chart validation engine (`ResultValidator`, `ResultValidationReport`, `ResultDiagnostic`).
  - Structured diagnostic error codes (`MISSING_IDENTITY`, `INVALID_DIRECTION`, `EMPTY_TRAJECTORY`, `NON_MONOTONIC_TIME`, `NON_MONOTONIC_DISTANCE`, `NON_FINITE_VALUE`, `INVALID_INTERVAL`, `INVALID_HEADWAY`, `INVALID_MATRIX`, `DIRECTION_MISMATCH`, `EMPTY_RESOURCE_LIST`, `MISSING_DATASET`).
  - Strict inspection of physical coordinates, temporal monotonicity, non-finite values (NaN/Inf), and negative speeds.
- **Standardized Chart Themes & Engineering Styling (`headway.reporting.chart_theme`):**
  - Professional railway engineering palette (`ChartColors`: navy, blue, teal, green, amber, red).
  - Explicit physical units on all axes (m, km, km/h, m/s, s, ‰, 1/m).
  - Prominent running direction banners (`Running Direction: FORWARD` / `REVERSE`).
  - Distinct highlights for controlling resources, critical blocks, and bottleneck shifts.
  - Dual theme support: interactive Plotly figures and publication-ready Matplotlib figures.
- **Direction-Aware Visualization Data Adapters (`headway.reporting.visualization_adapters`):**
  - Intelligent trajectory downsampling preserving mode changes, velocity extrema, and boundary events.
  - Directional chainage alignment (route vs physical chainage).
  - Gradient profile adaptation with sign inversion in `REVERSE` running direction (+15‰ uphill becomes -15‰ downhill).
  - Curvature profile adaptation calculating reciprocal curvature ($1/R$).
  - Extraction adapters for conflict ranking, longest occupation, and 7-component timing.
- **Microscopic Speed, Gradient & Curvature Visualization (`headway.reporting.charts_speed`):**
  - Detailed speed profile diagrams (`create_speed_distance_figure`).
  - Stepped permissible civil and signalling speed envelopes.
  - Station platform stop markers and dwell zones.
  - Track alignment profiles (`create_gradient_profile_figure`, `create_curvature_profile_figure`).
  - Stacked 3-panel track alignment composite figure (`create_track_alignment_combined_figure`).
- **Blocking-Time Stairway & Seven-Component Stacked Charts (`headway.reporting.charts_blocking`):**
  - Microscopic blocking-time stairway diagrams (`create_blocking_stairway_figure`) rendering leader and follower blocking intervals with technical minimum headway shift $H$.
  - Seven-component decomposition stacked bar charts (`create_seven_component_figure`) tabulating setup $t_1$, approach $t_2$, running $t_3$, dwell $t_4$, geometric clearance $t_5$, residual rear $t_6$, and release $t_7$.
  - Sub-millisecond mathematical duration reconciliation verification.
- **Operational Time-Distance Diagrams & Mixed-Traffic Heatmaps (`headway.reporting.charts_headway`):**
  - Multi-train time-distance operational trajectories (`create_time_distance_figure`) with station locations and dwell intervals.
  - Bidirectional and opposing-direction train trajectory rendering.
  - Mixed-traffic minimum headway matrix heatmaps (`create_mixed_traffic_heatmap`) with values, color coding, and controlling bottleneck labels.
- **Station Platform Track Occupation & TVS Diagrams (`headway.reporting.charts_station`, `headway.reporting.charts_tvs`):**
  - Platform track occupation timeline diagrams (`create_platform_occupation_figure`) showing train arrival, dwell, departure, and clearance.
  - Platform residual rear occupation visualization highlighting upstream block fouling.
  - TVS section occupancy timeline diagrams (`create_tvs_occupation_figure`) verifying single-train occupancy rule.
  - Signalling vs TVS minimum headway comparison diagrams (`create_tvs_comparison_figure`).
- **Multi-Train Capacity & Stochastic Distribution Charts (`headway.reporting.charts_capacity`, `headway.reporting.charts_stochastic`):**
  - Two-panel block length sensitivity figures (`create_block_sensitivity_figure`).
  - Capacity saturation curves with queue development and stability boundaries (`create_capacity_saturation_figure`).
  - Monte Carlo frequency histograms with mean and percentile reference lines (`create_stochastic_histogram_figure`).
  - Point estimates with confidence interval error bars (`create_confidence_interval_figure`).
- **Scenario Comparison & Bottleneck Migration Diagrams (`headway.reporting.charts_scenario`):**
  - Scenario KPI grouped bar charts (`create_scenario_kpi_comparison_figure`) with absolute values and percentage deltas.
  - Bottleneck migration plots (`create_bottleneck_migration_figure`) tracing governing resource movement.
- **Standardized Engineering Tables & Multi-Format Exporters (`headway.reporting.tables`, `headway.reporting.export_static`):**
  - Tabulation utilities for conflict ranking, longest occupation, station stopping, 7-component timing, infrastructure provenance, mixed-traffic matrices, and scenario comparisons.
  - Export capabilities for CSV, Excel OOXML (`.xlsx`), JSON, and HTML.
  - Headless static figure export (`StaticFigureExporter`, `export_figure_headless`, `export_matplotlib_figure`) supporting PNG, SVG, PDF, and high-DPI rendering with automatic headless fallback.
- **Verification & Benchmark Coverage:**
  - 35 mandatory benchmarks (`P13-B001` through `P13-B035`) verified in `tests/engineering/test_visualization_benchmarks.py`.
  - 17 negative tests in `tests/unit/test_visualization_negative.py`.
  - 4 end-to-end integration workflows in `tests/integration/test_visualization_integration.py`.
  - Full suite expanded to 646 passing tests (100% pass rate).

---

## [0.1.0-dev] - Milestone P12

### Added
- **Scenario Identity & Metadata (`headway.scenarios.scenario_models`):**
  - Standardized scenario lifecycle metadata: `SCENARIO_ID`, `SCENARIO_NAME`, `DESCRIPTION`, `BASE_SCENARIO_ID`, `STATUS` (`DRAFT`, `ACTIVE`, `ARCHIVED`), `CREATION_DATE`, `LAST_MODIFIED_DATE`, tags, and user metadata.
  - Immutable baseline scenario (`BASELINE`) guaranteed to be read-only and never modified or deleted.
  - Complete scenario isolation: scenarios are represented as isolated deltas from baseline or parent, preventing state contamination across variants.
  - Explicit override schema (`ExplicitOverride`) supporting target dataset domains (`infrastructure`, `signalling`, `rolling_stock`, `operations`, `analysis`, `stochastic`), target object IDs, dot-notation parameter paths, override actions (`REPLACE`, `ADD`, `REMOVE`), typing, units, and engineering rationales.
- **Override Navigation & In-Place Application (`headway.scenarios.overrides`):**
  - Recursive nested dictionary/list path traversal with dot-notation navigation (`OverrideNavigator`).
  - Strict type casting and validation (`cast_override_value`) preventing type drift.
  - Multi-collection entity ID lookup across nodes, track links, stations, platforms, TVS sections, train types, and routes.
  - Support for `GLOBAL`, `PROJECT`, and `ROOT` object targets for global project parameters and stochastic configurations.
- **Effective Configuration Generation & Caching (`headway.scenarios.effective_config`):**
  - Multi-level scenario inheritance resolution supporting parent-child chains of arbitrary depth ($\ge 3$ levels).
  - Precedence ordering: `Baseline` $\rightarrow$ `Parent` $\rightarrow$ `Child` $\rightarrow$ `Grandchild`.
  - Same-level conflict detection raising `ConflictingOverrideError` on conflicting parameter assignments.
  - Circular inheritance cycle detection raising `CircularInheritanceError` on direct, multi-level, or self-referential cycles.
  - Deep-copy isolated configuration generation ensuring no shared mutable state.
  - Deterministic SHA-256 hash calculation (`calculate_effective_hash`) invariant under dictionary key ordering.
  - Config generator caching keyed by effective scenario hash with automated invalidation.
- **Scenario & Configuration Validation Engine (`headway.scenarios.scenario_validation`):**
  - Pre-execution scenario validation checking domain existence, target object existence, parameter path validity, and physical engineering bounds.
  - Effective configuration network consistency checks: positive link lengths, undefined node reference detection, platform offset host link bounds, route node continuity, and TVS single-occupancy invariant enforcement.
  - Clear severity separation (`CRITICAL`, `ERROR`, `WARNING`, `INFO`), blocking simulation execution upon presence of critical findings.
- **Pre-Configured Engineering Scenario Templates (`headway.scenarios.templates`):**
  - Standardized factory methods for railway engineering studies:
    - Baseline reference scenario (`create_baseline_scenario`)
    - Signalling comparison scenario (`create_signalling_comparison_scenario`)
    - Block length sensitivity scenario (`create_block_sensitivity_scenario`)
    - Station dwell and platform optimization scenario (`create_station_optimization_scenario`)
    - TVS ventilation operational policy scenarios (`create_tvs_policy_scenario`: `TVS_PER_TRACK`, `TVS_SHARED`, `WHOLE_TUNNEL`)
    - Stochastic Monte Carlo simulation scenario (`create_stochastic_scenario`)
    - Operational disruption and incident scenario (`create_disruption_scenario`)
- **Simulation Result Association & Invalidation (`headway.scenarios.result_association`):**
  - Execution run registry (`ScenarioResultRegistry`) storing runs with unique `RUN_ID`, scenario ID, effective configuration hash, timestamps, parameters, metrics, and artifact references.
  - Automated staleness detection: modifying any override or running direction updates the scenario effective hash and automatically marks prior simulation runs as `STALE`.
  - Multi-run history preservation preventing silent overwrite of engineering results.
- **Scenario Comparison Engine (`headway.scenarios.scenario_comparison`):**
  - Multi-scenario comparative analytics (`ScenarioComparisonEngine`, `ScenarioComparisonReport`).
  - Automated parameter diffing tabulating baseline values alongside scenario values.
  - Metric delta calculations: absolute changes, percentage changes, and directional improvement flags (`is_improvement`).
  - Running direction compatibility checks flagging directional mismatches (e.g. comparing FORWARD vs REVERSE).
  - Bottleneck migration analysis identifying shifts in critical infrastructure constraints between scenarios.
- **Scenario Manager Facade (`headway.scenarios.scenario_manager`):**
  - Unified central coordinator (`ScenarioManager`) managing the complete scenario lifecycle: creation, duplication, renaming, deletion, archiving, override editing, direction setting, validation, simulation registration, comparison, and JSON export.
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - Mandatory engineering benchmarks P12-B001 to P12-B028 covering baseline immutability, inheritance precedence, cycle rejection, hash stability, validation, templates, comparison analytics, bottleneck shifts, result invalidation, and deterministic reproducibility.
  - 19 negative unit tests verifying baseline protections, circular inheritance, conflicting overrides, out-of-bounds values, invalid paths, and TVS occupancy invariants.
  - 5 end-to-end integration tests verifying multi-level inheritance ($\ge 3$ levels), signalling upgrade studies, block sensitivity matrices, directional analysis, and result invalidation.
  - Complete regression test suite passing with 0 failures (590 total passing tests).

---

## [0.1.0-dev] - Milestone P11

### Added
- **Stochastic Variable Definitions & Disruptions (`headway.analysis.random_variables`):**
  - Standardized schema for configurable stochastic variables with target object types, parameter identifiers, units, bounds, and correlation groups.
  - Granular sampling scopes: `PER_REPLICATION`, `PER_TRAIN`, `PER_STATION_STOP`, `PER_RESOURCE_EVENT`, `PER_COMMUNICATION_EVENT`, and `PER_TIME_WINDOW`.
  - Operational disruptions: temporary speed restrictions (TSR), extended station dwell, delayed route setting, temporary platform unavailability, TVS delays, communication latency, and traction reduction.
- **Probability Distribution Engine (`headway.analysis.distributions`):**
  - Fully validated continuous and discrete distributions: Normal, Truncated Normal, Lognormal, Uniform, Triangular, Exponential, Empirical Discrete, and Empirical Continuous.
  - Strict parameter validation (positive std/scale, monotonic bounds/CDF, unit probability sums).
  - Exact analytical moments (mean, variance) and PPF quantile functions.
- **RNG, Seed Management & Common Random Numbers (`headway.analysis.stochastic`):**
  - Modern NumPy `default_rng` generator architecture utilizing PCG64 bit generators.
  - `MasterSeedManager` generating deterministic child streams per replication via `SeedSequence.spawn()`.
  - `CorrelationGroup` managing correlated random variables via Gaussian copula, positive semi-definite matrix validation, and Cholesky decomposition.
  - `CommonRandomNumbersManager` providing synchronized random draws across scenario comparisons for variance reduction.
  - `StochasticParameterSampler` enforcing scope caching and bounding.
- **Statistical Summary & Confidence Intervals (`headway.analysis.statistics`):**
  - Non-rounded statistical summaries: count, mean, median, sample std, min, max, P5, P50, P90, P95, P99 using linear quantile interpolation.
  - Student's t-distribution confidence intervals for sample means.
  - Wilson score confidence intervals for binomial proportions (punctuality).
- **Operational Reliability Assessment (`headway.analysis.reliability`):**
  - User-configurable `ReliabilityCriterion` thresholds (punctuality %, mean delay, P95 delay, TVS waiting, max queue).
  - Multi-criteria replication evaluator with Wilson score CI and diagnostic summary generation.
- **Monte Carlo Simulation Manager (`headway.analysis.monte_carlo`):**
  - Isolated replication runner executing the microscopic multi-train engine (`MultiTrainSimulator`) without state leakage.
  - Deepcopy cloning ensuring deterministic baseline parameter immutability.
  - Stochastic parameter application across dwell, departure readiness, traction utilization, braking utilization, and TVS release timers.
  - Progress callbacks, cancellation tokens, and non-fatal replication failure recording.
  - Statistical aggregation across headways, journey times, delays, TVS queues, and throughputs.
- **Reliability-Based Capacity Calculator (`headway.analysis.stochastic_capacity`):**
  - Candidate demand rate sweep testing sustainable capacity under stochastic operational variability.
  - Highest reliable rate identification satisfying all configured reliability criteria.
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - Numerical Benchmarks A (Uniform distribution mean 15.0s, var 8.3333 s^2), B (Binomial punctuality 95/100 = 0.95), C (Delay sample mean 30.0s, std 15.8114s), and D (TVS waiting mean 24.0s, wait prob 60.0%).
  - Mandatory engineering benchmarks P11-B001 to P11-B038 covering schema validation, distributions, RNG reproducibility, TVS single-train occupancy invariants, and bidirectional operations.
  - 23 negative unit tests verifying parameter boundaries and error handling.
  - 7 end-to-end integration tests verifying FORWARD, REVERSE, opposing-direction simultaneous trains, TVS queueing, disruptions, CRN synchronization, and reliability-based capacity calculation.
  - Zero regression across all prior milestones (538 total passing tests).

---

## [0.1.0-dev] - Milestone P10

### Added
- **Theoretical and Planning Capacity Engine (`headway.analysis.capacity`):**
  - Ideal homogeneous theoretical capacity calculation ($C = 3600 / H$).
  - Additive planning margin method ($H_{\mathrm{plan}} = H_{\mathrm{technical}} + M$, $C_{\mathrm{plan}} = 3600 / H_{\mathrm{plan}}$).
  - Target utilization method ($C_{\mathrm{plan}} = U \cdot C_{\mathrm{theoretical}}$).
  - Repeated mixed-traffic cycle capacity with wrap-around pair ($T_{\mathrm{cycle}} = \sum_{k=1}^{N-1} H(s_k, s_{k+1}) + H(s_N, s_1)$, $C = 3600N / T_{\mathrm{cycle}}$).
  - Complete directional segregation supporting both `RunningDirection.FORWARD` and `RunningDirection.REVERSE`.
- **Operational Throughput Engine (`headway.analysis.throughput`):**
  - Observation window partitioning separating warm-up, active measurement window, and cool-down periods.
  - Completed trip counting and spatial boundary screenline crossing counting.
  - Throughput calculation $Q = N_{\mathrm{counted}} / (T_{\mathrm{measurement}} / 3600)$.
- **Operational Stability Evaluation (`headway.analysis.stability`):**
  - Four-state classification: `STABLE`, `METASTABLE`, `UNSTABLE`, and `COLLAPSED`.
  - Linear regression delay growth slope calculation ($s\text{ delay increase per dispatched train}$).
  - Multi-train queue growth tracking, completion ratio enforcement, and deadlock detection.
  - Distinction between technical headway capacity and sustainable operational capacity.
- **Capacity Saturation Search Engine (`headway.analysis.saturation`):**
  - Step-wise demand rate scanning across candidate rates.
  - Binary bisection search converging to maximum sustainable operational capacity within specified tolerance.
- **Resource Utilization Analysis (`headway.analysis.resource_utilization`):**
  - Rigorous differentiation between physical occupation time and blocking/reservation time.
  - Overlapping reservation interval merging preventing artificial $> 100\%$ utilization.
  - Directional attribution: FORWARD vs REVERSE blocking time.
  - Resource categories: track blocks, station platforms, interlocking switches, TVS zones, and shared groups.
- **Timetable Compression & UIC 406-Inspired Capacity Consumption (`headway.analysis.timetable_compression` & `headway.analysis.capacity_consumption`):**
  - Train path stairway extraction and chronological compression up to safety buffer margins.
  - Preservation of train running times, dynamic profiles, and station dwell durations.
  - Capacity consumption calculation $K = (T_{\mathrm{compressed}} + T_{\mathrm{supplement}}) / T_{\mathrm{analysis}}$.
  - Standard UIC 406 methodology disclaimer string enforcement.
- **Bottleneck Diagnostics & Migration Tracking (`headway.analysis.bottleneck_migration`):**
  - Multi-criteria bottleneck ranking based on limiting headway, blocking utilization, and accumulated delay.
  - Bottleneck migration tracking across scenario modifications.
  - Diminishing returns ratio calculation and diagnostic engineering commentary.
- **Sensitivity Analysis Framework (`headway.analysis.sensitivity`):**
  - Baseline immutability guarantee preventing in-place parameter corruption.
  - Full physical recalculation principle strictly prohibiting proportional scaling shortcuts.
  - Sensitivity sweeps: block length, signalling technology (2/3/4 aspect, ETCS L2, CBTC), station dwell, parallel platform assignment, and TVS parameters.
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - Analytical benchmarks BENCH-P10-001 through BENCH-P10-006 (exact analytical values).
  - Operational benchmarks P10-B007 through P10-B032 (26 comprehensive benchmarks).
  - 35 unit negative tests covering validation, edge cases, and immutability invariants.
  - 5 end-to-end integration tests connecting multi-train simulation, headway solving, capacity analysis, UIC 406 compression, and sensitivity analysis.
  - Full test suite passing: 466 tests in 9.4s.

---

## [0.1.0-dev] - Milestone P09

### Added
- **Simultaneous Multi-Train Microscopic Simulator (`headway.simulation.multi_train_engine`):**
  - Shared multi-train simulation clock and discrete-time event stepper advancing all active trains simultaneously under unified signalling/resource state.
  - Continuous train-front and train-rear tracking ($s_{\mathrm{rear}} = s_{\mathrm{front}} - L_{\mathrm{train}}$) across physical links without independent trajectory shifting.
  - Force balance and distributed resistance integration based on P04 physics (`ForceBalanceEngine` & `DistributedResistanceEngine`).
  - Speed enforcement against line limits, dynamic service braking deceleration profiles, and movement authorities.
  - Complete support for `RunningDirection.FORWARD` and `RunningDirection.REVERSE` railway operations.
- **Train Service Instances & Generation (`headway.simulation.service_instance`):**
  - `ServiceType` definition linking rolling stock, route, stops, priority, and directionality.
  - `TrainServiceInstance` tracking microscopic dynamics, operational state machines, cumulative and primary delays, and boundary events.
  - `TrainGenerator` supporting single, pairwise, fixed-interval ($t_n = t_0 + nH$), repeated homogeneous, repeated mixed-traffic, and timetable generation.
- **Origin Queue & Dispatching Engine (`headway.simulation.dispatching`):**
  - `OriginDepartureQueue` managing pending departures at route origin links.
  - Four dispatching policies: `FIRST_COME_FIRST_SERVED`, `TIMETABLE_ORDER`, `PRIORITY_BASED`, and `FIXED_SEQUENCE`.
  - Deterministic tie-breaking on identical timestamps and safety priority gating against occupied entry blocks.
  - Starvation warning emission when train waiting times exceed configured thresholds.
  - Departure delay calculation: $D_{\mathrm{departure}} = t_{\mathrm{actual}} - t_{\mathrm{requested}}$.
- **Operational Signalling, Station & TVS Integrations:**
  - Common movement authority interface across Fixed-Block (P05), ETCS Level 2 (P06), and CBTC Moving-Block (P06).
  - Station stops with deterministic dwell times, platform entry locking, and rear-clearance-based release delay timers.
  - Multi-platform allocation with fallback alternatives (`PREFERRED_WITH_ALTERNATIVES`, `EARLIEST_FEASIBLE`).
  - Junction interlocking route sequencing, route locking, and release.
  - TVS entry authorization, protection holding points, complete rear clearance, shared group exclusivity, and queue tracking (`TVSQueueTracker`).
- **Deadlock Detection & Graph Analysis (`headway.simulation.deadlock`):**
  - Directed wait-for dependency graph construction (`build_wait_graph`).
  - Cycle detection using Tarjan's algorithm / DFS finding circular resource waits.
  - Single-track opposing head-on deadlock detection (`detect_opposing_head_on_deadlock`).
  - Structured deadlock reporting (`DeadlockReport`) and optional simulation termination (`DeadlockError`).
- **Journey-Time & Delay Analysis (`headway.analysis.journey_time` & `headway.analysis.delays`):**
  - Additive journey-time decomposition ($T_{\mathrm{operational}} = T_{\mathrm{unconstrained}} + \sum D_k$): moving time, planned dwell, dwell extension, TVS waiting, junction waiting, platform waiting, signalling waiting, and braking/reacceleration losses.
  - Schedule delay attribution ($D = t_{\mathrm{actual}} - t_{\mathrm{scheduled}}$) with primary and secondary delay separation.
  - Operational KPIs calculation (`OperationalKPIs`): requested, dispatched, and completed trains, punctuality percentage, delay statistics, and departure sequences.
- **Time-Distance Dataset Export (`headway.simulation.time_distance`):**
  - `MultiTrainTimeDistanceDataset` storing high-resolution time-distance points for all active trains.
  - Preserved route identity, chainage, speed, acceleration, and operational state for downstream visualization (P13).
  - DataFrame export utility (`to_dataframe`).
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - 35 mandatory benchmarks (P09-B001 through P09-B035) plus Numerical Benchmarks A–D (39 engineering tests in `test_multi_train_benchmarks.py`).
  - 10 unit negative tests for error handling, parameter validation, and deadlocks (`test_multi_train_negative.py`).
  - 3 integration tests covering end-to-end multi-train multi-station corridors, dispatching policies, and bidirectional traversals (`test_multi_train_integration.py`).

---

## [0.1.0-dev] - Milestone P08

### Added
- **Blocking-Time Analysis & Seven-Component Decomposition (`headway.analysis.blocking_time`):**
  - Standardized half-open resource blocking interval model $B = [t_{\mathrm{start}}, t_{\mathrm{end}})$.
  - Seven non-overlapping additive components: Setup ($t_1$), Approach ($t_2$), Running ($t_3$), Dwell ($t_4$), Geometric Clearance ($t_5$), Residual Rear ($t_6$), and Release ($t_7$).
  - Additive reconciliation ($T_{\mathrm{blocking}} = \sum_{k=1}^7 t_k$) with discrepancy and gap reporting.
  - Event-derived and usage-record-derived timeline builders (`BlockingTimeline`).
- **Resource Conflict Detection (`headway.analysis.conflict_detection`):**
  - `ConflictDetector` evaluating ordered leader–follower incompatible resource pairs.
  - Conflict classifications: `IDENTICAL_RESOURCE`, `SHARED_CONFLICT_GROUP`, `INTERLOCKING_CONFLICT`, `STATION_PLATFORM_CONFLICT`, `RESIDUAL_REAR_CONFLICT`, `WHOLE_TUNNEL_CONFLICT`.
  - Analytical temporal shift calculation: $H_{u,v} = t_{\mathrm{leader-release}, u} - t_{\mathrm{follower-start}, v} + \text{margin}$.
- **Bottlenecks & Slack Margins (`headway.analysis.bottlenecks`):**
  - Slack calculation ($S_k = H_{\min} - H_k$) and controlling bottleneck detection ($S_k \le \text{tolerance}$).
  - Bottleneck categorization: `OPEN_LINE_BLOCK`, `STATION_APPROACH`, `PLATFORM`, `RESIDUAL_REAR_OCCUPATION`, `JUNCTION_MERGE`, `JUNCTION_CROSSOVER`, `INTERLOCKING_ROUTE`, `TVS_SECTION`, `SHARED_TVS_GROUP`, `WHOLE_TUNNEL`.
  - Conflict ranking (descending order of required headway).
  - Standalone longest resource occupation ranking ($T_{\mathrm{blocking}} = t_{\mathrm{release}} - t_{\mathrm{start}}$).
- **Technical Minimum Headway Solvers (`headway.analysis.headway_solver` & `headway_search`):**
  - `TechnicalHeadwaySolver` calculating $H_{\min} = \max(H_{\mathrm{dispatch}}, \max H_{u,v})$.
  - Minimum dispatch separation clamping ($H \ge H_{\mathrm{dispatch-min}}$).
  - Microscopic joint simulation verification of calculated headways (`verify_with_joint_simulation`).
  - Iterative numerical bisection search (`IterativeHeadwaySearch`) converging to $\le 0.1\text{ s}$ tolerance.
- **Directional Mixed-Traffic Headway Matrices (`headway.analysis.mixed_traffic`):**
  - $N \times N$ matrix evaluation across ordered service pairs preserving asymmetry ($H(i, j) \ne H(j, i)$).
  - Separate matrices for `RunningDirection.FORWARD` and `RunningDirection.REVERSE`.
  - Export to pandas DataFrame with leader rows and follower columns.
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - Analytical Benchmarks P08-B001 (pairwise 115s), P08-B002 (blocking duration 84s), P08-B003 (7-component 84s), P08-B004 (matrix asymmetry 150s/110s), P08-B005 (TVS 213s).
  - Heterogeneous train pairs, station dwell, residual rear occupation, junction merge, and TVS constraint benchmarks.
  - Unit negative tests and end-to-end integration tests.

---

## [0.1.0-dev] - Milestone P07

### Added
- **Stations, Platforms & Multi-Platform Allocation (`headway.signalling.platform_controller`):**
  - Canonical station and platform resource lifecycle under `ResourceCategory.PLATFORM`.
  - Usable platform length compatibility check ($L_{\mathrm{train}} \le L_{\mathrm{platform}}$).
  - Exclusive platform reservations, front entry, stationary dwell start/end lifecycle, and rear-clearance-based release delay timers.
  - Strict release invariant: platforms are strictly prohibited from releasing upon dwell completion or front exit.
  - Deterministic multi-platform allocation engine (`FIXED_ASSIGNMENT`, `PREFERRED_WITH_ALTERNATIVES`, `EARLIEST_FEASIBLE`).
- **Residual Stationary Rear Occupation (`headway.signalling.residual_occupation`):**
  - Geometric detection of rear infringement into upstream resources ($d_{\mathrm{infringement}} = \max(0, x_{\mathrm{boundary}} - x_{\mathrm{rear}})$).
  - Stationary dwell duration ($180.0\text{ s}$) keeping upstream resource physically occupied throughout dwell.
  - Post-departure moving clearance time calculation ($t = \sqrt{2 \cdot d / a} \approx 14.142\text{ s}$).
  - Full support for both FORWARD and REVERSE railway movements.
- **Junction & Crossover Control (`headway.signalling.junction_controller`):**
  - Merge, diverge, crossover, and diamond crossing conflict prevention.
  - Dynamic switch alignment and route locking through `SwitchController` and `InterlockingEngine`.
  - Sectional release of junction zones and switches upon train-rear clearance.
- **Tunnel Ventilation Section (TVS) Control Engine (`headway.signalling.tvs_controller`):**
  - Canonical TVS resource model with independent chainage boundaries from signalling blocks.
  - Single-train rule ($N_{\max} = 1$) with configurable exclusivity scopes: `PER_TRACK`, `CROSS_TRACK_SHARED_TVS`, and `WHOLE_TUNNEL`.
  - TVS entry request authorization gate with processing delay $t_{\mathrm{auth\_delay}}$.
  - TVS entry holding point and MA clamping when unauthorized; automatic unclamping once authorized.
  - Consecutive TVS multi-section dual occupancy.
  - Post-clearance release delay timers and safety invariant enforcement.
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - 35 engineering benchmarks (`P07-B001` through `P07-B035`) including numerical benchmarks A, B, C, D.
  - 14 negative unit tests and 4 corridor integration tests.

---

## [0.1.0-dev] - Milestone P06
  - `SignallingModelFidelity` enum (`BASIC`, `INTERMEDIATE`, `DETAILED`) defining simulation fidelity levels.
  - `TrainIntegrityStatus` enum (`CONFIRMED`, `UNCONFIRMED`, `LOST`) for on-board train integrity tracking.
  - `RadioCommunicationConfig` model with decomposed latencies ($t_{\mathrm{uplink}}$, $t_{\mathrm{proc}}$, $t_{\mathrm{downlink}}$), total latency property, and timeout enforcement.
  - `TrainPositionReport` model supporting periodic reports with speed, coordinates, localization uncertainty, and age calculation.
  - `SupervisionProfile` and `SupervisionState` (`NORMAL`, `INDICATION`, `WARNING`, `INTERVENTION`) contracts.
  - `ProtectedTrainEnvelope` model capturing conservative moving-block spatial envelopes.
  - `AdvancedSignallingEngine` abstract base class standardizing train registration, position report ingestion, MA calculation, and braking supervision.
  - Standardized advanced signalling exceptions: `AdvancedSignallingError`, `CommunicationTimeoutError`, `PositionReportError`, `SupervisionInterventionError`, `ProtectedEnvelopeError`.
  - Standardized advanced signalling event types in `ResourceEventType`: `RADIO_MESSAGE_SENT`, `RADIO_MESSAGE_RECEIVED`, `POSITION_REPORT_RECEIVED`, `SUPERVISION_WARNING`, `SUPERVISION_INTERVENTION`, `COMMUNICATION_TIMEOUT`, `ENVELOPE_UPDATED`, `MA_EXTENDED`.
- **ETCS Level 2 Engineering Model (`headway.signalling.etcs`):**
  - `ETCSLevel2Config` with fidelity selection, radio communication configuration, and supervision margins.
  - `RadioBlockCentre` (RBC) integrating fixed-block detection from P05 `ResourceController` and route locking from `InterlockingEngine`.
  - Realistic communication latency model: Controlled Benchmark C verification ($t_{\mathrm{effective}} = 101.0\text{ s}$ from $t_{\mathrm{issue}} = 100.0\text{ s}$ and $t_{\mathrm{comm}} = 1.0\text{ s}$).
  - Movement Authority (MA) issuance up to first occupied block / signal / EoA, with continuous extension upon block clearance.
  - Multi-stage braking supervision curves (Indication, Permitted, Warning, Intervention/Emergency): Controlled Benchmark A verification ($d = 600.0\text{ m}$ for $v_0 = 30\text{ m/s}$ at $b = 0.75\text{ m/s}^2$).
  - Overlap / Danger Point protection: Supervised Location ($SvL$) extending beyond EoA by $d_{\mathrm{overlap}}$.
  - P04 `BrakingTarget` conversion and stopping feasibility validation.
  - Communication timeout detection and automatic session loss handling.
  - Bidirectional invariance across FORWARD and REVERSE railway routes.
- **CBTC Moving-Block Engineering Model (`headway.signalling.cbtc`):**
  - `CBTCConfig` supporting configurable update intervals, odometry drift rates, and safety buffers.
  - `ProtectedTrainEnvelopeCalculator` calculating leader train conservative envelope ($x_{\mathrm{protected}}$) accounting for report age, localization uncertainty, train integrity status, and safety margins: Controlled Benchmark B verification ($x_{\mathrm{protected}} = 1970.0\text{ m}$).
  - `CBTCMovingBlockEngine` managing moving-block train separation without wayside fixed blocks.
  - Dynamic Movement Authority generation and continuous downstream extension tracking moving leaders.
  - Dynamic follower braking protection using P04 braking models.
  - Fixed infrastructure restrictions (`P06-CBTC-RES`): interlocking route boundaries, switch locking enforcement, and station dwell limits.
  - Symmetric forward and reverse moving-block train separation.
- **Master Signalling Coordinator (`headway.signalling.coordinator`):**
  - Integration of `technology_type` supporting fixed-block, ETCS Level 2, and CBTC moving block in a unified coordinator.
- **Verification Benchmarks & Tests (`tests/engineering/`, `tests/unit/`, `tests/integration/`):**
  - 30 comprehensive engineering benchmarks (`P06-B001` through `P06-B030`) including Controlled Benchmarks A, B, and C.
  - 18 negative tests rejecting invalid latencies, negative coordinates, timeouts, non-monotonic extensions, and infeasible braking.
  - 3 end-to-end integration tests verifying multi-train flows on bidirectional corridors.

---

## [0.1.0-dev] - Milestone P05

### Added
- **Resource Management, Interlocking & Fixed-Block Signalling (`headway.signalling`):**
  - Canonical resource categories and decoupled state model (`ManagedResource`, `ResourceController`).
  - Switch throw delay, locking, and position tracking (`SwitchController`).
  - Interlocking route formation, atomic locking, complete release, and sectional release (`InterlockingEngine`).
  - 2-, 3-, and 4-aspect signal evaluations with sighting distance (`SignalAspectController`).
  - Standardized Movement Authority (MA) contracts and lifecycle management (`MovementAuthorityController`).
  - Braking protection envelope and P04 `BrakingTarget` conversion (`BrakingProtectionEngine`).
  - Master 11-step deterministic same-time event coordinator (`SignallingCoordinator`).
  - 30 engineering benchmarks (`P05-B001` through `P05-B030`).

---

## [0.1.0-dev] - Milestone P04

### Added
- **Rolling Stock Braking Models & Numerical Solver (`headway.rolling_stock.braking`, `headway.simulation`):**
  - Constant deceleration and piecewise linear speed-dependent braking curves.
  - Net effective deceleration vs brake-generated deceleration distinction.
  - Numerical integration engine using 4th-order Runge-Kutta and adaptive stepping.
  - Boundary crossing event localization and directional speed profile generation.
  - 22 engineering benchmarks (`BENCH-P04-001` through `BENCH-P04-022`).

---

## [0.1.0-dev] - Milestone P03

### Added
- **Rolling Stock Parameters & Mass Engine (`headway.rolling_stock.train`):**
  - `RollingStockParameters` model capturing dimensions, mass conditions, kinematic limits, rotating mass factor $\lambda$, and adhesion properties.
  - Three operational mass conditions: `EMPTY` (tare mass), `NOMINAL` (standard design load), and `MAXIMUM` (crush payload).
  - Equivalent dynamic mass calculation $m_{\text{eq}} = m(1 + \lambda)$ separating gravitational physical mass from acceleration mass.
  - `TrainFormation` model supporting multi-vehicle consists with aggregated length, mass, and governing minimum speed limit.
- **Traction and Adhesion Physics Engine (`headway.rolling_stock.traction`):**
  - `SimplifiedTractionModel`: Hyperbolic model $F_t(v) = \min(F_{\max}, P_{\max}/v)$ with division-by-zero protection at standstill ($F_t(0) = F_{\max}$).
  - `DetailedTractionCurveModel`: Piecewise linear interpolation of $(v, F_t)$ points with strict validation of monotonicity and documented boundary clamping.
  - Operational acceleration limit enforcement ($F_t \le m_{\text{eq}} \cdot a_{\max}$) and mechanical power verification ($P \le P_{\max}$).
  - Adhesion limit model $F_{\text{adh}} = \mu \cdot m_{\text{adh}} \cdot g$ with explicit adhesive mass fraction and direction invariance.
- **Authoritative Running, Gradient & Curvature Resistance (`headway.rolling_stock.resistance`):**
  - `DavisResistanceModel`: SI-unit polynomial evaluation $R_D(v) = A + Bv + Cv^2$ with strict non-negativity and standstill evaluation $R_D(0) = A$.
  - `GradientResistanceModel`: Small-gradient approximation $F_g = m g i$ with strict direction awareness and sign inversion in reverse ($F_{g,\text{rev}} = -F_{g,\text{fwd}}$).
  - `CurvatureResistanceModel`: Roeckl formula $W_c = 650/(R - 55)$‰ for $R \ge 300\text{ m}$, tangent track ($F_c = 0$), and non-negative direction invariance.
  - `DistributedResistanceEngine`: Mass-weighted integration over full train length $L_{\text{train}}$ across multi-link alignments and route boundary conditions.
- **Longitudinal Force Balance & Instantaneous Acceleration (`headway.rolling_stock.force_balance`):**
  - Net force equation $F_{\text{net}} = F_t - F_b - F_D - F_g - F_c$ and equivalent acceleration $a = F_{\text{net}} / m_{\text{eq}}$.
  - Instantaneous operational modes (`ACCELERATING`, `CRUISING`, `COASTING`, `BRAKING`, `STANDSTILL`).
  - Target deceleration to required braking force conversion ($F_b = m_{\text{eq}} d - \sum R$).
  - Operational acceleration and emergency deceleration capping.
- **Rolling Stock Diagnostics & Tabular Adapters (`headway.rolling_stock.diagnostics`):**
  - Performance sweep generator across speed ranges $[0, v_{\max}]$, evaluating forces, mechanical power, resistances, and net acceleration.
  - Steady-state balancing speed solver ($F_t(v) = R_{\text{tot}}(v)$) using bisection.
  - Tabular dictionary/DataFrame export adapters for frontend integration in P13/P14.
- **Engineering Validator (`headway.rolling_stock.validator`):**
  - Semantic and kinematic validation for canonical `TrainType` and `RollingStockParameters`.
  - Integration with P01 `ValidationReport` and `ValidationFinding`.
- **Engineering Benchmarks (`tests/engineering/test_rolling_stock_benchmarks.py`):**
  - Complete test suite for all 25 mandatory benchmarks (`P03-B001` through `P03-B025`), achieving 100% verification.

---

## [0.1.0-dev] - Milestone P02

### Added
- **Permanent Forward & Reverse Operation Architecture (`headway.infrastructure.direction`):**
  - `RunningDirection` enum (`FORWARD`, `REVERSE`) with inversion (`opposite()`) and helper predicates.
  - `DirectionPolicy` enforcing track directionality rules (`BIDIRECTIONAL`, `NOMINAL` / forward-only, `REVERSE` / reverse-only).
- **Physical Network Graph Engine (`headway.infrastructure.graph`):**
  - Directed multi-graph topology on NetworkX (`MultiDiGraph`).
  - Strict preservation of physical link singularity without duplicate instances.
  - Support for parallel physical links connecting identical node pairs.
- **Physical Route Engine (`headway.infrastructure.route`):**
  - Ordered sequence of `LinkTraversal`s with continuity verification.
  - Cumulative route distance $s \in [0, L_{\text{route}}]$ strictly increasing in running direction.
  - Forward and reverse position mapping: local $x_{\text{physical}} = s$ for forward, $x_{\text{physical}} = L - s$ for reverse.
  - Reverse lookup with occurrence indexing for looped routes.
  - Automatic reverse route generation (`create_reverse_route`) with policy validation.
- **Engineering Chainage Mapping (`headway.infrastructure.chainage`):**
  - Piecewise linear mapping independent of cumulative route distance.
  - Support for forward increasing and reverse decreasing chainage, as well as chainage equations/discontinuities.
- **Vertical and Horizontal Alignment Profiles (`headway.infrastructure.alignment`):**
  - Direction-aware gradient profiles with sign inversion (+10‰ forward becomes -10‰ in reverse).
  - Curvature profiles preserving non-negative radius magnitudes under Roeckl curvature formulas.
  - Multi-section intersection queries for distributed train length resistance calculations in P03.
- **Directional Speed Profile Engine (`headway.infrastructure.speed`):**
  - `SpeedRestriction` model with direction filtering (`FORWARD`, `REVERSE`, `BOTH`) and train category filtering.
  - Continuous `RouteSpeedProfile` with governing minimum speed across overlapping restrictions.
- **Switch & Junction Topology (`headway.infrastructure.switches`):**
  - Explicit permitted entry/exit link combinations and switch positions (`NORMAL`, `REVERSE`).
  - Directional validation ensuring forward permission does not imply reverse permission without explicit authorization.
- **Station & Platform Geometry (`headway.infrastructure.stations`):**
  - Physical platform intervals and stopping points mapped along routes.
  - Direction-aware station arrival sequence and stopping position resolution.
  - Usable platform length validation and train footprint accommodation checks.
- **Tunnel & TVS Geometry Engine (`headway.infrastructure.tunnels`):**
  - Tunnel and TVS physical geometry independent of signalling blocks.
  - Invariant physical TVS boundaries with direction-reversed entry and exit resolution.
  - Geometric TVS length calculation.
- **Multi-Link & Branching Resource Geometry (`headway.infrastructure.resources`):**
  - Spatially continuous, disjoint, and branching physical resource intervals.
  - Spatial intersection detection and occupied length calculation across arbitrary route intervals.
- **Train Footprint Geometry Utilities (`headway.infrastructure.train_geometry`):**
  - Train footprint calculation across multi-link routes with boundary condition tracking without silent truncation.
  - Footprint distribution across intersecting links for both forward and reverse running.
- **Infrastructure Validation (`headway.infrastructure.validator`):**
  - Comprehensive structural and engineering validation integrated with P01 `ValidationReport`.
  - Direction-specific route feasibility reporting (independent forward vs reverse checks).
- **Infrastructure Preprocessing & Caching (`headway.infrastructure.preprocessor`):**
  - Consolidated `RouteProfile` data structures with deterministic caching keyed by `(dataset_hash, route_id, running_direction)`.
  - Baseline immutability preservation.
- **Visualization Data Adapters (`headway.infrastructure.adapters`):**
  - Structured Pandas DataFrame exporters for nodes, traversals, gradients, curves, speed limits, stations, and TVS sections in running order.
- **Engineering Benchmark Verification (`tests/engineering/test_infrastructure_benchmarks.py`):**
  - Verified benchmarks `BENCH-P02-001` through `BENCH-P02-010`.

---

## [0.1.0-dev] - Milestone CI

### Added
- **Automated Testing Workflow (`.github/workflows/python-tests.yml`):**
  - GitHub Actions CI workflow executing pytest across `unit`, `integration`, `engineering`, `regression`, and `end_to_end` categories.
  - Pinned action commit SHAs for supply-chain security (`actions/checkout`, `actions/setup-python`).
  - Python 3.11 environment with pip dependency caching.

---

## [0.1.0-dev] - Milestone P01

### Added
- Centralized Units and Normalization (`headway.core.units`).
- Identifier Management (`headway.core.identifiers`).
- Canonical Data Models (`headway.data.canonical`).
- JSON Schema Draft 2020-12 Artifacts (`schemas/`).
- Authoritative Excel Schema Registry (`headway.data.excel_registry`).
- Excel Template Generator (`headway.data.template_generator`).
- Excel Importer (`headway.data.importer`).
- Multi-Level Validation Framework (`headway.data.validator`, `headway.data.validation`).
- Raw-to-Canonical Converter (`headway.data.converter`).
- Deterministic Serialization & Hashing (`headway.data.serializer`, `headway.data.hashing`).
- Scenario Foundation (`headway.scenarios.engine`).
- Project Packaging (`headway.data.package`).
- Official Example Datasets (`examples/`).

---

## [0.1.0-dev] - Milestone P00 Baseline

### Added
- Package foundation (`src/headway/core`, `ui`, subpackage scaffolds).
- Application configuration, logging, and structured exceptions.
- Gradio Blocks UI shell with 10 navigation tabs and reference report styling.
- Google Colab launcher notebook (`colab/Railway_Headway_Simulator.ipynb`).
- Initial documentation suite and automated pytest framework.
