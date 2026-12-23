import json

import pytest

from aibrain.cli import SHIPPED
from aibrain.keys import Signer, Trust
from aibrain.packs import ALLOW, ASK, BLOCK, Packs
from aibrain.setup import install_packs
from aibrain.util import Refused

REGIONS = sorted(p.stem for p in (SHIPPED / "regions").glob("*.json"))


def packs(tmp_path, *regions):
    owners = [Signer.new(), Signer.new()]
    install_packs(tmp_path, SHIPPED, owners, list(regions))
    return Packs(tmp_path / "packs", Trust.create(owners))


def test_all_regions_together_and_only_when_asked(tmp_path):
    assert REGIONS == ["eu", "india", "singapore", "us"]
    assert packs(tmp_path / "a").names == ["core"] and sorted(packs(tmp_path / "b", *REGIONS).names) == ["core", *REGIONS]
    with pytest.raises(Refused):
        packs(tmp_path / "c", "atlantis")


@pytest.mark.parametrize("region,tool,text,tier", [
    ("india", "get", "/?id=2345 6789 0123", BLOCK), ("india", "get", "/?pan=ABCDE1234F", BLOCK), ("india", "write_file", "aadhaar 234567890123", ASK),
    ("india", "write_file", "phone 9876543210", ALLOW), ("india", "write_file", "id 1234 5678 9012", ALLOW), ("us", "get", "/?s=123-45-6789", BLOCK),
    ("us", "get", "/?s=000-45-6789", ASK)])
def test_id_numbers(tmp_path, region, tool, text, tier):
    facts = {"text": text, "bytes": 10, "path": "notes.txt" if tool == "write_file" else None, "service": "x"}
    assert packs(tmp_path, region).decide(tool, facts).tier == tier


def test_records_about_people(tmp_path):
    p = packs(tmp_path, "eu", "india")
    assert p.decide("write_file", {"path": "hiring/list.csv", "bytes": 1}).tier == ASK
    assert p.decide("write_file", {"path": "students/marks.csv", "bytes": 1}).tier == ASK
    assert p.decide("read_file", {"path": "private/a.txt", "labels": {"private"}}).tier == ASK and p.decide("read_file", {"path": "a.txt"}).tier == ALLOW


def test_every_pack_names_its_sources_and_fits_the_schema():
    schema = json.loads((SHIPPED / "pack.schema.json").read_text())
    known = set(schema["properties"]["rules"]["items"]["properties"]["if"]["properties"])
    from aibrain.packs import CONDITIONS
    assert known == CONDITIONS
    for f in [SHIPPED / "core.json", *(SHIPPED / "regions").glob("*.json")]:
        d = json.loads(f.read_text())
        assert set(d) <= set(schema["properties"]) and (d["kind"] == "base" or (d["sources"] and all(r["then"] != ALLOW for r in d["rules"])))


def test_a_region_stays_when_the_rules_are_signed_again(tmp_path):
    owners = [Signer.new(), Signer.new()]

    def names():
        return Packs(tmp_path / "packs", Trust.create(owners)).names
    install_packs(tmp_path, SHIPPED, owners, ["india"])
    install_packs(tmp_path, SHIPPED, owners)                                # for example after "learn install"
    assert names() == ["core", "india"]
    install_packs(tmp_path, SHIPPED, owners, ["eu"])
    assert sorted(names()) == ["core", "eu", "india"]
    body = install_packs(tmp_path, SHIPPED, owners, drop=["india"])
    assert sorted(names()) == ["core", "eu"] and body["dropped"] == ["india"]
