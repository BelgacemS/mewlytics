from pathlib import Path

import pytest

from ingestion.species import SpeciesMap, looks_like_mega_stone


def test_mega_forms(species: SpeciesMap) -> None:
    assert species.canonical("raichu", "Raichunite X") == "raichu-mega-x"
    assert species.canonical("charizard", "Charizardite Y") == "charizard-mega-y"
    assert species.canonical("gengar", "Gengarite") == "gengar-mega"


def test_stone_only_works_on_its_species(species: SpeciesMap) -> None:
    assert species.canonical("pikachu", "Raichunite X") == "pikachu"
    assert species.canonical("raichu", "Sitrus Berry") == "raichu"
    assert species.canonical("raichu", None) == "raichu"


def test_aliases_and_errors(tmp_path: Path) -> None:
    path = tmp_path / "map.csv"
    header = "kind,limitless_id,item,canonical_id\n"
    path.write_text(
        header
        + "alias,indeedee-f,,indeedee-female\nmega,gengar,Gengarite,gengar-mega\n"
    )
    species = SpeciesMap.load(path)
    assert species.canonical("indeedee-f", "Psychic Seed") == "indeedee-female"
    assert species.canonical("gengar", "Gengarite") == "gengar-mega"

    path.write_text(header + "mega,gengar,Gengarite,a\nmega,gengar,Gengarite,b\n")
    with pytest.raises(ValueError, match="line 3"):
        SpeciesMap.load(path)
    path.write_text(header + "megaa,gengar,Gengarite,a\n")
    with pytest.raises(ValueError, match="line 2"):
        SpeciesMap.load(path)


def test_shipped_map_is_consistent(species: SpeciesMap) -> None:
    assert len(species.megas) >= 40
    for (limitless_id, item), canonical in species.megas.items():
        assert looks_like_mega_stone(item), item
        assert canonical.startswith(limitless_id.split("-")[0] + "-mega"), canonical


def test_looks_like_mega_stone() -> None:
    assert looks_like_mega_stone("Garchompite Z")
    assert looks_like_mega_stone("Gengarite")
    assert not looks_like_mega_stone("Leftovers")
    assert not looks_like_mega_stone(None)


def test_misspelled_stone_on_limitless(species: SpeciesMap) -> None:
    # "Raihunite Y" is how some Limitless teams spell Raichunite Y
    assert species.canonical("raichu", "Raihunite Y") == "raichu-mega-y"
