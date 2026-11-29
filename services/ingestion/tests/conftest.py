import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ingestion.species import SpeciesMap

FIXTURES = Path(__file__).parent / "fixtures"


Load = Callable[[str, str], Any]


@pytest.fixture(scope="session")
def load() -> Load:
    """Read a trimmed, anonymized real response: details, standings or pairings."""

    def read(tournament: str, kind: str) -> Any:
        return json.loads((FIXTURES / tournament / f"{kind}.json").read_text())

    return read


@pytest.fixture(scope="session")
def species() -> SpeciesMap:
    return SpeciesMap.load()
