#!/usr/bin/env python3
"""
Aeron Systems - Ridgeline Schools Weather Network Quality Control Checker.

Usage:
    python checker.py /path/to/ridgeline_data_pack

This command reads the specified data pack, executes the 8-phase quality control
pipeline, and writes 'flags.csv' and 'report.html' into the current working directory.
"""

import sys
import os
import time

# Ensure src/ is on the Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.ingestion import load_stations
from src.decision_engine import run_quality_control_pipeline, generate_flags_csv
from src.report_generator import generate_report_html


def main():
    if len(sys.argv) > 1:
        pack_path = sys.argv[1]
    else:
        # Fallback to default local paths if no argument provided
        candidate_paths = [
            "ridgeline_data_pack (2)",
            "ridgeline_data_pack",
            "../ridgeline_data_pack (2)",
        ]
        pack_path = None
        for p in candidate_paths:
            if os.path.exists(p) and os.path.isdir(p):
                pack_path = p
                break
                
        if not pack_path:
            print("Error: Please provide the path to the data pack folder.")
            print("Usage: python checker.py /path/to/ridgeline_data_pack")
            sys.exit(1)

    if not os.path.exists(pack_path):
        print(f"Error: Data pack directory not found at: {pack_path}")
        sys.exit(1)

    print(f"============================================================")
    print(f"  Ridgeline Weather Network Quality Control System")
    print(f"  Processing pack: {pack_path}")
    print(f"============================================================")

    start_time = time.time()

    # 1. Run complete Quality Control Pipeline
    print("[1/3] Running multi-phase quality control pipeline...")
    flags_df, cleaned_data = run_quality_control_pipeline(pack_path)

    # 2. Write flags.csv into current working directory
    flags_output = os.path.join(os.getcwd(), "flags.csv")
    flags_df.to_csv(flags_output, index=False)
    print(f"[2/3] Generated flags saved to: {flags_output}")
    print(f"      Total anomalies identified: {len(flags_df)}")

    # 3. Generate Report HTML
    print("[3/3] Generating executive network health report...")
    try:
        stations = load_stations(pack_path)
        report_output = os.path.join(os.getcwd(), "report.html")
        generate_report_html(stations, flags_df, output_path=report_output)
        print(f"      Coordinator health report saved to: {report_output}")
    except Exception as e:
        print(f"      Warning: Could not generate report.html ({e})")

    elapsed = time.time() - start_time
    print(f"============================================================")
    print(f"  Pipeline completed successfully in {elapsed:.2f} seconds.")
    print(f"============================================================")

    # Print summary table of flags
    print("\nSummary of Identified Anomaly Flags:")
    print(flags_df[["station_id", "channel", "issue", "action", "start_utc"]].to_string(index=False))


if __name__ == "__main__":
    main()
