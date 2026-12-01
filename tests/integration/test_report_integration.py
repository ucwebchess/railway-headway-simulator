"""Integration tests for Milestone P14 Professional Engineering Report Generator.

Tests end-to-end assembly, cross-format rendering, ZIP package generation,
and directional integrity using full simulation packages per RHS-P14-001 § 35.
"""

from io import BytesIO
from pathlib import Path
import shutil as _shutil
import tempfile
import zipfile
import json
import openpyxl
import pandas as pd
import pytest

from headway.analysis.blocking_time import (
    BlockingTimeDecomposition,
    ResourceBlockingInterval,
    ResourceCategory,
)
from headway.analysis.capacity_models import (
    SensitivityPointResult,
    SensitivityStudyResult,
)
from headway.analysis.conflict_detection import ConflictType, ResourceConflict
from headway.analysis.headway_results import HeadwayResult, MixedTrafficHeadwayMatrix
from headway.analysis.monte_carlo import MonteCarloExecutionResult
from headway.analysis.statistics import StatisticalSummary
from headway.core.exceptions import ReportingError
from headway.data.canonical import Platform, Station, TrackLink, TVSSection
from headway.infrastructure.direction import RunningDirection
from headway.reporting.csv_export import CsvReportExporter
from headway.reporting.excel_export import ExcelReportExporter
from headway.reporting.html_renderer import HtmlReportRenderer
from headway.reporting.json_export import JsonReportExporter
from headway.reporting.pdf_renderer import PdfReportRenderer
from headway.reporting.recommendations import RecommendationEngine
from headway.reporting.report_assembly import ReportAssembler
from headway.reporting.report_config import ReportConfig
from headway.reporting.report_models import (
    RecommendationCategory,
    ReportDocument,
    ReportSectionId,
    ReportType,
)
from headway.reporting.report_package import ReportPackageExporter
from headway.reporting.report_validation import ReportValidator
from headway.reporting.tables import create_resource_geometry_provenance_table
from headway.reporting.result_models import (
    PlatformOccupationRecord,
    ResourceProvenanceRecord,
    SimulationResultPackage,
)
from headway.scenarios.scenario_comparison import (
    BottleneckShiftReport,
    MetricDifference,
    ScenarioComparisonReport,
)
from headway.simulation.state import DynamicMode, OperationalState
from headway.simulation.trajectory import TrajectorySample, TrainTrajectory
from tests.corrected_variants import load_corrected_variant


def _create_synthetic_full_package(
    direction: RunningDirection = RunningDirection.FORWARD,
    headway_s: float = 90.0,
) -> SimulationResultPackage:
    """Builds a rich, fully populated SimulationResultPackage for integration tests."""
    samples = []
    for i in range(30):
        t = float(i * 2)
        d = t * 15.0 if direction == RunningDirection.FORWARD else 2000.0 - t * 15.0
        v = 15.0 if i > 0 else 0.0
        samples.append(
            TrajectorySample(
                time_s=t,
                front_distance_m=d,
                rear_distance_m=max(0.0, d - 120.0),
                speed_ms=v,
                acceleration_ms2=0.0,
                traction_force_n=0.0,
                braking_force_n=0.0,
                davis_resistance_n=1500.0,
                gradient_resistance_n=0.0,
                curvature_resistance_n=0.0,
                net_force_n=0.0,
                dynamic_mode=DynamicMode.CRUISING if i > 0 else DynamicMode.COASTING,
                operational_state=OperationalState.STANDSTILL if i == 0 else OperationalState.RUNNING,
                link_id="TL_01",
                physical_coordinate_m=d,
            )
        )
    traj = TrainTrajectory(
        train_id="TRN_INTEG_01",
        train_type_id="TT_METRO",
        route_id="RT_01",
        running_direction=direction,
        samples=samples,
    )

    intervals = []
    for idx in range(1, 6):
        start = (idx - 1) * 30.0
        end = start + 55.0
        decomp = BlockingTimeDecomposition(
            setup_time_s=3.0,
            approach_time_s=10.0,
            running_time_s=30.0,
            dwell_time_s=0.0,
            geometric_clearance_time_s=8.0,
            residual_rear_time_s=0.0,
            release_time_s=4.0,
        )
        intervals.append(
            ResourceBlockingInterval(
                interval_id=f"INT_{idx:02d}",
                resource_id=f"BLK_{idx:02d}",
                resource_category=ResourceCategory.TRACK_BLOCK,
                start_time_s=start,
                end_time_s=end,
                train_id="TRN_INTEG_01",
                decomposition=decomp,
                physical_start_offset_m=idx * 600.0,
                physical_end_offset_m=(idx + 1) * 600.0,
                # v1.11.0 / Task 5: synthetic fixture carries alignment (network) stationing
                # so reporting consumers can derive true chainage/length.
                alignment_start_m=idx * 600.0,
                alignment_end_m=(idx + 1) * 600.0,
            )
        )

    conflict = ResourceConflict(
        conflict_id="CONF_INTEG_01",
        leader_usage=intervals[2],
        follower_usage=intervals[2],
        conflict_type=ConflictType.IDENTICAL_RESOURCE,
        leader_release_time_s=intervals[2].end_time_s,
        follower_start_time_s=intervals[2].start_time_s + 10.0,
        required_headway_s=headway_s,
        slack_s=0.0,
        bottleneck_type="CRITICAL_BLOCK",
    )

    hw = HeadwayResult(
        run_id="RUN_INTEG_01",
        analysis_id="AN_INTEG_01",
        scenario_id="SCEN_INTEG_BASE",
        leader_service_id="METRO_1",
        follower_service_id="METRO_2",
        reference_point_id="BLK_03",
        running_direction=direction,
        signalling_system="FIXED_BLOCK_3ASPECT",
        headway_definition="TECHNICAL_MINIMUM",
        headway_s=headway_s,
        minimum_dispatch_headway_s=headway_s,
        controlling_conflicts=[conflict],
        conflict_ranking=[conflict],
        blocking_intervals=intervals,
    )

    mt_matrix = MixedTrafficHeadwayMatrix(
        matrix_id="MT_INTEG",
        running_direction=direction,
        service_ids=["METRO_1", "METRO_2"],
        headway_values_s={
            ("METRO_1", "METRO_1"): headway_s,
            ("METRO_1", "METRO_2"): headway_s + 6.0,
            ("METRO_2", "METRO_1"): headway_s + 4.0,
            ("METRO_2", "METRO_2"): headway_s,
        },
        controlling_bottlenecks={
            ("METRO_1", "METRO_1"): "BLK_03",
            ("METRO_1", "METRO_2"): "BLK_03",
            ("METRO_2", "METRO_1"): "BLK_04",
            ("METRO_2", "METRO_2"): "BLK_03",
        },
    )

    study = SensitivityStudyResult(
        study_id="SENS_INTEG",
        parameter_name="block_length_m",
        baseline_value=600.0,
        baseline_capacity_tph=3600.0 / headway_s,
        baseline_headway_s=headway_s,
        baseline_bottleneck_id="BLK_03",
        points=[
            SensitivityPointResult(
                parameter_name="block_length_m",
                parameter_value=400.0,
                capacity_trains_per_hour=45.0,
                headway_s=80.0,
                limiting_bottleneck_id="BLK_02",
            ),
            SensitivityPointResult(
                parameter_name="block_length_m",
                parameter_value=600.0,
                capacity_trains_per_hour=3600.0 / headway_s,
                headway_s=headway_s,
                limiting_bottleneck_id="BLK_03",
            ),
        ],
    )

    stat = StatisticalSummary(
        metric_name="headway_s",
        sample_count=100,
        mean=headway_s + 1.8,
        median=headway_s + 1.2,
        std_dev=2.5,
        min_value=headway_s - 1.0,
        max_value=headway_s + 10.0,
        p5=headway_s,
        p50=headway_s + 1.2,
        p90=headway_s + 5.0,
        p95=headway_s + 6.5,
        p99=headway_s + 8.5,
    )

    mc = MonteCarloExecutionResult(
        analysis_id="MC_INTEG",
        scenario_id="SCEN_INTEG_BASE",
        total_replications=100,
        valid_replications=100,
        failed_replications=0,
        summaries={"headway_s": stat},
    )

    report_cmp = ScenarioComparisonReport(
        baseline_scenario_id="SCEN_INTEG_BASE",
        compared_scenario_ids=["SCEN_INTEG_CBTC"],
        metric_differences={
            "SCEN_INTEG_CBTC": [
                MetricDifference(
                    metric_name="headway_s",
                    baseline_value=headway_s,
                    scenario_value=headway_s - 20.0,
                    absolute_change=-20.0,
                    percentage_change=-22.2,
                )
            ]
        },
        bottleneck_shifts=[
            BottleneckShiftReport(
                baseline_scenario_id="SCEN_INTEG_BASE",
                comparison_scenario_id="SCEN_INTEG_CBTC",
                bottleneck_migrated=True,
                baseline_bottleneck_id="BLK_03",
                comparison_bottleneck_id="BLK_05",
            )
        ],
    )

    plt = PlatformOccupationRecord(
        train_id="TRN_INTEG_01",
        station_id="STN_AIRPORT",
        station_name="Airport Central",
        platform_id="PLT_01",
        track_id="TRK_01",
        link_id="TL_01",
        arrival_time_s=40.0,
        dwell_start_time_s=42.0,
        dwell_end_time_s=72.0,
        departure_time_s=75.0,
        clearance_time_s=90.0,
        running_direction=direction,
        is_residual_rear_active=True,
        residual_rear_duration_s=15.0,
        upstream_infringing_resource_ids=("BLK_02",),
    )

    tvs_ev = {
        "tvs_id": "TVS_INTEG_01",
        "train_id": "TRN_INTEG_01",
        "entry_time_s": 50.0,
        "exit_time_s": 95.0,
        "release_time_s": 105.0,
        "waiting_duration_s": 0.0,
    }

    prov_records = [
        ResourceProvenanceRecord(
            resource_id=f"BLK_{idx:02d}",
            resource_type="TRACK_BLOCK",
            physical_chainage_km=round(idx * 0.6, 3),
            resource_length_m=600.0,
            geometry_source="INTEG_MODEL",
            dataset_id="DS_INTEG_01",
            dataset_version="2.1.0",
            is_baseline_geometry=True,
            physical_end_chainage_km=round(idx * 0.6 + 0.6, 3),
            entry_signal_id=f"SIG_IN_{idx:02d}",
            entry_signal_chainage_km=round(idx * 0.6, 3),
            exit_signal_id=f"SIG_OUT_{idx:02d}",
            exit_signal_chainage_km=round(idx * 0.6 + 0.6, 3),
        )
        for idx in range(1, 6)
    ]

    return SimulationResultPackage(
        run_id="RUN_INTEG_01",
        scenario_id="SCEN_INTEG_BASE",
        effective_config_hash="cfg_hash_integ_9876543210",
        running_direction=direction,
        trajectories={"TRN_INTEG_01": traj},
        headway_results={"METRO_1->METRO_2": hw},
        mixed_traffic_matrix=mt_matrix,
        blocking_intervals=intervals,
        sensitivity_result=study,
        monte_carlo_result=mc,
        scenario_comparison_report=report_cmp,
        metadata={
            # v1.14.5: report header PROJECT_ID (as read from the workbook METADATA sheet).
            "project_id": "PRJ_INTEG",
            "platform_records": [plt],
            "provenance_records": prov_records,
            "blocking_intervals": intervals,
            "controlling_bottleneck_id": "BLK_03",
            "stochastic_headway_samples": [headway_s + 0.0 + k * 0.4 for k in range(30)],
            "tvs_events": [tvs_ev],
            "scenarios": ["SCEN_INTEG_BASE", "SCEN_INTEG_CBTC"],
            # v1.11.0 / Task 2: single-source Monte Carlo payload consumed by Section 15.
            "monte_carlo_results": {
                "samples_s": [headway_s + k * 0.4 for k in range(30)],
                "mean_s": headway_s + 1.8,
                "std_dev_s": 2.5,
                "p50_s": headway_s + 1.2,
                "p90_s": headway_s + 5.0,
                "p95_s": headway_s + 6.5,
                "p99_s": headway_s + 8.5,
                "replications": 30,
                "deterministic_headway_s": headway_s,
            },
            # v1.11.1 / Task 4: single-source PF payload consumed identically by
            # Sections 3 and 18 narratives; assembly raises ERR_PF_RESULT_MISSING without it.
            "performance_factor_results": {
                "reference_headway_s": headway_s,
                "position_dependent_running_s": 40.0,
                "controlling_bottleneck_id": "BLK_03",
                "scenarios": [
                    {"performance_factor": 0.90, "delta_running_s": round(40.0 / 0.90 - 40.0, 2),
                     "headway_s": round(headway_s + (40.0 / 0.90 - 40.0), 2)},
                    {"performance_factor": 0.95, "delta_running_s": round(40.0 / 0.95 - 40.0, 2),
                     "headway_s": round(headway_s + (40.0 / 0.95 - 40.0), 2)},
                ],
            },
        },
    )


class TestReportIntegration:
    """End-to-end integration test suite for Milestone P14."""

    def test_e2e_full_reporting_pipeline_forward(self) -> None:
        """P14-INT-001: End-to-end reporting pipeline in FORWARD direction across all export formats."""
        pkg = _create_synthetic_full_package(direction=RunningDirection.FORWARD, headway_s=90.0)

        # 1. Assembly
        config = ReportConfig()
        doc = ReportAssembler.assemble_report(pkg, config=config)
        assert isinstance(doc, ReportDocument)
        assert doc.running_direction == RunningDirection.FORWARD
        assert doc.executive_kpis.technical_headway_s == 90.0
        assert doc.executive_kpis.theoretical_capacity_tph == 40.0
        assert doc.executive_kpis.controlling_bottleneck_id == "BLK_03"
        assert len(doc.sections) == 19  # v1.15.0: + Section 0.0 Warnings

        # 2. Validation
        audit = ReportValidator.validate_report(doc, raise_on_error=True)
        assert audit.is_valid

        # 3. Recommendations
        assert len(doc.recommendations) > 0
        assert any(r.category == RecommendationCategory.STATION_PLATFORM_MODIFICATION for r in doc.recommendations)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # 4. HTML Generation
            html_path = tmp_path / "report.html"
            html_text = HtmlReportRenderer.render(doc, output_path=html_path)
            assert html_path.exists()
            assert "#1B365D" in html_text
            assert "Running Direction: FORWARD" in html_text
            assert "Airport Central" in html_text
            assert "90.0 s" in html_text

            # 5. PDF Generation
            pdf_path = tmp_path / "report.pdf"
            PdfReportRenderer.render(doc, output_path=pdf_path)
            assert pdf_path.exists()
            assert pdf_path.stat().st_size > 5000
            with open(pdf_path, "rb") as f:
                header = f.read(5)
                assert header == b"%PDF-"

            # 6. Excel Generation
            xlsx_path = tmp_path / "report.xlsx"
            ExcelReportExporter.export(doc, output_path=xlsx_path)
            assert xlsx_path.exists()
            wb = openpyxl.load_workbook(xlsx_path)
            assert any("EXECUTIVE" in s.upper() for s in wb.sheetnames)
            assert "RECOMMENDATIONS" in wb.sheetnames
            assert "CONFLICT_RANKING" in wb.sheetnames or "CONFLICT_RANKINGS" in wb.sheetnames
            assert "MIXED_TRAFFIC_MATRIX" in wb.sheetnames

            # 7. CSV Generation
            csv_dir = tmp_path / "csv_out"
            written_csvs = CsvReportExporter.export_all(doc, output_dir=csv_dir)
            assert len(written_csvs) >= 4
            for c_path in written_csvs:
                assert c_path.exists()
                df = pd.read_csv(c_path)
                assert len(df.columns) > 0

            # 8. JSON Generation
            json_path = tmp_path / "report.json"
            json_text = JsonReportExporter.export(doc, output_path=json_path)
            assert json_path.exists()
            data = json.loads(json_text)
            report_dict = data.get("report_data", data)
            assert report_dict["metadata"]["scenario_id"] == "SCEN_INTEG_BASE"
            assert report_dict["executive_kpis"]["technical_headway_s"] == 90.0
            assert len(report_dict["sections"]) == 19  # v1.15.0: + Section 0.0 Warnings

            # 9. ZIP Package Export
            zip_path = tmp_path / "report_package.zip"
            created_zip = ReportPackageExporter.export_package(doc, output_zip_path=zip_path)
            assert created_zip.exists()
            assert zipfile.is_zipfile(created_zip)

            with zipfile.ZipFile(created_zip, "r") as zf:
                namelist = zf.namelist()
                assert "manifest.json" in namelist
                assert "report.html" in namelist
                assert "report.pdf" in namelist
                assert "report.xlsx" in namelist
                assert "report.json" in namelist
                assert any("csv/" in n for n in namelist)

                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                assert manifest["effective_config_hash"] == "cfg_hash_integ_9876543210"
                assert manifest["running_direction"] == "FORWARD"
                assert len(manifest["files"]) >= 5

    def test_e2e_reverse_direction_pipeline(self) -> None:
        """P14-INT-002: End-to-end pipeline in REVERSE direction strictly preserves directionality."""
        pkg = _create_synthetic_full_package(direction=RunningDirection.REVERSE, headway_s=95.0)

        doc = ReportAssembler.assemble_report(pkg)
        assert doc.running_direction == RunningDirection.REVERSE
        assert "REVERSE" in doc.direction_banner_text

        audit = ReportValidator.validate_report(doc)
        assert audit.is_valid

        html_out = HtmlReportRenderer.render(doc)
        assert "Running Direction: REVERSE" in html_out
        assert "Running Direction: FORWARD" not in html_out

        with tempfile.TemporaryDirectory() as tmpdir:
            zip_path = Path(tmpdir) / "package_reverse.zip"
            ReportPackageExporter.export_package(doc, output_zip_path=zip_path)
            with zipfile.ZipFile(zip_path, "r") as zf:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                assert manifest["running_direction"] == "REVERSE"

    def test_e2e_scenario_comparison_integrity(self) -> None:
        """P14-INT-003: Scenario comparison section properly reconciles comparison deltas."""
        pkg = _create_synthetic_full_package(direction=RunningDirection.FORWARD, headway_s=90.0)
        doc = ReportAssembler.assemble_report(pkg)

        cmp_sec = doc.get_section(ReportSectionId.SCENARIO_COMPARISON)
        assert cmp_sec is not None
        assert cmp_sec.is_applicable
        assert len(cmp_sec.tables) > 0
        cmp_tbl = cmp_sec.tables[0]
        assert "SCEN_INTEG_CBTC" in cmp_tbl.to_html()
        assert "-20.0" in cmp_tbl.to_html() or "-22.2" in cmp_tbl.to_html()

    def test_reporting_blocking_intervals_decomposition_and_geometry_synthetic(self) -> None:
        """Phase 4c: Assert reporting layer consumes package.metadata['blocking_intervals'] with non-zero values."""
        pkg = _create_synthetic_full_package(direction=RunningDirection.FORWARD, headway_s=90.0)
        doc = ReportAssembler.assemble_report(pkg)

        # 1. Section 4 / 3 (Chart): Check Seven-Component Breakdown chart (or Stairway equivalent)
        chart_sec = (
            doc.sections.get(ReportSectionId.SEVEN_COMPONENT_BREAKDOWN)
            or doc.sections.get(ReportSectionId.BLOCKING_STAIRWAY)
        )
        assert chart_sec is not None
        assert chart_sec.is_applicable

        fig_seven = doc.figures_data.get("fig_seven_components")
        assert fig_seven is not None
        traces_by_name = {t.name: t for t in fig_seven.data}

        assert "Setup (t1)" in traces_by_name
        assert "Approach (t2)" in traces_by_name
        assert "Release (t7)" in traces_by_name

        setup_vals = [float(y) for y in traces_by_name["Setup (t1)"].y]
        approach_vals = [float(y) for y in traces_by_name["Approach (t2)"].y]
        release_vals = [float(y) for y in traces_by_name["Release (t7)"].y]

        assert any(v > 0.0 for v in setup_vals), "Setup times in chart data must be non-zero"
        assert any(v > 0.0 for v in approach_vals), "Approach times in chart data must be non-zero"
        assert any(v > 0.0 for v in release_vals), "Release times in chart data must be non-zero"

        # Also verify stairway chart data exists and has intervals
        stair_sec = doc.sections.get(ReportSectionId.BLOCKING_STAIRWAY)
        assert stair_sec is not None
        assert stair_sec.is_applicable
        fig_stair = doc.figures_data.get("fig_blocking_stairway")
        assert fig_stair is not None
        assert len(fig_stair.data) >= 2

        # 2. Section 10 (Table): Detailed Resource Occupation Timing Breakdown Table
        table_sec = (
            doc.sections.get(getattr(ReportSectionId, "DETAILED_RESOURCE_OCCUPATION_TABLE", None))
            or doc.sections.get(ReportSectionId.DETAILED_RESOURCE_TIMING)
        )
        assert table_sec is not None
        assert table_sec.is_applicable
        assert len(table_sec.tables) > 0

        timing_table = table_sec.tables[0]
        raw_df = timing_table.raw_dataframe
        formatted_df = timing_table.formatted_dataframe

        # Ensure rows contain non-zero values for Setup, Approach, Release, Chainage, and Length
        assert (raw_df["Setup (s)"] > 0.0).any(), "Table Setup (s) must contain non-zero values"
        assert (raw_df["Approach (s)"] > 0.0).any(), "Table Approach (s) must contain non-zero values"
        assert (raw_df["Release (s)"] > 0.0).any(), "Table Release (s) must contain non-zero values"
        assert (raw_df["Route-Relative Chainage (km)"] > 0.0).any(), "Table Route-Relative Chainage (km) must contain non-zero values"
        assert (raw_df["Length (m)"] > 0.0).all(), "Table Length (m) must be non-zero for all rows"

        # In formatted dataframe as well
        assert any(float(v) > 0.0 for v in formatted_df["Setup (s)"])
        assert any(float(v) > 0.0 for v in formatted_df["Approach (s)"])
        assert any(float(v) > 0.0 for v in formatted_df["Release (s)"])
        assert any(float(v) > 0.0 for v in formatted_df["Route-Relative Chainage (km)"])
        assert all(float(v) > 0.0 for v in formatted_df["Length (m)"])

        # 3. Sum of 7 components in the table equals Total Blocking time
        comp_cols = [
            "Setup (s)",
            "Approach (s)",
            "Running (s)",
            "Dwell (s)",
            "Clearance (s)",
            "Residual Rear (s)",
            "Release (s)",
        ]
        sums = raw_df[comp_cols].sum(axis=1)
        diffs = (sums - raw_df["Total Blocking (s)"]).abs()
        assert (diffs < 1e-3).all(), f"Component sum mismatch found: max diff = {diffs.max()}"

    def test_reporting_blocking_intervals_hsr_corridor(self) -> None:
        """Phase 4c: Assert full 140 km HSR corridor report consumes metadata blocking intervals."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        # 1. Section 4 / 3 (Chart)
        sec_chart = doc.get_section(ReportSectionId.SEVEN_COMPONENT_BREAKDOWN)
        assert sec_chart is not None
        assert sec_chart.is_applicable
        fig_seven = doc.figures_data[sec_chart.figure_keys[0]]
        traces_by_name = {t.name: t for t in fig_seven.data}

        assert "Setup (t1)" in traces_by_name
        assert "Approach (t2)" in traces_by_name
        assert "Release (t7)" in traces_by_name

        setup_vals = [float(y) for y in traces_by_name["Setup (t1)"].y]
        approach_vals = [float(y) for y in traces_by_name["Approach (t2)"].y]
        release_vals = [float(y) for y in traces_by_name["Release (t7)"].y]

        assert any(v > 0.0 for v in setup_vals)
        assert any(v > 0.0 for v in approach_vals)
        assert any(v > 0.0 for v in release_vals)

        # 2. Section 10 (Table)
        sec_table = doc.get_section(ReportSectionId.DETAILED_RESOURCE_TIMING)
        assert sec_table is not None
        assert sec_table.is_applicable
        timing_table = sec_table.tables[0]
        raw_df = timing_table.raw_dataframe

        assert len(raw_df) == 92
        assert (raw_df["Length (m)"] > 0.0).all()
        assert (raw_df["Setup (s)"] > 0.0).all()
        assert (raw_df["Approach (s)"] > 0.0).any()
        assert (raw_df["Release (s)"] > 0.0).all()
        assert (raw_df["Route-Relative Chainage (km)"] > 0.0).any()

        # Controlling bottleneck BLK_UP_092
        controlling_rows = raw_df[raw_df["Resource ID"] == "BLK_UP_092"]
        assert len(controlling_rows) == 1
        assert bool(controlling_rows.iloc[0]["Controlling"]) is True
        formatted_df = timing_table.formatted_dataframe
        fmt_ctrl = formatted_df[formatted_df["Resource ID"].str.contains("BLK_UP_092")]
        assert len(fmt_ctrl) == 1
        assert fmt_ctrl.iloc[0]["Controlling"] == "YES"

        # Sum of 7 components equals Total Blocking (s) for every row
        comp_cols = [
            "Setup (s)",
            "Approach (s)",
            "Running (s)",
            "Dwell (s)",
            "Clearance (s)",
            "Residual Rear (s)",
            "Release (s)",
        ]
        sums = raw_df[comp_cols].sum(axis=1)
        diffs = (sums - raw_df["Total Blocking (s)"]).abs()
        assert (diffs < 1e-3).all(), f"Component sum mismatch found: max diff = {diffs.max()}"

        # 3. Section 11 (Resource Geometry Provenance Table - v1.10.0 Signal Provenance)
        sec_prov = doc.get_section(ReportSectionId.GEOMETRY_PROVENANCE)
        assert sec_prov is not None
        assert sec_prov.is_applicable
        prov_table = sec_prov.tables[0]
        assert "Entry Signal ID" in prov_table.columns
        assert "Entry Signal Ch. (km)" in prov_table.columns
        assert "Exit Signal ID" in prov_table.columns
        assert "Exit Signal Ch. (km)" in prov_table.columns

        first_row = prov_table.raw_dataframe.iloc[0]
        assert first_row["Entry Signal ID"] == "SIG_001"
        assert first_row["Exit Signal ID"] == "SIG_002"
        # v1.11.2: v1.11.1 pinned 0.989 / 2.554 km here — the shipped 07 signals sit 50 m into
        # LNK_0004 / LNK_0009, a 1565 m signal span for a 1252 m block, i.e. this assertion
        # pinned the ERR_BLOCK_GEOMETRY_MISMATCH defect. On the corrected variant every signal
        # is at its block's entry boundary, so the span equals the block length.
        en_km = float(first_row["Entry Signal Ch. (km)"])
        ex_km = float(first_row["Exit Signal Ch. (km)"])
        assert en_km == pytest.approx(0.000, abs=1e-3)
        assert ex_km == pytest.approx(1.252, abs=1e-3)
        assert (ex_km - en_km) * 1000.0 == pytest.approx(float(first_row["Length (m)"]), abs=1.0)

        # Edge Case: Terminal block before buffer stop. v1.11.2 / Task 2: the exit of a
        # genuine terminal resolves to the buffer-stop node — never "N/A".
        last_row = prov_table.raw_dataframe.iloc[-1]
        assert last_row["Resource ID"] == "BLK_UP_092"
        assert last_row["Exit Signal ID"] == "ND_0448"

    def test_reporting_missing_blocking_intervals_raises_loud_error(self) -> None:
        """Phase 4c: Assert assemble_report raises ERR_REPORT_MISSING_BLOCKING_INTERVALS when missing."""
        pkg = _create_synthetic_full_package()
        pkg.metadata["blocking_intervals"] = []
        pkg.blocking_intervals = []

        with pytest.raises(ReportingError) as exc_info:
            ReportAssembler.assemble_report(pkg)

        assert "ERR_REPORT_MISSING_BLOCKING_INTERVALS" in str(exc_info.value.error_code)

    def test_reporting_pairwise_conflict_geometry_hsr_corridor(self) -> None:
        """DEF-08: Assert Pairwise Critical Conflict Ranking rows contain non-zero geometry on 07_hsr_140km."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        sec_conflict = doc.get_section(ReportSectionId.CONFLICT_RANKING)
        assert sec_conflict is not None
        assert sec_conflict.is_applicable
        conflict_table = sec_conflict.tables[0]
        assert "Conflict" in conflict_table.title or "CONFLICT" in conflict_table.table_id

        raw_df = conflict_table.raw_dataframe
        assert len(raw_df) > 0
        # v1.11.2 / Task 8: "Physical Location (m)" renamed to "Route-Relative Location (m)".
        assert "Physical Location (m)" not in raw_df.columns
        assert "Route-Relative Location (m)" in raw_df.columns
        # v1.11.1 / Task 8: conflict chainage is reported in the ALIGNMENT convention
        # (identical to Sections 10/11) — the column was renamed accordingly.
        assert "Alignment Chainage (km)" in raw_df.columns
        assert "Time Gap (s)" in raw_df.columns

        # Rank 1 conflict is the controlling bottleneck BLK_UP_092
        r1 = raw_df.iloc[0]
        assert r1["Leader Resource"] == "BLK_UP_092"
        assert r1["Route-Relative Location (m)"] > 100_000.0
        assert r1["Alignment Chainage (km)"] > 100.0
        assert pytest.approx(138.346, abs=0.1) == r1["Alignment Chainage (km)"]
        assert pytest.approx(138346.0, abs=100.0) == r1["Route-Relative Location (m)"]
        assert r1["Classification"] == "CONTROLLING"

        # Assert non-zero physical location and alignment chainage exist across table rows
        assert (raw_df["Route-Relative Location (m)"] > 0.0).any()
        assert (raw_df["Alignment Chainage (km)"] > 0.0).any()

        # On a contiguous 0-based corridor (07_hsr) alignment equals route-relative,
        # so chainage km equals Location m / 1000 within tolerance.
        chainage_check = (raw_df["Alignment Chainage (km)"] - (raw_df["Route-Relative Location (m)"] / 1000.0)).abs()
        assert (chainage_check < 1e-4).all()

        # Time gap equals Leader Release minus Follower Start
        time_gap_check = (raw_df["Time Gap (s)"] - (raw_df["Leader Release (s)"] - raw_df["Follower Start (s)"])).abs()
        assert (time_gap_check < 1e-3).all()

        # Formatted dataframe checks
        fmt_df = conflict_table.formatted_dataframe
        fmt_r1 = fmt_df.iloc[0]
        assert fmt_r1["Leader Resource"] == "BLK_UP_092"
        assert fmt_r1["Route-Relative Location (m)"] == "138346.0"
        assert fmt_r1["Alignment Chainage (km)"] == "138.35"
        assert "CONTROLLING" in fmt_r1["Classification"]

    def test_reporting_tvs_assessment_hsr_corridor(self) -> None:
        """DEF-09: Assert Section 13 TVS chart contains 14 distinct sequential TVS traces on 07_hsr_140km."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.data.canonical import ResourceInterval, TVSSection
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        # In 07_hsr_140km, links LNK_0180 to LNK_0221 (42 links of 313m each = 13,146m) form the 14 TVS zones (3 links each)
        proj.infrastructure.tvs_sections = [
            TVSSection(
                tvs_id=f"TVS_{i+1:02d}",
                tunnel_id="TUNNEL_01",
                track_id="TRK_01",
                link_intervals=[
                    ResourceInterval(
                        link_id=f"LNK_{180 + i * 3 + k:04d}",
                        start_offset_m=0.0,
                        end_offset_m=313.0,
                    )
                    for k in range(3)
                ],
                release_delay_s=15.0,
            )
            for i in range(14)
        ]

        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        sec_tvs = doc.get_section(ReportSectionId.TVS_ASSESSMENT)
        assert sec_tvs is not None
        assert sec_tvs.is_applicable

        fig_tvs = doc.figures_data[sec_tvs.figure_keys[0]]

        # The Section 13 TVS chart data contains 14 distinct TVS section traces
        occ_traces = [t for t in fig_tvs.data if "Physical Occupation" in (t.name or "")]
        assert len(occ_traces) == 14

        # Distinct sections count on Y-axis
        tvs_ids = [str(t.y[0]) for t in occ_traces]
        assert len(set(tvs_ids)) == 14
        assert tvs_ids[0] == "TVS_01"
        assert tvs_ids[-1] == "TVS_14"

        # Start times are strictly increasing along route
        start_times = [float(t.base[0]) for t in occ_traces]
        for i in range(len(start_times) - 1):
            assert start_times[i] < start_times[i + 1], f"start_times[{i}] ({start_times[i]}) not < start_times[{i+1}] ({start_times[i+1]})"

        # End time > start time and duration > 0
        durations = [float(t.x[0]) for t in occ_traces]
        for i, dur in enumerate(durations):
            assert dur > 0.0
            end_t = start_times[i] + dur
            assert end_t > start_times[i]

        # Duration scales correctly with TVS length and train speed (train decelerates near STN_03)
        assert durations[-1] > durations[0]

        # Y-axis ordering check
        categoryarray = list(fig_tvs.layout.yaxis.categoryarray)
        expected_sections = [f"TVS_{i+1:02d}" for i in range(14)]
        assert categoryarray == expected_sections
        assert fig_tvs.layout.yaxis.autorange == "reversed"

        # v1.8.0 Task 1: TVS chart trace text annotation check
        annotated_traces = [t for t in fig_tvs.data if getattr(t, "text", None)]
        assert len(annotated_traces) == 14
        annotated_tvs_ids = [str(t.text[0]) for t in annotated_traces]
        assert annotated_tvs_ids == [f"TVS_{i+1:02d}" for i in range(14)]

    def test_tvs_capacity_impact_table(self) -> None:
        """v1.8.0 Task 2/3: Assert TVS capacity impact table exists and calculates throughput correctly."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.data.canonical import ResourceInterval, TVSSection
        from headway.reporting.report_models import ReportSectionId
        from headway.reporting.tables import create_tvs_capacity_table
        from headway.ui.simulation_runner import SimulationRunner

        # 1. Integration check on corridor pipeline
        proj, _, _ = load_corrected_variant("07_hsr_140km")
        proj.infrastructure.tvs_sections = [
            TVSSection(
                tvs_id=f"TVS_{i+1:02d}",
                tunnel_id="TUNNEL_01",
                track_id="TRK_01",
                link_intervals=[
                    ResourceInterval(
                        link_id=f"LNK_{180 + i * 3 + k:04d}",
                        start_offset_m=0.0,
                        end_offset_m=313.0,
                    )
                    for k in range(3)
                ],
                release_delay_s=15.0,
            )
            for i in range(14)
        ]

        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)
        sec_tvs = doc.get_section(ReportSectionId.TVS_ASSESSMENT)
        assert sec_tvs is not None
        assert sec_tvs.is_applicable

        # Verify capacity table exists in Section 13
        cap_tbls = [t for t in sec_tvs.tables if t.table_id == "TBL_TVS_CAPACITY"]
        assert len(cap_tbls) == 1
        tbl = cap_tbls[0]
        df = tbl.raw_dataframe

        # Check required columns
        expected_cols = ["Constraint Type", "Governing Zone/Resource", "Minimum Headway (s)", "Theoretical Throughput (tph)", "Status"]
        assert list(df.columns) == expected_cols

        # Check row count (at least 2, 3 with combined)
        assert len(df) >= 2
        tvs_row = df[df["Constraint Type"] == "TVS Ventilation"].iloc[0]
        sig_row = df[df["Constraint Type"] == "Signalling"].iloc[0]

        # Verify TVS row metrics
        h_tvs = float(tvs_row["Minimum Headway (s)"])
        assert h_tvs > 0.0
        expected_tph_tvs = round(3600.0 / h_tvs, 1)
        assert float(tvs_row["Theoretical Throughput (tph)"]) == expected_tph_tvs

        # Verify Signalling row metrics
        h_sig = float(sig_row["Minimum Headway (s)"])
        assert h_sig > 0.0
        expected_tph_sig = round(3600.0 / h_sig, 1)
        assert float(sig_row["Theoretical Throughput (tph)"]) == expected_tph_sig

        # Signalling headway (244.0s) > TVS headway (41.3s), so Signalling governs
        assert h_sig > h_tvs
        assert sig_row["Status"] == "GOVERNING CONSTRAINT"
        assert tvs_row["Status"] == "Non-Governing"

        # Verify dynamic narrative in Section 13
        narrative_text = " ".join(sec_tvs.narrative_paragraphs)
        assert "The TVS system imposes a minimum headway of" in narrative_text
        assert "Because the signalling headway" in narrative_text
        assert "non-governing under normal operations" in narrative_text

        # 2. Synthetic verification of TVS-governing scenario
        synth_tbl = create_tvs_capacity_table(
            tvs_headway_s=300.0,
            signalling_headway_s=180.0,
            tvs_governing_zone="TVS_CRITICAL",
            signalling_governing_resource="SIG_BLK_01",
        )
        synth_df = synth_tbl.raw_dataframe
        synth_tvs = synth_df[synth_df["Constraint Type"] == "TVS Ventilation"].iloc[0]
        synth_sig = synth_df[synth_df["Constraint Type"] == "Signalling"].iloc[0]

        assert synth_tvs["Status"] == "GOVERNING CONSTRAINT"
        assert synth_sig["Status"] == "Non-Governing"
        assert float(synth_tvs["Theoretical Throughput (tph)"]) == 12.0
        assert float(synth_sig["Theoretical Throughput (tph)"]) == 20.0

    def test_reporting_tvs_not_applicable_when_no_tunnels(self) -> None:
        """DEF-09: Assert Section 13 is marked not applicable when project has no tunnels or TVS sections."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        proj.infrastructure.tvs_sections = []
        proj.infrastructure.tunnels = []

        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        sec_tvs = doc.get_section(ReportSectionId.TVS_ASSESSMENT)
        assert sec_tvs is not None
        assert sec_tvs.is_applicable is False
        assert sec_tvs.not_applicable_reason is not None

    def test_reporting_tvs_loud_failure_when_infra_exists_but_trajectory_missing(self) -> None:
        """DEF-09: Assert loud error is raised when TVS infrastructure is present but simulation trajectory is missing."""
        from headway.data.canonical import ResourceInterval, TVSSection
        from tests.corrected_variants import hsr_corridor_signals_at_block_boundaries

        # v1.11.2: the project is only a TVS-infrastructure container here, but it is passed
        # to assemble_report, whose block-geometry audit (ON by default) validates it. Shipped
        # 07 fails that audit by design, so the corrected 07 variant is used.
        proj = hsr_corridor_signals_at_block_boundaries()
        proj.infrastructure.tvs_sections = [
            TVSSection(
                tvs_id="TVS_01",
                tunnel_id="TUNNEL_01",
                track_id="TRK_01",
                link_intervals=[ResourceInterval(link_id="LNK_03", start_offset_m=56000.0, end_offset_m=57000.0)],
            )
        ]

        pkg = _create_synthetic_full_package()
        pkg.metadata["tvs_events"] = []
        pkg.metadata["project"] = proj
        pkg.trajectories = {}

        with pytest.raises(ReportingError) as exc_info:
            ReportAssembler.assemble_report(pkg, project=proj)

        assert "ERR_REPORT_MISSING_TVS_EVENTS" in str(exc_info.value.error_code)

    def test_report_integrity_no_phantom_data_single_service_baseline(self) -> None:
        """v1.8.1 DEF-12/13: Assert that when a project with only SCN_BASELINE and SRV_6000 is processed,
        Section 16 (Scenario Comparison) and Section 7/9 (Mixed-Traffic Matrix) are is_applicable = False,
        and phantom data strings (SCEN_UPGRADE, METRO_COMMUTER, METRO_EXPRESS) do not exist in ReportDocument.
        """
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        assert len(proj.scenarios) == 1
        assert proj.scenarios[0].scenario_id == "SCEN_BASELINE"
        assert len(proj.operations.service_patterns) == 1
        assert proj.operations.service_patterns[0].service_pattern_id == "SRV_6000"

        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        # Section 16 (Scenario Comparison) must be NOT applicable
        sec_cmp = doc.get_section(ReportSectionId.SCENARIO_COMPARISON)
        assert sec_cmp is not None
        assert sec_cmp.is_applicable is False
        assert "Scenario comparison requires at least two scenarios" in (sec_cmp.not_applicable_reason or "")
        assert len(sec_cmp.tables) == 0

        # Section 7/9 (Mixed-Traffic Matrix) must be NOT applicable
        sec_mt = doc.get_section(ReportSectionId.MIXED_TRAFFIC_MATRIX)
        assert sec_mt is not None
        assert sec_mt.is_applicable is False
        assert "Mixed-traffic matrix requires at least two distinct service patterns" in (sec_mt.not_applicable_reason or "")
        assert len(sec_mt.tables) == 0

        # Entire ReportDocument must not contain phantom data strings
        from headway.reporting.json_export import JsonReportExporter
        doc_json = JsonReportExporter.export(doc)
        assert "SCEN_UPGRADE" not in doc_json
        assert "METRO_COMMUTER" not in doc_json
        assert "METRO_EXPRESS" not in doc_json

    def test_platform_occupation_chart_and_table_enhancements(self) -> None:
        """v1.9.0 Part 3 / v1.14.0: platform occupation chart has 3 traces; platform table has the per-platform 7-column format."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        sec_plt = doc.get_section(ReportSectionId.STATION_PLATFORM_OCCUPATION)
        assert sec_plt is not None
        assert sec_plt.is_applicable

        # 1. Assert platform table exists
        plt_tbls = [t for t in sec_plt.tables if t.table_id == "TBL_PLATFORM_OCCUPATION"]
        assert len(plt_tbls) == 1
        tbl = plt_tbls[0]
        df = tbl.raw_dataframe

        # v1.14.0: one row per platform (PlatformSpans parent); segment IDs in "Segments".
        expected_cols = [
            "Platform ID",
            "Station",
            "Total Occupation (s)",
            "Arrival Approach (s)",
            "Passenger Dwell (s)",
            "Departure Clearance (s)",
            "Segments",
            "Overhang (m)",  # v1.15.1: fit-check disclosure (0.0 when the train fits)
        ]
        assert list(df.columns) == expected_cols
        assert list(df["Overhang (m)"]) == [0.0] * 5  # 202 m train, 250 m platforms
        assert len(df) == 5
        assert sorted(df["Platform ID"]) == ["PLT_02", "PLT_03", "PLT_04", "PLT_ADR", "PLT_DJD"]
        assert all(seg == f"{pid}@s1" for pid, seg in zip(df["Platform ID"], df["Segments"]))

        # Check metrics calculation (Total = Approach + Dwell + Clearance)
        for _, row in df.iterrows():
            app = float(row["Arrival Approach (s)"])
            dwell = float(row["Passenger Dwell (s)"])
            clr = float(row["Departure Clearance (s)"])
            tot = float(row["Total Occupation (s)"])
            assert tot == pytest.approx(app + dwell + clr, abs=0.1)

        # 2. Assert chart traces use 3 stacked components
        fig_key = sec_plt.figure_keys[0]
        fig_plt = doc.figures_data[fig_key]
        assert fig_plt.layout.barmode == "stack"
        assert fig_plt.layout.yaxis.title.text == "Occupation Duration (s)"
        assert fig_plt.layout.xaxis.title.text == "Platform ID"

        trace_names = [t.name for t in fig_plt.data]
        assert trace_names == ["Arrival Approach", "Passenger Dwell", "Departure Clearance"]

        app_trace = next(t for t in fig_plt.data if t.name == "Arrival Approach")
        assert getattr(app_trace, "base", None) is None
        # v1.11.0 / Task 4: exact trajectory-derived per-platform approach durations
        # (crossing time of the platform start vs. the recorded standstill arrival).
        assert list(app_trace.y) == pytest.approx(
            [23.203, 23.801, 23.723, 23.723, 23.735], abs=0.15
        )

        dwell_trace = next(t for t in fig_plt.data if t.name == "Passenger Dwell")
        assert getattr(dwell_trace, "base", None) is None
        assert list(dwell_trace.y) == [120.0, 120.0, 120.0, 120.0, 120.0]

        clr_trace = next(t for t in fig_plt.data if t.name == "Departure Clearance")
        assert getattr(clr_trace, "base", None) is None
        # v1.11.0 / Task 4: rear clearance is trajectory-derived (rear leaves platform end)
        # plus the system release delay — no longer a flat placeholder.
        assert list(clr_trace.y) == pytest.approx([32.766] * 5, abs=0.05)

        # 3. Assert dynamic narrative contains calculated max occupation time
        max_tot = df["Total Occupation (s)"].max()
        gov_row = df.loc[df["Total Occupation (s)"].idxmax()]
        gov_plt = gov_row["Platform ID"]
        narrative_text = " ".join(sec_plt.narrative_paragraphs)
        assert f"The longest platform occupation occurred at {gov_plt}" in narrative_text
        assert f"totaling {max_tot:.1f} s" in narrative_text

    def test_uic406_track_clearance_split_and_speeds(self) -> None:
        """v1.9.0 Part 1: Assert clearance_time_s > 0.0 for track blocks and v_in_kmh, v_out_kmh populated."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        # Blocking intervals assertion
        assert len(pkg.blocking_intervals) > 0
        for bi in pkg.blocking_intervals:
            d = bi.decomposition
            assert d is not None
            assert d.geometric_clearance_time_s > 0.0, f"Block {bi.resource_id} has zero clearance time"
            assert hasattr(d, "v_in_kmh")
            assert hasattr(d, "v_out_kmh")
            assert d.v_out_kmh > 0.0, f"Block {bi.resource_id} has zero exit speed"

        # Table assertion
        sec10 = doc.get_section(ReportSectionId.DETAILED_RESOURCE_TIMING)
        assert sec10 is not None
        assert sec10.is_applicable
        tbl10 = sec10.tables[0]
        df10 = tbl10.raw_dataframe
        assert "V_in (km/h)" in df10.columns
        assert "V_out (km/h)" in df10.columns
        assert "Clearance (s)" in df10.columns
        assert (df10["Clearance (s)"] > 0.0).all()

    def test_constrained_block_length_sensitivity_16_cases(self) -> None:
        """v1.9.1: Assert sensitivity chart data contains exactly 16 cases with AS-BUILT pinned."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        study = pkg.sensitivity_result
        assert study is not None
        assert len(study.points) == 16

        expected_x = [
            "AS-BUILT",
            "25m",
            "50m",
            "75m",
            "100m",
            "150m",
            "200m",
            "400m",
            "600m",
            "800m",
            "1000m",
            "1200m",
            "1400m",
            "1600m",
            "1800m",
            "2000m",
        ]
        actual_x = [str(p.parameter_value) for p in study.points]
        assert actual_x == expected_x

        # Assert AS-BUILT matches baseline
        assert study.points[0].headway_s == study.baseline_headway_s
        assert study.points[0].capacity_trains_per_hour == study.baseline_capacity_tph

        # Assert figure data
        sec9 = doc.get_section(ReportSectionId.BLOCK_LENGTH_SENSITIVITY)
        assert sec9 is not None
        assert sec9.is_applicable
        fig_key = sec9.figure_keys[0]
        fig = doc.figures_data[fig_key]
        assert "Constrained Sensitivity Analysis (AS-BUILT Baseline Pinned)" in fig.layout.title.text

        hw_trace = next(t for t in fig.data if t.name == "Minimum Technical Headway [s]")
        cap_trace = next(t for t in fig.data if t.name == "Theoretical Capacity [tph]")
        assert len(hw_trace.x) == 16
        assert len(cap_trace.x) == 16
        assert list(hw_trace.x) == expected_x

        narrative_text = " ".join(sec9.narrative_paragraphs)
        assert "from 25m to 2000m" in narrative_text

    def test_wire_and_audit_numerical_operational_parameters(self) -> None:
        """DEF-15 / v1.9.2: Verify UI numerical and operational parameters propagation."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")

        # Test 1: Planning margin & Monte Carlo replications propagation
        pkg, doc = SimulationRunner.run_simulation_pipeline(
            project=proj,
            running_direction=RunningDirection.FORWARD,
            planning_margin_s=90.0,
            monte_carlo_reps=50,
        )

        assert pkg.metadata["planning_margin_s"] == 90.0
        assert pkg.metadata["monte_carlo_reps"] == 50
        assert len(pkg.metadata["stochastic_headway_samples"]) == 50

        kpis = doc.executive_kpis
        hw = kpis.technical_headway_s
        expected_plan_cap = round(3600.0 / (hw + 90.0), 1)
        assert kpis.planning_capacity_tph == expected_plan_cap
        assert kpis.planning_margin_s == 90.0

        # Assert narrative/KPI dict explicitly contains "Margin: 90"
        kpi_dict = kpis.to_dict()
        narrative_text = " ".join([
            " ".join(sec.narrative_paragraphs) for sec in doc.sections.values()
        ])
        assert "Margin: 90" in str(kpi_dict) or "Margin: 90" in narrative_text

        # Assert Section 15 explicitly mentions monte_carlo_reps
        sec15 = doc.get_section(ReportSectionId.STOCHASTIC_RELIABILITY)
        assert sec15 is not None
        sec15_text = " ".join(sec15.narrative_paragraphs)
        assert "50" in sec15_text
        assert "50" in sec15.tables[0].title or "50" in str(sec15.tables[0].raw_dataframe)

        # Test 2: dt_s and max_duration_s propagation
        pkg2, _ = SimulationRunner.run_simulation_pipeline(
            project=proj,
            running_direction=RunningDirection.FORWARD,
            dt_s=0.5,
            max_duration_s=200.0,
        )

        assert pkg2.metadata["dt_s"] == 0.5
        assert pkg2.metadata["max_duration_s"] == 200.0
        traj = pkg2.trajectories["TRN_LEADER"]
        assert abs(len(traj.samples) - 400) <= 2  # exactly 401 samples

    def test_section_11_signal_provenance_and_fallbacks(self) -> None:
        """v1.10.0: Assert Section 11 Signal Provenance columns, primary lookup, and fallback chainage matching."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        # 1. Primary method on 05_comprehensive_line (BLK_UP_01 -> SIG_UP_01 / SIG_UP_02)
        proj, _, _ = load_corrected_variant("05_comprehensive_line")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        sec11 = doc.get_section(ReportSectionId.GEOMETRY_PROVENANCE)
        assert sec11 is not None
        assert sec11.is_applicable
        prov_table = sec11.tables[0]

        expected_cols = [
            "Resource ID",
            "Type",
            "Physical Chainage (km)",
            "Length (m)",
            "Physical End Chainage (km)",
            "Entry Signal ID",
            "Entry Signal Ch. (km)",
            "Exit Signal ID",
            "Exit Signal Ch. (km)",
        ]
        # v1.14.5: Geometry Source, Dataset ID, Version and Baseline Invariant removed from the register.
        assert list(prov_table.columns) == expected_cols
        for col in ("Geometry Source", "Dataset ID", "Version", "Baseline Invariant"):
            assert col not in prov_table.columns

        first_row = prov_table.raw_dataframe.iloc[0]
        assert first_row["Resource ID"] == "BLK_UP_01"
        assert first_row["Entry Signal ID"] == "SIG_UP_01"
        assert first_row["Exit Signal ID"] == "SIG_UP_02"
        assert float(first_row["Entry Signal Ch. (km)"]) > 0.0
        assert float(first_row["Exit Signal Ch. (km)"]) > 0.0
        assert float(first_row["Entry Signal Ch. (km)"]) == pytest.approx(0.050, abs=1e-3)
        assert float(first_row["Exit Signal Ch. (km)"]) == pytest.approx(3.050, abs=1e-3)

        # 2. Fallback method: when blocks lack explicit signal IDs, fallback locates signals by
        # chainage. v1.11.2: the fallback is TRACK-AWARE for entry and exit (shared with
        # pre-simulation validation), and is exercised in FORWARD and REVERSE.
        import copy

        from headway.signalling.block_geometry_validation import (
            ERR_BLOCK_NO_EXIT_SIGNAL,
            BlockGeometryValidationError,
        )

        # (a) Every signal id stripped: the two turnaround blocks and the siding exit onto
        # ANOTHER track, which v1.11.1 borrowed silently; now exactly those three raise, and
        # the entry fallback produces no span mismatch on any other block.
        proj_no_sigs = copy.deepcopy(proj)
        for b in proj_no_sigs.signalling.blocks:
            b.entry_signal_id = None
            b.exit_signal_id = None
        for direction in (RunningDirection.FORWARD, RunningDirection.REVERSE):
            with pytest.raises(BlockGeometryValidationError) as excinfo:
                SimulationRunner.run_simulation_pipeline(proj_no_sigs, direction)
            assert excinfo.value.error_code == ERR_BLOCK_NO_EXIT_SIGNAL
            assert sorted((f.code, f.block_id) for f in excinfo.value.findings) == [
                (ERR_BLOCK_NO_EXIT_SIGNAL, "BLK_DN_07"),
                (ERR_BLOCK_NO_EXIT_SIGNAL, "BLK_SD_01"),
                (ERR_BLOCK_NO_EXIT_SIGNAL, "BLK_UP_10"),
            ]

        # (b) Strip every block whose boundaries exist on its own track (all but those three):
        # the fallback must recover the original signals, on the right track and at the
        # right end (DN blocks run against chainage), identically in both directions.
        explicit = {b.block_id: (b.entry_signal_id, b.exit_signal_id) for b in proj.signalling.blocks}
        keep = {"BLK_DN_07", "BLK_SD_01", "BLK_UP_10"}
        proj_fb = copy.deepcopy(proj)
        for b in proj_fb.signalling.blocks:
            if b.block_id not in keep:
                b.entry_signal_id = None
                b.exit_signal_id = None
        for direction in (RunningDirection.FORWARD, RunningDirection.REVERSE):
            pkg_fb, doc_fb = SimulationRunner.run_simulation_pipeline(proj_fb, direction)
            sec11_fb = doc_fb.get_section(ReportSectionId.GEOMETRY_PROVENANCE)
            assert sec11_fb is not None
            df_fb = sec11_fb.tables[0].raw_dataframe
            fb_first = df_fb.iloc[0]

            assert fb_first["Resource ID"] == "BLK_UP_01"
            assert fb_first["Entry Signal ID"] == "SIG_UP_01"
            assert fb_first["Exit Signal ID"] == "SIG_UP_02"
            assert float(fb_first["Entry Signal Ch. (km)"]) == pytest.approx(0.050, abs=1e-3)
            assert float(fb_first["Exit Signal Ch. (km)"]) == pytest.approx(3.050, abs=1e-3)
            blocks_fb = df_fb[df_fb["Type"] == "TRACK_BLOCK"].set_index("Resource ID")
            for bid, (en, ex) in explicit.items():
                assert (blocks_fb.loc[bid, "Entry Signal ID"], blocks_fb.loc[bid, "Exit Signal ID"]) == (en, ex), (
                    direction, bid)


    def test_section_11_physical_end_chainage(self) -> None:
        """v1.10.1: Assert Section 11 Physical End Chainage (km) column exists and equals start + length / 1000."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        sec11 = doc.get_section(ReportSectionId.GEOMETRY_PROVENANCE)
        assert sec11 is not None
        assert sec11.is_applicable
        prov_table = sec11.tables[0]
        raw_df = prov_table.raw_dataframe

        # Column must exist and sit immediately after Length (m) and before Entry Signal ID
        assert "Physical End Chainage (km)" in prov_table.columns
        cols = list(prov_table.columns)
        assert cols.index("Physical End Chainage (km)") == cols.index("Length (m)") + 1
        assert cols.index("Physical End Chainage (km)") == cols.index("Entry Signal ID") - 1

        # Assert the math holds for every row: end == round(start + length_m / 1000, 3)
        for _, row in raw_df.iterrows():
            expected_end = round(float(row["Physical Chainage (km)"]) + float(row["Length (m)"]) / 1000.0, 3)
            assert float(row["Physical End Chainage (km)"]) == expected_end

        # Spot-check known geometry values on 07_hsr_140km
        first = raw_df.iloc[0]
        assert first["Resource ID"] == "BLK_UP_001"
        assert float(first["Physical End Chainage (km)"]) == pytest.approx(1.252, abs=1e-9)

        last = raw_df.iloc[-1]
        assert last["Resource ID"] == "BLK_UP_092"
        assert float(last["Physical End Chainage (km)"]) == pytest.approx(140.0, abs=1e-9)

        # Formatted output renders 3-decimal precision
        fmt_df = prov_table.formatted_dataframe
        assert fmt_df.iloc[0]["Physical End Chainage (km)"] == "1.252"
        assert fmt_df.iloc[-1]["Physical End Chainage (km)"] == "140.000"

    def test_section_11_physical_end_chainage_fallback_for_legacy_records(self) -> None:
        """v1.10.1: Legacy ResourceProvenanceRecord without explicit end chainage is derived in tables."""
        rec = ResourceProvenanceRecord(
            resource_id="BLK_LEGACY",
            resource_type="TRACK_BLOCK",
            physical_chainage_km=0.557,
            resource_length_m=600.0,
            geometry_source="INTEG_MODEL",
            dataset_id="DS_INTEG_01",
            dataset_version="2.1.0",
            is_baseline_geometry=True,
        )
        tbl = create_resource_geometry_provenance_table([rec])
        assert "Physical End Chainage (km)" in tbl.columns
        assert float(tbl.raw_dataframe.iloc[0]["Physical End Chainage (km)"]) == pytest.approx(1.157, abs=1e-9)
        assert tbl.formatted_dataframe.iloc[0]["Physical End Chainage (km)"] == "1.157"


    def test_blocking_stairway_legend_uses_actual_service_id_no_phantom(self) -> None:
        """v1.10.2 / DEF-17: Section blocking stairway legend uses actual service pattern ID and no phantom SVC_CORRIDOR."""
        # v1.11.2: runs on the corrected in-memory variant (tests/corrected_variants.py); the shipped example raises a named ERR_* (tests/unit/test_v1112_bidirectional_integrity.py).
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, RunningDirection.FORWARD)

        # 1. Metadata carries the actual service pattern / train type identity
        assert pkg.metadata.get("active_service_pattern_id") == "SRV_6000"
        assert pkg.metadata.get("train_type_id") == "TRN_HSR"

        # 2. Section blocking stairway figure trace names contain the actual service pattern ID or train type ID
        sec_stair = doc.get_section(ReportSectionId.BLOCKING_STAIRWAY)
        assert sec_stair is not None
        assert sec_stair.is_applicable
        fig_stair = doc.figures_data[sec_stair.figure_keys[0]]
        trace_names = [str(t.name) for t in fig_stair.data]
        assert len(trace_names) >= 2

        joined_names = " ".join(trace_names)
        assert not any("SVC_CORRIDOR" in name for name in trace_names)
        assert ("SRV_6000" in joined_names) or ("TRN_HSR" in joined_names)

        # 3. Hover templates must not carry the phantom label either
        for t in fig_stair.data:
            ht = str(t.hovertemplate or "")
            assert "SVC_CORRIDOR" not in ht

        # 4. All Figure traces across the whole report must be free of the phantom label
        for fig in doc.figures_data.values():
            for t in getattr(fig, "data", []):
                assert "SVC_CORRIDOR" not in str(getattr(t, "name", ""))

    def test_blocking_stairway_fallback_labels_when_no_metadata(self) -> None:
        """v1.10.2 / DEF-17: Figure falls back to TRN_LEADER/TRN_FOLLOWER when no service identity is supplied."""
        from headway.reporting.charts_blocking import create_blocking_stairway_figure

        class _PhantomlessHeadwayResult:
            leader_service_id = None
            follower_service_id = None
            running_direction = RunningDirection.FORWARD
            headway_s = 120.0
            controlling_conflicts = []

        pkg = _create_synthetic_full_package()
        primary_hw = next(iter(pkg.headway_results.values()))
        fig = create_blocking_stairway_figure(primary_hw, leader_label_id=None, follower_label_id=None)
        names = [str(t.name) for t in fig.data]
        assert names[0].startswith("Leader Train (")
        assert names[1].startswith("Follower Train (")
        assert not any("SVC_CORRIDOR" in n for n in names)
        # Synthetic package uses METRO_1 / METRO_2 service ids from fixture
        assert names[0] == "Leader Train (METRO_1)"
        assert names[1].startswith("Follower Train (METRO_2) [Shifted +")



_DIRS = [RunningDirection.FORWARD, RunningDirection.REVERSE]


def _replace_block(pkg, block_id, **changes):
    import dataclasses

    recs = pkg.metadata["provenance_records"]
    assert any(r.resource_id == block_id for r in recs), block_id
    pkg.metadata["provenance_records"] = [
        dataclasses.replace(r, **changes) if r.resource_id == block_id else r for r in recs
    ]


@pytest.mark.parametrize("direction", _DIRS, ids=lambda d: d.name)
class TestReportLevelBlockGeometryAuditV1112:
    """v1.11.2 / item 2: the report-level block-geometry audit for packages that did NOT go
    through SimulationRunner (no pipeline validation). Every package here is built from
    scratch by ``_create_synthetic_full_package`` and assembled with the DEFAULT ReportConfig
    and NO project — the public-API path. Strict: invalid geometry raises."""

    def test_valid_synthetic_package_assembles(self, direction):
        assert ReportAssembler.assemble_report(_create_synthetic_full_package(direction)) is not None

    def test_length_mismatch_raises(self, direction):
        pkg = _create_synthetic_full_package(direction)
        _replace_block(pkg, "BLK_03", resource_length_m=750.0)  # signals 1.8 -> 2.4 km = 600 m
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"
        msg = str(excinfo.value)
        assert "BLK_03" in msg and "750.0 m" in msg and "600.0 m" in msg

    def test_tolerance_is_one_metre(self, direction):
        pkg = _create_synthetic_full_package(direction)
        _replace_block(pkg, "BLK_03", resource_length_m=600.9)
        assert ReportAssembler.assemble_report(pkg) is not None
        _replace_block(pkg, "BLK_03", resource_length_m=601.5)
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"

    def test_missing_exit_boundary_raises(self, direction):
        pkg = _create_synthetic_full_package(direction)
        _replace_block(pkg, "BLK_04", exit_signal_id="N/A", exit_signal_chainage_km=None)
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_NO_EXIT_SIGNAL"
        assert "BLK_04" in str(excinfo.value)

    def test_missing_entry_signal_uses_recorded_entry_end(self, direction):
        # Runner packages record the block's entry end (direction of travel) when no entry
        # signal resolves on the block's own track: entry id "N/A", chainage = entry end.
        pkg = _create_synthetic_full_package(direction)
        _replace_block(pkg, "BLK_02", entry_signal_id="N/A", entry_signal_chainage_km=1.2)
        assert ReportAssembler.assemble_report(pkg) is not None
        _replace_block(pkg, "BLK_02", entry_signal_chainage_km=1.0)  # 1.0 -> 1.8 = 800 m
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"
        assert "entry 'block entry end' @ 1.000 km" in str(excinfo.value)

    def test_no_entry_information_uses_block_end_opposite_the_exit(self, direction):
        # External package with no entry info at all: the entry end is the block end opposite
        # the exit, whichever way the block runs.
        pkg = _create_synthetic_full_package(direction)
        # (a) block running WITH chainage: 1.2 -> 1.8, exit at 1.8 -> entry 1.2, 600 m.
        _replace_block(pkg, "BLK_02", entry_signal_id="N/A", entry_signal_chainage_km=None)
        assert ReportAssembler.assemble_report(pkg) is not None
        # (b) block running AGAINST chainage (a DN-line block): exit at the low end 1.2 ->
        # entry is the high end 1.8, 600 m. The v1.11.2-pre rule (always the low-chainage
        # start) measured 0 m here and raised falsely.
        _replace_block(pkg, "BLK_02", exit_signal_chainage_km=1.2)
        assert ReportAssembler.assemble_report(pkg) is not None
        # A wrong length is still caught from the correct end.
        _replace_block(pkg, "BLK_02", physical_end_chainage_km=2.0)  # entry 2.0 -> exit 1.2 = 800 m
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"
        assert "entry 'block entry end' @ 2.000 km" in str(excinfo.value)

    def test_turnaround_block_is_checked_against_path_span(self, direction):
        # A turnaround block (05 BLK_UP_10 shape): signal chainages 24.05 -> 24.95 km (900 m
        # delta) but a 1000 m along-track path via the line reversal.
        turn = dict(physical_chainage_km=24.0, resource_length_m=1000.0, entry_signal_chainage_km=24.05,
                    exit_signal_chainage_km=24.95, signal_path_span_m=1000.0, signal_path_is_turnaround=True)
        pkg = _create_synthetic_full_package(direction)
        _replace_block(pkg, "BLK_05", **turn)
        assert ReportAssembler.assemble_report(pkg) is not None
        # Path span disagreeing with the length is caught ...
        _replace_block(pkg, "BLK_05", signal_path_span_m=1100.0)
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"
        assert "turnaround path span 1100.0 m" in str(excinfo.value)
        # ... and without the turnaround flag the chainage delta (900 m) is used -> mismatch.
        _replace_block(pkg, "BLK_05", signal_path_span_m=1000.0, signal_path_is_turnaround=False)
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert "signal chainage span 900.0 m" in str(excinfo.value)

    def test_supplied_project_is_validated_with_pipeline_rules(self, direction):
        from headway.signalling.block_geometry_validation import BlockGeometryValidationError
        from headway.ui.file_manager import FileManager
        from tests.corrected_variants import single_track_signal_to_signal

        shipped_01, _, _ = FileManager.load_example_project("01_single_track")
        with pytest.raises(BlockGeometryValidationError) as excinfo:
            ReportAssembler.assemble_report(_create_synthetic_full_package(direction), project=shipped_01)
        assert excinfo.value.error_code == "ERR_BLOCK_GEOMETRY_MISMATCH"
        assert {f.block_id for f in excinfo.value.findings} == {"BLK_01"}
        assert ReportAssembler.assemble_report(
            _create_synthetic_full_package(direction), project=single_track_signal_to_signal()
        ) is not None

    def test_session_fallback_project_is_not_audited_but_bound_project_is(self, direction, monkeypatch):
        """Only a project bound to the call (argument / ``package.metadata["project"]``) is
        audited. The UI session project is global state unrelated to the package; auditing it
        made unrelated report tests fail depending on which example a previous test loaded."""
        from headway.signalling.block_geometry_validation import BlockGeometryValidationError
        from headway.ui.file_manager import FileManager
        from headway.ui.state import session_state

        shipped_01, _, _ = FileManager.load_example_project("01_single_track")
        monkeypatch.setattr(session_state, "current_project", shipped_01, raising=False)
        assert ReportAssembler.assemble_report(_create_synthetic_full_package(direction)) is not None

        pkg = _create_synthetic_full_package(direction)
        pkg.metadata["project"] = shipped_01
        with pytest.raises(BlockGeometryValidationError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert {f.block_id for f in excinfo.value.findings} == {"BLK_01"}

        # The package's own provenance is still audited with the session fallback active.
        pkg = _create_synthetic_full_package(direction)
        _replace_block(pkg, "BLK_03", resource_length_m=750.0)
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"

    def test_stored_runner_package_reassembly_is_audited(self, direction):
        """Results / Reports tabs re-assemble ``session_state.latest_result_package`` with no
        project. A runner package (05 turnaround variant: exercises the turnaround path span)
        re-assembles cleanly; the same package with tampered geometry raises."""
        from headway.ui.simulation_runner import SimulationRunner
        from tests.corrected_variants import comprehensive_line_with_explicit_turnaround_exits

        pkg, _doc = SimulationRunner.run_simulation_pipeline(
            comprehensive_line_with_explicit_turnaround_exits(), running_direction=direction,
            simulation_mode="Full Integrated Suite",
        )
        recs = {r.resource_id: r for r in pkg.metadata["provenance_records"]}
        assert recs["BLK_UP_10"].signal_path_is_turnaround and recs["BLK_UP_10"].signal_path_span_m == pytest.approx(1000.0)
        assert recs["BLK_DN_07"].signal_path_is_turnaround and recs["BLK_DN_07"].signal_path_span_m == pytest.approx(4000.0)
        assert not recs["BLK_UP_03"].signal_path_is_turnaround
        assert ReportAssembler.assemble_report(package=pkg) is not None
        _replace_block(pkg, "BLK_UP_03", resource_length_m=recs["BLK_UP_03"].resource_length_m + 250.0)
        with pytest.raises(ReportingError) as excinfo:
            ReportAssembler.assemble_report(package=pkg)
        assert excinfo.value.error_code == "ERR_BLOCK_LENGTH_MISMATCH"
        assert "BLK_UP_03" in str(excinfo.value)


# ─────────────────────────────────────────────────────────────────────────────
# v1.11.3 — Signalling parameter reconciliation (Summary card vs 7-component table)
# ─────────────────────────────────────────────────────────────────────────────


def _signalling_variant_dir(dst: Path, sighting, setup, sys_release, block_release) -> Path:
    """Copy example 06 workbooks, set SignallingSystem timing and per-block RELEASE_DELAY_S.

    ``block_release=None`` blanks every Blocks.RELEASE_DELAY_S cell (inherit system value).
    Shipped example files are never modified.
    """
    src = Path(__file__).resolve().parents[2] / "examples" / "06_multilink_blocks"
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.glob("*.xlsx"):
        _shutil.copy(f, dst / f.name)
    sig = dst / "02_Signalling.xlsx"
    wb = openpyxl.load_workbook(sig)
    ss = wb["SignallingSystem"]
    hdr = [c.value for c in ss[1]]
    data_row = next(r for r in range(2, ss.max_row + 1) if isinstance(ss.cell(r, 1).value, str) and not str(ss.cell(r, 1).value).startswith(("(", "[")))
    for col, val in (("SIGHTING_TIME_S", sighting), ("ROUTE_SETUP_TIME_S", setup), ("RELEASE_DELAY_S", sys_release)):
        ss.cell(data_row, hdr.index(col) + 1).value = val
    bl = wb["Blocks"]
    bhdr = [c.value for c in bl[1]]
    j = bhdr.index("RELEASE_DELAY_S") + 1
    for r in range(2, bl.max_row + 1):
        bid = bl.cell(r, 1).value
        if isinstance(bid, str) and bid.startswith("BLK"):
            bl.cell(r, j).value = block_release
    wb.save(sig)
    return dst


def _run_variant(variant_dir: Path, direction: RunningDirection):
    from headway.ui.file_manager import FileManager
    from headway.ui.simulation_runner import SimulationRunner

    project, _report, _files = FileManager.import_excel_files([str(p) for p in sorted(variant_dir.glob("*.xlsx"))])
    assert project is not None
    pkg, doc = SimulationRunner.run_simulation_pipeline(project, running_direction=direction)
    return project, pkg, doc


_DIRECTIONS = [RunningDirection.FORWARD, RunningDirection.REVERSE]


class TestSignallingParameterReconciliationV1113:
    """v1.11.3: the Executive Summary card and the 7-component table are driven by the same values."""

    @pytest.fixture(scope="class")
    def audit_values_dir(self, tmp_path_factory):
        # Forensic-audit values: Sighting 1.0 s, Setup 5.0 s, Release 4.0 s; blocks inherit.
        return _signalling_variant_dir(tmp_path_factory.mktemp("audit_vals"), 1.0, 5.0, 4.0, None)

    @pytest.fixture(scope="class")
    def override_dir(self, tmp_path_factory):
        # Project-8000 situation: system release 4.0 s, every block overrides with 5.0 s.
        return _signalling_variant_dir(tmp_path_factory.mktemp("override"), 1.0, 5.0, 4.0, 5.0)

    @pytest.mark.parametrize("direction", _DIRECTIONS, ids=lambda d: d.name)
    def test_signalling_parameters_consistent_across_sections(self, audit_values_dir, direction):
        _project, pkg, doc = _run_variant(audit_values_dir, direction)
        summary = doc.infrastructure
        assert summary is not None
        # Summary card shows the workbook values.
        assert (summary.sighting_time_s, summary.route_setup_time_s, summary.resource_release_delay_s) == (1.0, 5.0, 4.0)
        assert summary.driver_reaction_time_s == 4.0

        origin = pkg.metadata["signalling_timing"]["origin_block_id"]
        # v1.15.4: blocking intervals now also include the TVS_SECTION intervals (06 has TVS_01).
        # The signalling timing parameters apply to the track blocks; TVS rows carry the TVS
        # timing (no setup/sighting extension, release = the TVS RELEASE_DELAY_S), checked below.
        block_ids = set(pkg.metadata["signalling_timing"]["block_release_delay_s"])
        tvs_release = pkg.metadata["signalling_timing"]["tvs_release_delay_s"]
        assert tvs_release == {"TVS_01": 15.0}
        non_origin = [iv for iv in pkg.metadata["blocking_intervals"] if iv.resource_id != origin and iv.resource_id in block_ids]
        assert non_origin, "need at least one non-origin block"
        for iv in non_origin:
            decomposition = iv.decomposition
            assert decomposition.setup_time_s == summary.route_setup_time_s
            assert decomposition.release_time_s == summary.resource_release_delay_s
            assert decomposition.approach_time_s == summary.sighting_time_s + 4.0
            assert decomposition.approach_time_s == summary.approach_time_s
        tvs_ivs = [iv for iv in pkg.metadata["blocking_intervals"] if iv.resource_id in tvs_release]
        assert [iv.resource_id for iv in tvs_ivs] == ["TVS_01"]
        assert tvs_ivs[0].decomposition.setup_time_s == 0.0
        assert tvs_ivs[0].decomposition.release_time_s == 15.0
        # every interval is the origin block, a non-origin block or a TVS (nothing unclassified)
        assert {iv.resource_id for iv in pkg.metadata["blocking_intervals"]} == (
            {iv.resource_id for iv in non_origin} | {"TVS_01", origin}
        )

        # The rendered Section 10 table carries the same numbers.
        tbl = doc.sections[ReportSectionId.DETAILED_RESOURCE_TIMING].tables[0]
        df = tbl.raw_dataframe
        rows = df[(df["Resource ID"] != origin) & df["Resource ID"].isin(block_ids)]
        assert set(rows["Setup (s)"]) == {5.0}
        assert set(rows["Approach (s)"]) == {5.0}
        assert set(rows["Release (s)"]) == {4.0}
        # v1.15.6: Section 10 lists TRACK_BLOCK rows only; the TVS timing (setup 0, release 15 s)
        # stays covered on the TVS interval above.
        tvs_rows = df[df["Resource ID"].astype(str).str.replace("★", "").str.strip().isin(tvs_release)]
        assert tvs_rows.empty
        assert set(df["Category"]) == {"TRACK_BLOCK"}
        assert summary.release_override_note is None

    @pytest.mark.parametrize("direction", _DIRECTIONS, ids=lambda d: d.name)
    def test_approach_footnote_in_card_and_table(self, audit_values_dir, direction):
        _project, pkg, doc = _run_variant(audit_values_dir, direction)
        summary = doc.infrastructure
        assert summary.approach_footnote.startswith("Approach time in detailed tables = Sighting + 4.0s reaction")
        sec10 = doc.sections[ReportSectionId.DETAILED_RESOURCE_TIMING]
        note = sec10.tables[0].metadata["footnote"]
        assert note.startswith("Approach = Sighting (1.0s) + Driver Reaction (4.0s)")
        assert pkg.metadata["signalling_timing"]["origin_block_id"] in note
        assert note in sec10.narrative_paragraphs
        html = HtmlReportRenderer.render(doc, embed_interactive_plotly=False)
        assert "Approach time in detailed tables = Sighting + 4.0s reaction" in html
        assert "Approach = Sighting (1.0s) + Driver Reaction (4.0s)" in html
        assert "Sighting / Setup / Release" in html

    @pytest.mark.parametrize("direction", _DIRECTIONS, ids=lambda d: d.name)
    def test_per_block_release_override_is_disclosed(self, override_dir, direction):
        _project, pkg, doc = _run_variant(override_dir, direction)
        summary = doc.infrastructure
        n_blocks = len(pkg.metadata["signalling_timing"]["block_release_delay_s"])
        assert summary.resource_release_delay_s == 4.0  # system value
        assert summary.block_release_overrides == ((5.0, n_blocks),)
        assert f"5.0 s on {n_blocks} of {n_blocks} blocks" in summary.release_override_note
        assert "no block uses the system default (4.0 s)" in summary.release_override_note
        # v1.15.4: TVS_SECTION intervals (06: TVS_01) carry the TVS release delay, not the block one.
        tvs_release = pkg.metadata["signalling_timing"]["tvs_release_delay_s"]
        for iv in pkg.metadata["blocking_intervals"]:
            if iv.resource_id in tvs_release:
                assert iv.decomposition.release_time_s == tvs_release[iv.resource_id] == 15.0
                continue
            assert iv.decomposition.release_time_s == 5.0  # table == disclosed per-block value
        note = doc.sections[ReportSectionId.DETAILED_RESOURCE_TIMING].tables[0].metadata["footnote"]
        assert f"per-block override 5.0 s on {n_blocks} of {n_blocks} blocks" in note

    def test_blank_block_release_inherits_system_value(self, tmp_path):
        from headway.ui.file_manager import FileManager

        d = _signalling_variant_dir(tmp_path / "inherit", 8.0, 3.0, 6.0, None)
        project, _r, _f = FileManager.import_excel_files([str(p) for p in sorted(d.glob("*.xlsx"))])
        assert project.signalling.system.release_delay_s == 6.0
        assert {b.release_delay_s for b in project.signalling.blocks} == {6.0}

    def test_explicit_block_release_wins_over_system_value(self, tmp_path):
        from headway.ui.file_manager import FileManager

        d = _signalling_variant_dir(tmp_path / "explicit", 8.0, 3.0, 6.0, 2.5)
        project, _r, _f = FileManager.import_excel_files([str(p) for p in sorted(d.glob("*.xlsx"))])
        assert {b.release_delay_s for b in project.signalling.blocks} == {2.5}

    def test_package_without_signalling_timing_has_no_footnotes(self):
        pkg = _create_synthetic_full_package()
        pkg.metadata.pop("signalling_timing", None)
        doc = ReportAssembler.assemble_report(pkg, config=ReportConfig())
        if doc.infrastructure is not None:
            assert doc.infrastructure.approach_footnote is None
            assert doc.infrastructure.release_override_note is None
        sec10 = doc.sections.get(ReportSectionId.DETAILED_RESOURCE_TIMING)
        if sec10 is not None:
            for t in sec10.tables:
                assert "footnote" not in (t.metadata or {})


# ─────────────────────────────────────────────────────────────────────────────
# v1.12.0 — simulation, envelope and speed chart are scoped to ROUTE_LINK_SEQUENCE
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE])
def test_speed_chart_respects_route_link_sequence(direction, tmp_path):
    from headway.ui.simulation_runner import SimulationRunner
    from tests import route_scope_project as rsp

    project = rsp.load_route_scope_project(tmp_path / "proj")
    assert len(project.infrastructure.track_links) == 100
    assert list(project.operations.service_patterns[0].route_link_sequence) == rsp.ROUTE

    pkg, doc = SimulationRunner.run_simulation_pipeline(project, running_direction=direction)
    route_m = rsp.ROUTE_LENGTH_M  # 9050 m (network 90500 m)

    # Envelope: built from the 10 route links only — first point 0, last point route length,
    # one constant-speed step (2 points) per link, speeds = route limits only (no 60 km/h).
    env = pkg.metadata["permissible_speed_envelope"]
    assert env[0]["route_distance_m"] == pytest.approx(0.0, abs=1e-6)
    assert env[-1]["route_distance_m"] == pytest.approx(route_m, abs=1.0)
    assert len(env) == 2 * len(rsp.ROUTE) == 20
    assert {p["max_speed_kmh"] for p in env} == {80.0, 120.0}
    assert [lnk.link_id for lnk in pkg.metadata["track_links"]] == rsp.ROUTE
    assert pkg.metadata["route_link_ids"] == rsp.ROUTE
    assert pkg.metadata["route_length_m"] == pytest.approx(route_m, abs=1e-6)
    assert pkg.metadata["network_track_link_count"] == 100
    assert doc.infrastructure.total_links == 100  # summary still counts the network, not the route

    # Trajectory spans exactly the route (forward route axis; REVERSE decreases).
    samples = next(iter(pkg.trajectories.values())).samples
    xs_traj = [s.front_distance_m for s in samples]
    assert min(xs_traj) == pytest.approx(0.0, abs=1.0)
    assert max(xs_traj) == pytest.approx(route_m, abs=1.0)
    if direction == RunningDirection.REVERSE:
        assert xs_traj[0] > xs_traj[-1]
    else:
        assert xs_traj[0] < xs_traj[-1]

    # Only the 10 route blocks are occupied.
    assert {iv.resource_id for iv in pkg.metadata["blocking_intervals"]} == {
        f"BLK_{k:03d}" for k in range(rsp.ROUTE_FIRST, rsp.ROUTE_LAST + 1)
    }

    # Chart: x in km over 0 .. route length; envelope y = route limits; REVERSE axis inverted.
    fig = doc.figures_data["fig_speed_alignment"]
    env_tr = next(t for t in fig.data if t.name == "Permissible Speed Envelope")
    spd_tr = next(t for t in fig.data if str(t.name).startswith("Simulated Speed"))
    env_x = [x for x in env_tr.x if x is not None]
    spd_x = [x for x in spd_tr.x if x is not None]
    assert min(env_x) == pytest.approx(0.0, abs=1e-3)
    assert max(env_x) == pytest.approx(route_m / 1000.0, abs=1e-3)
    assert len(env_x) == 20
    assert min(spd_x) == pytest.approx(0.0, abs=1e-3)
    assert max(spd_x) == pytest.approx(route_m / 1000.0, abs=1e-3)
    assert set(env_tr.y) == {80.0, 120.0}
    assert max(spd_tr.y) <= 120.0 + 1e-6
    assert fig.layout.xaxis.autorange == ("reversed" if direction == RunningDirection.REVERSE else None)

    # Axis consistency: on the forward route axis the first route link (LNK_046, 120 km/h)
    # sits at x = 0 and the last (LNK_055, 80 km/h) at x = route length, in BOTH directions.
    pts = sorted(zip(env_x, env_tr.y))
    first_len_km = rsp.link_len(rsp.ROUTE_FIRST) / 1000.0
    last_len_km = rsp.link_len(rsp.ROUTE_LAST) / 1000.0
    assert {y for x, y in pts if x < first_len_km - 1e-6} == {120.0}
    assert {y for x, y in pts if x > route_m / 1000.0 - last_len_km + 1e-6} == {80.0}


class TestTvsHeadwaySeparationV1155:
    """v1.15.5: the Executive KPIs (Technical Minimum Headway, capacity, Controlling Bottleneck)
    report the normal block headway; the emergency TVS headway is kept out of the headline KPIs.
    04_tunnel_tvs: normal 121.0 s / BLK_T01 (FORWARD), 118.0 s / BLK_T02 (REVERSE); emergency
    TVS headway 140.0 s, which drives only the Pass 2 dispatch (stairway follower shift)."""

    @pytest.mark.parametrize(
        "direction, normal_s, bottleneck",
        [(RunningDirection.FORWARD, 121.0, "BLK_T01"), (RunningDirection.REVERSE, 118.0, "BLK_T02")],
        ids=["FORWARD", "REVERSE"],
    )
    def test_04_executive_kpis_use_normal_block_headway(self, direction, normal_s, bottleneck):
        import re

        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("04_tunnel_tvs")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction)
        metrics = pkg.metadata["technical_headway_metrics"]
        assert metrics["normal_headway_s"] == pytest.approx(normal_s)
        assert metrics["emergency_tvs_headway_s"] == pytest.approx(140.0)
        assert metrics["effective_dispatch_headway_s"] == pytest.approx(140.0)

        kpis = doc.executive_kpis
        assert kpis.technical_headway_s == pytest.approx(normal_s)  # not the 140.0 s TVS headway
        assert kpis.controlling_bottleneck_id == bottleneck
        assert kpis.theoretical_capacity_tph == pytest.approx(round(3600.0 / normal_s, 1))

        # Rendered KPI cards: normal values only, no TVS text, no extra card.
        page = HtmlReportRenderer.render(doc, embed_interactive_plotly=False)
        grid = page[page.index("<div class='kpi-grid'>"):]
        grid = grid[:grid.index("<div class='two-col-grid'>")]
        assert f"{normal_s:.1f} <span class='kpi-unit'>s</span>" in grid
        assert bottleneck in grid
        assert not any(w in grid for w in ("TVS", "Ventilation", "mergency", "140.0"))
        assert len(re.findall(r"<div class='kpi-card[ ']", grid)) == 7
        assert [w["code"] for w in pkg.metadata["warnings"]] == []

        # Section 13 compares the TVS against the normal signalling headway (H_sig).
        tvs_text = " ".join(doc.sections[ReportSectionId.TVS_ASSESSMENT].narrative_paragraphs)
        assert f"technical signalling line headway of {normal_s:.1f} s" in tvs_text
        assert f"the signalling headway ({normal_s:.1f} s)" in tvs_text

        # Stairway (v1.15.6): follower shifted by the normal headway; annotation and highlight normal.
        fig = doc.figures_data["fig_blocking_stairway"]
        assert fig.data[1].name.endswith(f"[Shifted +{normal_s:.1f}s]")
        (ann,) = [a.text for a in fig.layout.annotations if "Technical Minimum Headway" in (a.text or "")]
        assert f"H = {normal_s:.1f} s" in ann and bottleneck in ann and "TVS" not in ann
        assert [cd[0] for cd in fig.data[0].customdata if cd[9] == "CONTROLLING BOTTLENECK"] == [bottleneck]

    @pytest.mark.parametrize(
        "direction, normal_s",
        [(RunningDirection.FORWARD, 121.0), (RunningDirection.REVERSE, 118.0)],
        ids=["FORWARD", "REVERSE"],
    )
    def test_04_results_tab_stairway_matches_report(self, direction, normal_s):
        """v1.15.6 (replaces test_04_results_tab_stairway_keeps_tvs_intervals): the Results tab
        calls create_blocking_stairway_figure(primary_hw, metadata=...) without explicit intervals;
        it takes the package intervals, draws block stairs only, keeps TVS_01/TVS_02 as background
        rectangles and is identical to the report stairway."""
        from headway.reporting.charts_blocking import create_blocking_stairway_figure
        from headway.ui.simulation_runner import SimulationRunner

        proj, _, _ = load_corrected_variant("04_tunnel_tvs")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction)
        primary_hw = next(iter(pkg.headway_results.values()))
        assert {iv.resource_id for iv in primary_hw.blocking_intervals}.isdisjoint({"TVS_01", "TVS_02"})
        fig = create_blocking_stairway_figure(primary_hw, metadata=pkg.metadata)
        report_fig = doc.figures_data["fig_blocking_stairway"]
        ids = [cd[0] for cd in fig.data[0].customdata]
        assert set(ids) == {"BLK_T01", "BLK_T02"}
        assert ids == [cd[0] for cd in report_fig.data[0].customdata]
        assert fig.data[1].name.endswith(f"[Shifted +{normal_s:.1f}s]")
        assert fig.to_plotly_json() == report_fig.to_plotly_json()


class TestTvsSafetyVerificationV210:
    """v2.1.0: Section 13 single-train safety verification (TBL_TVS_SAFETY, narrative, Gantt)."""

    _CACHE: dict = {}

    @classmethod
    def _run(cls, direction):
        if direction not in cls._CACHE:
            from headway.ui.simulation_runner import SimulationRunner

            proj, _, _ = load_corrected_variant("04_tunnel_tvs")
            cls._CACHE[direction] = (proj,) + tuple(SimulationRunner.run_simulation_pipeline(proj, running_direction=direction))
        return cls._CACHE[direction]

    @staticmethod
    def _safety_table(doc_or_section):
        sec = doc_or_section.sections[ReportSectionId.TVS_ASSESSMENT] if hasattr(doc_or_section, "sections") else doc_or_section
        (tbl,) = [t for t in sec.tables if t.table_id == "TBL_TVS_SAFETY"]
        return tbl

    @pytest.mark.parametrize(
        "direction, zones, governing",
        [(RunningDirection.FORWARD, ["TVS_01", "TVS_02"], "TVS_02"), (RunningDirection.REVERSE, ["TVS_02", "TVS_01"], "TVS_01")],
        ids=["FORWARD", "REVERSE"],
    )
    def test_04_section13_safety_table_all_pass(self, direction, zones, governing):
        _proj, pkg, doc = self._run(direction)
        sec = doc.sections[ReportSectionId.TVS_ASSESSMENT]
        tbl = self._safety_table(doc)
        df = tbl.raw_dataframe
        assert list(df.columns) == [
            "TVS ID", "Leader Exit Time (s)", "Follower Entry Time (s)", "Clearance Gap (s)", "Required Delay (s)", "Status",
        ]
        assert list(df["TVS ID"]) == zones  # every TVS zone traversed, in route order
        assert set(df["Status"]) == {"PASS"}
        assert (df["Clearance Gap (s)"] >= df["Required Delay (s)"]).all()

        # Numbers come from the Pass 2 TVS controller records (the enforcing gate).
        recs = {(r["tvs_id"], r["train_id"]): r for r in pkg.metadata["tvs_safety_records"]}
        for _, row in df.iterrows():
            lead, foll = recs[(row["TVS ID"], "TRN_LEADER")], recs[(row["TVS ID"], "TRN_FOLLOWER")]
            assert row["Leader Exit Time (s)"] == pytest.approx(lead["rear_clear_time_s"])
            assert row["Follower Entry Time (s)"] == pytest.approx(foll["front_entry_time_s"])
            assert row["Clearance Gap (s)"] == pytest.approx(foll["front_entry_time_s"] - lead["rear_clear_time_s"])
            assert row["Required Delay (s)"] == pytest.approx(20.0)
            # the follower only entered after the zone was released (exit + delay)
            assert foll["front_entry_time_s"] >= lead["release_time_s"]
        assert df.iloc[0].tolist() == [zones[0], 109.0, 167.0, 58.0, 20.0, "PASS"]
        assert df.iloc[1].tolist() == [zones[1], 201.0, 249.0, 48.0, 20.0, "PASS"]

        # Narrative paragraph (above the tables) for the governing zone.
        expected = (
            "Single-Train Safety Invariant Verification: The simulation strictly enforced the single-train rule. "
            f"The follower train entered {governing} at 249.0 s, which is 48.0 s after the leader train exited. "
            "This clearance gap exceeds the required ventilation delay of 20.0 s."
        )
        assert expected in sec.narrative_paragraphs

        # Gantt chart bound to Section 13 (below the tables).
        assert "fig_tvs_safety_verification" in sec.post_table_figure_keys
        fig = doc.figures_data["fig_tvs_safety_verification"]
        names = [t.name for t in fig.data]
        assert any(n.startswith("Leader Train") for n in names)
        assert any(n.startswith("Follower Train") for n in names)
        assert f"Safety Gap: 48.0 s (Ventilation Delay: 20.0 s)" in names
        assert governing in fig.layout.title.text
        assert not any("VIOLATION" in n for n in names)
        assert not any(t.marker.color == "#C62828" for t in fig.data)

        page = HtmlReportRenderer.render(doc, embed_interactive_plotly=False)
        assert "TVS Single-Train Safety Verification (Leader Exit vs Follower Entry)" in page
        assert "Single-Train Safety Invariant Verification" in page

    @pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE], ids=["FORWARD", "REVERSE"])
    def test_04_artificial_early_follower_shows_fail_and_red_overlap(self, direction):
        """Negative test: the follower is artificially moved to 10 s after the leader's exit of the
        governing zone (the engine never allows this; the records are edited after the run)."""
        import copy

        from headway.reporting.charts_tvs import VIOLATION_BAND

        proj, pkg, doc = self._run(direction)
        governing = "TVS_02" if direction == RunningDirection.FORWARD else "TVS_01"
        pkg = copy.copy(pkg)
        pkg.metadata = dict(pkg.metadata)
        recs = copy.deepcopy(pkg.metadata["tvs_safety_records"])
        lead = next(r for r in recs if r["tvs_id"] == governing and r["train_id"] == "TRN_LEADER")
        foll = next(r for r in recs if r["tvs_id"] == governing and r["train_id"] == "TRN_FOLLOWER")
        dur = foll["rear_clear_time_s"] - foll["front_entry_time_s"]
        foll["front_entry_time_s"] = lead["rear_clear_time_s"] + 10.0
        foll["rear_clear_time_s"] = foll["front_entry_time_s"] + dur
        pkg.metadata["tvs_safety_records"] = recs

        figures: dict = {}
        sec = ReportAssembler._build_section_tvs(pkg, direction, figures, project=proj)
        df = self._safety_table(sec).raw_dataframe
        row = df[df["TVS ID"] == governing].iloc[0]
        assert row["Clearance Gap (s)"] == pytest.approx(10.0)
        assert row["Status"] == "FAIL"
        assert set(df[df["TVS ID"] != governing]["Status"]) == {"PASS"}

        fig = figures["fig_tvs_safety_verification"]
        (red,) = [t for t in fig.data if "VIOLATION" in (t.name or "")]
        assert red.marker.color == "#C62828"
        assert red.base[0] == pytest.approx(lead["rear_clear_time_s"] + 10.0)  # follower entry
        assert red.x[0] == pytest.approx(10.0)  # overlap with the leader's 20 s release delay
        assert any(s.fillcolor == VIOLATION_BAND for s in fig.layout.shapes)
        assert any("Leader" in t.name for t in fig.data) and any("Follower" in t.name for t in fig.data)
        assert any(a.text.startswith("<b>FAIL</b>") for a in fig.layout.annotations)

        para = [p for p in sec.narrative_paragraphs if p.startswith("Single-Train Safety Invariant Verification")]
        assert len(para) == 1 and "VIOLATION" in para[0] and "strictly enforced" not in para[0]
        assert f"{governing}: follower entered at" in para[0]

    def test_safety_rows_raise_when_follower_entry_missing(self):
        from headway.reporting.tables import tvs_safety_rows

        recs = [
            {"tvs_id": "TVS_X", "train_id": "TRN_LEADER", "front_entry_time_s": 10.0, "rear_clear_time_s": 50.0,
             "release_time_s": 70.0, "release_delay_s": 20.0},
        ]
        with pytest.raises(ReportingError, match="ERR_REPORT_TVS_SAFETY_INCOMPLETE"):
            tvs_safety_rows(recs)

    @pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE], ids=["FORWARD", "REVERSE"])
    def test_04_follower_dispatched_10s_behind_is_still_held_by_the_engine(self, direction, monkeypatch):
        """Supplementary: Pass 2 with the follower dispatched only 10 s behind the leader (unmodified
        engine). The signalling and the TVS gate keep the follower out of each zone until it is
        released, so every row still PASSes."""
        from headway.ui.simulation_runner import SimulationRunner

        orig = SimulationRunner._run_multitrain_simulation.__func__

        def early(cls, *a, **k):
            if k.get("required_hw_s") is not None:
                k["required_hw_s"] = 10.0
            return orig(cls, *a, **k)

        monkeypatch.setattr(SimulationRunner, "_run_multitrain_simulation", classmethod(early))
        proj, _, _ = load_corrected_variant("04_tunnel_tvs")
        pkg, doc = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction)
        df = self._safety_table(doc).raw_dataframe
        assert len(df) == 2 and set(df["Status"]) == {"PASS"}
        recs = {(r["tvs_id"], r["train_id"]): r for r in pkg.metadata["tvs_safety_records"]}
        for tvs in df["TVS ID"]:
            assert recs[(tvs, "TRN_FOLLOWER")]["front_entry_time_s"] >= recs[(tvs, "TRN_LEADER")]["release_time_s"]
        # closer than the 140 s dispatch run, but still >= the 20 s delay
        assert df["Clearance Gap (s)"].max() < 58.0


class TestStairwayTrajectoryOverlayV220:
    """v2.2.0: optional time-space trajectory lines on the blocking stairway (default off)."""

    _CACHE: dict = {}
    _NAMES = ("Leader Train (Trajectory)", "Follower Train (Trajectory)")

    @classmethod
    def _run(cls, example, direction, flag):
        key = (example, direction, flag)
        if key not in cls._CACHE:
            from headway.ui.simulation_runner import SimulationRunner

            proj, _, _ = load_corrected_variant(example)
            cls._CACHE[key] = SimulationRunner.run_simulation_pipeline(
                proj, running_direction=direction, show_stairway_trajectories=flag
            )
        return cls._CACHE[key]

    @pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE], ids=["FORWARD", "REVERSE"])
    def test_stairway_default_no_trajectories(self, direction):
        from headway.ui.simulation_runner import SimulationRunner

        pkg, doc = self._run("07_hsr_140km", direction, False)
        assert pkg.metadata["show_stairway_trajectories"] is False
        fig = doc.figures_data["fig_blocking_stairway"]
        names = [t.name for t in fig.data]
        assert "Leader Train (Trajectory)" not in names and "Follower Train (Trajectory)" not in names
        assert [t.type for t in fig.data] == ["bar", "bar"]
        # The default (no keyword) is off and gives the identical figure.
        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg_d, doc_d = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction)
        assert pkg_d.metadata["show_stairway_trajectories"] is False
        assert doc_d.figures_data["fig_blocking_stairway"].to_plotly_json() == fig.to_plotly_json()

    @pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE], ids=["FORWARD", "REVERSE"])
    def test_stairway_with_trajectories(self, direction):
        pkg, doc = self._run("07_hsr_140km", direction, True)
        assert pkg.metadata["show_stairway_trajectories"] is True
        fig = doc.figures_data["fig_blocking_stairway"]
        names = [t.name for t in fig.data]
        assert names[2:] == list(self._NAMES)  # drawn after (on top of) the two stairway bar traces
        assert [t.type for t in fig.data[:2]] == ["bar", "bar"]
        off = self._run("07_hsr_140km", direction, False)[1].figures_data["fig_blocking_stairway"]
        assert [t.to_plotly_json() for t in fig.data[:2]] == [t.to_plotly_json() for t in off.data]

        for trace, tid, color in zip(fig.data[2:], ("TRN_LEADER", "TRN_FOLLOWER"), ("#1B365D", "#B71C1C")):
            raw = pkg.trajectories[tid].samples
            assert trace.type == "scatter" and trace.mode == "lines"
            assert trace.line.color == color and trace.line.dash == "solid"
            # one point per raw trajectory sample, at the simulated times
            assert len(trace.x) == len(trace.y) == len(raw)
            assert list(trace.y) == [round(float(smp.time_s), 3) for smp in raw]
            # stairway frame: route-relative distance from the run origin (REVERSE converted), so
            # the line runs from the origin to the route end in both directions
            assert trace.x[0] == pytest.approx(0.0, abs=0.01)
            assert trace.x[-1] == pytest.approx(140.0, abs=0.01)
            assert all(b >= a - 1e-9 for a, b in zip(trace.x, trace.x[1:]))

        # Every block midpoint is crossed inside the train's own stairs (07: dispatch = normal H).
        for bar, line in ((fig.data[0], fig.data[2]), (fig.data[1], fig.data[3])):
            for x0, w, base, dur in zip(bar.x, bar.width, bar.base, bar.y):
                t = next(y for x, y in zip(line.x, line.y) if x >= x0 + w / 2.0)
                assert base <= t <= base + dur

    def test_results_tab_stairway_matches_report_with_trajectories(self):
        from headway.reporting.charts_blocking import create_blocking_stairway_figure

        pkg, doc = self._run("07_hsr_140km", RunningDirection.FORWARD, True)
        primary_hw = next(iter(pkg.headway_results.values()))
        trajs = pkg.trajectories
        ui = create_blocking_stairway_figure(
            primary_hw, metadata=pkg.metadata,
            leader_traj=trajs.get("TRN_LEADER"), follower_traj=trajs.get("TRN_FOLLOWER"),
        )
        assert ui.to_plotly_json() == doc.figures_data["fig_blocking_stairway"].to_plotly_json()

    def test_flag_on_without_trajectories_is_skipped_gracefully(self):
        import copy

        pkg, doc = self._run("07_hsr_140km", RunningDirection.FORWARD, True)
        synthetic = copy.copy(pkg)
        synthetic.trajectories = {}
        primary_hw = next(iter(pkg.headway_results.values()))
        figures: dict = {}
        sec = ReportAssembler._build_section_blocking_stairway(synthetic, primary_hw, RunningDirection.FORWARD, figures)
        assert sec.is_applicable
        fig = figures["fig_blocking_stairway"]
        assert not any(t.name in self._NAMES for t in fig.data)
        off = self._run("07_hsr_140km", RunningDirection.FORWARD, False)[1].figures_data["fig_blocking_stairway"]
        assert fig.to_plotly_json() == off.to_plotly_json()


class TestKpiHeadwayOverlayV221:
    """v2.2.1: optional KPI headway overlay on the blocking stairway (default off): the leader
    trajectory and a phantom ideal follower, the leader's path shifted by normal_headway_s."""

    _CACHE: dict = {}
    _NAMES = ["Leader Train (Trajectory)", "Ideal Follower (Shifted by H_min)"]

    @classmethod
    def _run(cls, example, direction, **flags):
        key = (example, direction, tuple(sorted(flags.items())))
        if key not in cls._CACHE:
            from headway.ui.simulation_runner import SimulationRunner

            proj, _, _ = load_corrected_variant(example)
            cls._CACHE[key] = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction, **flags)
        return cls._CACHE[key]

    @pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE], ids=["FORWARD", "REVERSE"])
    def test_kpi_headway_overlay(self, direction):
        pkg, doc = self._run("07_hsr_140km", direction, show_kpi_headway_trajectories=True)
        assert pkg.metadata["show_kpi_headway_trajectories"] is True
        fig = doc.figures_data["fig_blocking_stairway"]
        off = self._run("07_hsr_140km", direction, show_kpi_headway_trajectories=False)[1].figures_data[
            "fig_blocking_stairway"
        ]
        # exactly two new traces, added last; the existing traces are untouched
        assert len(fig.data) == len(off.data) + 2
        assert [t.to_plotly_json() for t in fig.data[: len(off.data)]] == [t.to_plotly_json() for t in off.data]
        leader, ideal = fig.data[-2], fig.data[-1]
        assert [leader.name, ideal.name] == self._NAMES
        assert "Follower Train (Trajectory)" not in [t.name for t in fig.data]  # the actual follower is not drawn

        normal_hw = pkg.metadata["technical_headway_metrics"]["normal_headway_s"]
        assert normal_hw == doc.executive_kpis.technical_headway_s  # the KPI Technical Minimum Headway
        raw = pkg.trajectories["TRN_LEADER"].samples
        assert len(leader.y) == len(ideal.y) == len(raw)
        assert list(leader.y) == [round(float(smp.time_s), 3) for smp in raw]
        assert list(ideal.x) == list(leader.x)
        # ideal follower time = leader time + normal_headway_s, at every point
        assert all(b == a + normal_hw for a, b in zip(leader.y, ideal.y))
        assert all(b - a == pytest.approx(normal_hw, abs=1e-9) for a, b in zip(leader.y, ideal.y))

        assert leader.mode == ideal.mode == "lines"
        assert (leader.line.color, leader.line.dash) == ("#1F77B4", "solid")
        assert (ideal.line.color, ideal.line.dash) == ("#D62728", "dash")
        # stairway frame (route-relative from the run origin; REVERSE converted)
        assert leader.x[0] == pytest.approx(0.0, abs=0.01) and leader.x[-1] == pytest.approx(140.0, abs=0.01)

    @pytest.mark.parametrize("direction", [RunningDirection.FORWARD, RunningDirection.REVERSE], ids=["FORWARD", "REVERSE"])
    def test_kpi_headway_overlay_off_by_default(self, direction):
        from headway.ui.simulation_runner import SimulationRunner

        pkg, doc = self._run("07_hsr_140km", direction, show_kpi_headway_trajectories=False)
        assert pkg.metadata["show_kpi_headway_trajectories"] is False
        fig = doc.figures_data["fig_blocking_stairway"]
        names = [t.name for t in fig.data]
        assert not any(n in names for n in self._NAMES)
        assert [t.type for t in fig.data] == ["bar", "bar"]
        # no keyword at all: off, identical figure
        proj, _, _ = load_corrected_variant("07_hsr_140km")
        pkg_d, doc_d = SimulationRunner.run_simulation_pipeline(proj, running_direction=direction)
        assert pkg_d.metadata["show_kpi_headway_trajectories"] is False
        assert doc_d.figures_data["fig_blocking_stairway"].to_plotly_json() == fig.to_plotly_json()

    def test_kpi_overlay_uses_normal_headway_and_sits_on_top_of_all_overlays(self):
        """04_tunnel_tvs FWD: the dispatch (140 s, TVS) differs from the normal headway (121 s);
        the ideal follower uses the normal headway, and is drawn after the v2.2.0 lines and the
        TVS/station overlay traces."""
        flags = dict(
            show_kpi_headway_trajectories=True,
            show_stairway_trajectories=True,
            show_tvs_stairway=True,
            show_stations_stairway=True,
        )
        pkg, doc = self._run("04_tunnel_tvs", RunningDirection.FORWARD, **flags)
        hw = pkg.metadata["technical_headway_metrics"]
        assert hw["normal_headway_s"] == 121.0 and hw["effective_dispatch_headway_s"] == 140.0
        fig = doc.figures_data["fig_blocking_stairway"]
        names = [t.name for t in fig.data]
        assert names[-2:] == self._NAMES
        assert "Follower Train (Trajectory)" in names and any(n.startswith("TVS") for n in names[:-2])
        leader, ideal = fig.data[-2], fig.data[-1]
        assert {b - a for a, b in zip(leader.y, ideal.y)} == {121.0}
        actual_follower = next(t for t in fig.data if t.name == "Follower Train (Trajectory)")
        assert actual_follower.y[0] == 140.0 and ideal.y[0] == 121.0

    def test_results_tab_stairway_matches_report_with_kpi_overlay(self):
        from headway.reporting.charts_blocking import create_blocking_stairway_figure

        pkg, doc = self._run("07_hsr_140km", RunningDirection.FORWARD, show_kpi_headway_trajectories=True)
        primary_hw = next(iter(pkg.headway_results.values()))
        ui = create_blocking_stairway_figure(
            primary_hw,
            metadata=pkg.metadata,
            show_kpi_headway_trajectories=True,
            normal_headway_s=pkg.metadata["technical_headway_metrics"]["normal_headway_s"],
            kpi_leader_traj=pkg.trajectories["TRN_LEADER"],
        )
        assert ui.to_plotly_json() == doc.figures_data["fig_blocking_stairway"].to_plotly_json()

    def test_kpi_overlay_without_leader_trajectory_is_skipped(self):
        import copy

        pkg, _ = self._run("07_hsr_140km", RunningDirection.FORWARD, show_kpi_headway_trajectories=True)
        synthetic = copy.copy(pkg)
        synthetic.trajectories = {}
        primary_hw = next(iter(pkg.headway_results.values()))
        figures: dict = {}
        sec = ReportAssembler._build_section_blocking_stairway(synthetic, primary_hw, RunningDirection.FORWARD, figures)
        assert sec.is_applicable
        off = self._run("07_hsr_140km", RunningDirection.FORWARD, show_kpi_headway_trajectories=False)[1]
        assert figures["fig_blocking_stairway"].to_plotly_json() == off.figures_data["fig_blocking_stairway"].to_plotly_json()
