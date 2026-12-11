from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def world():
    return yaml.safe_load((ROOT / "configs/world.yml").read_text())


@pytest.fixture(scope="session")
def platform():
    return yaml.safe_load((ROOT / "configs/platform.yml").read_text())
