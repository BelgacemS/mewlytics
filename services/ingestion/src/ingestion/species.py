"""Canonical species ids, from Limitless ids and held items.

species_map.csv has two kinds of rows:
- mega: a species holding its mega stone becomes the mega form
  (raichu + Raichunite X -> raichu-mega-x). The same stone on another species
  does nothing, so the pair is matched, not the item alone;
- alias: a Limitless id that differs from the PokéAPI id (filled at step 19,
  from the ids PokéAPI does not resolve).
"""

import csv
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

# Mega stones end in "ite", sometimes followed by the form letter
_STONE = re.compile(r"ite( [XYZ])?$")


def looks_like_mega_stone(item: str | None) -> bool:
    return item is not None and _STONE.search(item) is not None


@dataclass(frozen=True)
class SpeciesMap:
    megas: dict[tuple[str, str], str]
    aliases: dict[str, str]

    @classmethod
    def load(cls, path: Path | None = None) -> "SpeciesMap":
        """Read the map shipped with the package, or the CSV at path."""
        source = path or resources.files("ingestion") / "species_map.csv"
        megas: dict[tuple[str, str], str] = {}
        aliases: dict[str, str] = {}
        with source.open(encoding="utf-8", newline="") as f:
            for line, row in enumerate(csv.DictReader(f), start=2):
                key = (row["limitless_id"], row["item"])
                if row["kind"] == "mega" and key not in megas:
                    megas[key] = row["canonical_id"]
                elif row["kind"] == "alias" and key[0] not in aliases:
                    aliases[key[0]] = row["canonical_id"]
                else:
                    raise ValueError(f"line {line}: unknown kind or duplicate row")
        return cls(megas, aliases)

    def canonical(self, limitless_id: str, item: str | None) -> str:
        if item is not None and (limitless_id, item) in self.megas:
            return self.megas[(limitless_id, item)]
        return self.aliases.get(limitless_id, limitless_id)

    def is_known_mega(self, limitless_id: str, item: str | None) -> bool:
        return item is not None and (limitless_id, item) in self.megas
