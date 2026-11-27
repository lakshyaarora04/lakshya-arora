"""
Phase 1 Setup and Verification Tests.
Validates dependencies, project structure, and git hygiene.
"""
import os
import subprocess
import pytest

def test_dependencies_import():
    """Verify that all required packages import successfully."""
    import pandas
    import numpy
    import scipy
    import astral
    import matplotlib
    import pytest
    assert pandas.__version__ is not None
    assert numpy.__version__ is not None
    assert scipy.__version__ is not None

def test_project_structure():
    """Verify directory structure exists."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert os.path.exists(os.path.join(base_dir, ".gitignore"))
    assert os.path.exists(os.path.join(base_dir, "requirements.txt"))
    assert os.path.exists(os.path.join(base_dir, "src"))
    assert os.path.exists(os.path.join(base_dir, "tests"))
    assert os.path.exists(os.path.join(base_dir, "docs", "eda_summary.md"))
    assert os.path.exists(os.path.join(base_dir, "ai_logs"))

def test_gitignore_rules():
    """Verify that .gitignore excludes virtualenv and raw data pack."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    gitignore_path = os.path.join(base_dir, ".gitignore")
    with open(gitignore_path) as f:
        content = f.read()
    assert ".venv" in content
    assert "ridgeline_data_pack*" in content
