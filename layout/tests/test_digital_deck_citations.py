"""The deck-bearing digital citations in the block manifest: T1 item 3's DRC
report and the ERC member of item 11, each the pinned klt build's own report
on the deck that build ships (issue #437)."""
import copy
import json
import pathlib
import sys
import unittest

LAYOUT = pathlib.Path(__file__).resolve().parents[1]
ROOT = LAYOUT.parent
sys.path.insert(0, str(LAYOUT))
sys.path.insert(0, str(LAYOUT / "tests"))
from test_run_lvs import MANIFEST, committed_sha, pinned_klt, shipped_deck  # noqa: E402

# The reports the two citations named before issue #437: the superseded
# build on the superseded deck, kept unedited under flow/records/.
SUPERSEDED = {
    "3.digital": "flow/records/20261210-8def458/drc.json",
    "11.digital": "flow/records/20261210-a2ba5ec/erc.json",
}


def load(rel):
    return json.loads((ROOT / rel).read_text())


def cited(evidence):
    """`{item: path}` for the two digital citations whose envelope carries a
    deck hash: item 3's DRC report, and the one `erc.json` among item 11's
    members (its LVS and place-and-route reports carry none). Both paths are
    read from the manifest, so a re-pointed citation is what gets checked,
    never a path written here."""
    erc = [m for m in evidence["11.digital"] if pathlib.PurePosixPath(m).name == "erc.json"]
    if len(erc) != 1:
        raise ValueError(
            f"11.digital names {len(erc)} erc.json members, expected exactly one: "
            f"{evidence['11.digital']}")
    return {"3.digital": evidence["3.digital"], "11.digital": erc[0]}


def provenance_gaps(report):
    """One line per field through which `report` is not the pinned build's own
    output on the deck that build ships; empty when both agree."""
    prov = report["provenance"]
    gaps = []
    if prov["klt_version"] != pinned_klt():
        gaps.append(f"klt_version {prov['klt_version']} is not the pinned {pinned_klt()}")
    if prov["deck"]["content_hash"] != shipped_deck():
        gaps.append(f"deck {prov['deck']['content_hash']} is not the shipped {shipped_deck()}")
    return gaps


class CitedProvenance(unittest.TestCase):
    """`klt signoff` grades `deck_drift` on `provenance.klt_version` and
    `provenance.deck.content_hash` of every deck-bearing citation, and renders
    the item `[MET]` anyway: a stale citation is a caveat the report carries,
    not a verdict it withholds. The #415 pin move left both digital citations
    stale for exactly that reason -- the analog half of this check
    (test_run_lvs.py / test_run_erc.py, `CitedRecord`) had no digital twin."""

    def setUp(self):
        self.cited = cited(json.loads(MANIFEST.read_text())["evidence"])

    def test_the_drc_and_erc_citations_are_the_pinned_build_on_the_shipped_deck(self):
        self.assertEqual(sorted(self.cited), ["11.digital", "3.digital"])
        for item, path in self.cited.items():
            with self.subTest(item=item):
                self.assertEqual(provenance_gaps(load(path)), [], path)

    def test_a_stale_deck_or_a_superseded_build_is_named(self):
        """Negative control: each of the two fields on its own turns a passing
        report into a failing one, so neither check can pass vacuously through
        the other."""
        pristine = load(self.cited["3.digital"])
        self.assertEqual(provenance_gaps(pristine), [])
        for field, value, named in (
                ("deck", "sha256:" + "0" * 64, "deck sha256:0000"),
                ("klt_version", "0.0.0", "klt_version 0.0.0")):
            with self.subTest(field=field):
                drifted = copy.deepcopy(pristine)
                if field == "deck":
                    drifted["provenance"]["deck"]["content_hash"] = value
                else:
                    drifted["provenance"][field] = value
                gaps = provenance_gaps(drifted)
                self.assertEqual(len(gaps), 1, gaps)
                self.assertIn(named, gaps[0])
        both = copy.deepcopy(pristine)
        both["provenance"]["deck"]["content_hash"] = "sha256:" + "0" * 64
        both["provenance"]["klt_version"] = "0.0.0"
        self.assertEqual(len(provenance_gaps(both)), 2)

    def test_the_superseded_reports_fail_it_on_both_fields(self):
        """The two reports the citations named before issue #437, kept unedited:
        the superseded build on the superseded deck, so both fields differ."""
        for item, path in SUPERSEDED.items():
            with self.subTest(item=item):
                self.assertEqual(len(provenance_gaps(load(path))), 2, path)

    def test_the_committed_signoff_report_is_the_pinned_builds_with_no_stale_deck(self):
        """`klt signoff` renders an item `[MET]` over a stale citation and only
        says so in a `deck_drift` line, so the committed report is read too:
        rendered by the pinned build, no `stale` deck state at any depth, and
        its two digital citations name the paths the manifest does. CI has no
        klt, so `klt signoff --check` cannot run there; this can."""
        report = json.loads((ROOT / "manifests" / "signoff-report.json").read_text())
        self.assertEqual(report["build"]["version"], pinned_klt())
        states = []

        def deck_states(node, where):
            if isinstance(node, dict):
                if node.get("deck_drift"):
                    states.append((where, node["deck_drift"]["state"]))
                for key, value in node.items():
                    deck_states(value, f"{where}.{key}")
            elif isinstance(node, list):
                for n, member in enumerate(node):
                    deck_states(member, f"{where}[{n}]")
        deck_states(report, "report")
        # a report without any deck_drift field is a build that performs no
        # such check, which is how the drift went unnoticed before #392
        self.assertIn("current", [s for _, s in states])
        self.assertEqual([w for w, s in states if s == "stale"], [])
        items = {(i["id"], i["partition"]): i for i in report["items"]}
        for item, path in self.cited.items():
            with self.subTest(item=item):
                self.assertEqual(items[(int(item.split(".")[0]), "digital")]["citation"]["file"],
                                 path)


class CitedRecord(unittest.TestCase):
    """What the two cited reports say beyond their provenance: one committed
    layout, the verdicts items 3 and 11 are graded on, and the spec the ERC
    report read."""

    def setUp(self):
        self.cited = cited(json.loads(MANIFEST.read_text())["evidence"])
        self.drc = load(self.cited["3.digital"])
        self.erc = load(self.cited["11.digital"])

    def test_both_reports_sit_in_one_record_beside_its_record_md_and_the_spec(self):
        record = pathlib.PurePosixPath(self.cited["3.digital"]).parent
        self.assertEqual(pathlib.PurePosixPath(self.cited["11.digital"]).parent, record)
        self.assertTrue((ROOT / record / "RECORD.md").is_file(), record)
        # flow/run.sh copies erc-spec.json beside erc.json so klt signoff
        # resolves the spec the envelope hashed (issue #173)
        self.assertEqual(self.erc["spec"], f"{record}/erc-spec.json")
        self.assertEqual(committed_sha(f"{record}/erc-spec.json"),
                         committed_sha("flow/erc-spec.json"))
        self.assertEqual(self.erc["provenance"]["spec"]["content_hash"],
                         "sha256:" + committed_sha("flow/erc-spec.json"))

    def test_both_checked_the_one_committed_routed_layout(self):
        gds = self.drc["file"]
        self.assertEqual(gds["scope"], "repo")
        self.assertEqual(self.erc["file"], gds)
        for name, rep in (("drc", self.drc), ("erc", self.erc)):
            self.assertEqual(rep["top"], "add8", name)
            self.assertEqual(rep["provenance"]["input"]["content_hash"],
                             "sha256:" + committed_sha(gds["path"]), name)
        # the byte the T1 item 2 digital citation binds: items 2, 3 and 11
        # speak about one layout
        attest_pin = json.loads(MANIFEST.read_text())["evidence"]["2.digital"]["content_hash"]
        self.assertEqual("sha256:" + committed_sha(gds["path"]), attest_pin)

    def test_the_verdicts_items_3_and_11_are_graded_on(self):
        self.assertEqual((self.drc["status"], self.drc["violation_count"]), ("clean", 0))
        self.assertEqual((self.erc["erc_status"], self.erc["erc_finding_count"]), ("clean", 0))
        self.assertEqual([(n["name"], n["matched_islands"], n["expected_islands"])
                          for n in self.erc["nets"]], [("VDD", 1, 1), ("VSS", 1, 1)])
        self.assertEqual(self.erc["erc_coverage"]["skipped"], [])


if __name__ == "__main__":
    unittest.main()
