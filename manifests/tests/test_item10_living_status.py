"""Item 10: the living Status lives outside the repo-hygiene inventory (#371).

Every `hygiene` path of manifests/inventories/item10.json is bound into the
item 10 envelope by its full bytes, and `docs/design-evidence-tiers.md` item 10
requires such a path to be stable by construction: living status belongs in an
uninventoried file, not a hygiene path. The grader does not test that clause --
it checks presence, digests and the declared commands -- so an inventoried
README.md carrying the Status block graded item 10 `met` in both partitions.

The two integrator-facing fields now live in STATUS.md, which the inventory
does not list, and README.md keeps a `## Status` heading that links to it.
These tests pin that layout: a gate that cannot fail is not evidence. Stdlib
only.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "manifests" / "inventories" / "item10.json"
README = ROOT / "README.md"
STATUS = ROOT / "STATUS.md"

AREA_KEY = "Area (measured, post-layout):"
STAGE_KEY = "Design stage:"
STATUS_KEYS = (AREA_KEY, STAGE_KEY)
FENCE = b"```"


def hygiene_paths():
    """The inventory's hygiene paths, bare strings and {path: ...} objects alike."""
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    return [
        entry if isinstance(entry, str) else entry["path"]
        for entry in inventory["hygiene"]
    ]


class Item10LivingStatus(unittest.TestCase):
    def test_status_md_states_both_fields_in_order_in_its_first_code_block(self):
        lines = STATUS.read_bytes().split(b"\n")
        stated = {}
        for key in STATUS_KEYS:
            hits = [i for i, line in enumerate(lines) if line.startswith(key.encode())]
            self.assertEqual(
                len(hits),
                1,
                f"STATUS.md states {key!r} on {len(hits)} lines; expected one",
            )
            value = lines[hits[0]][len(key) :].strip()
            self.assertTrue(value, f"STATUS.md states {key!r} with no value")
            stated[key] = hits[0]
        self.assertLess(
            stated[AREA_KEY],
            stated[STAGE_KEY],
            f"{AREA_KEY!r} must precede {STAGE_KEY!r}",
        )
        fences = [i for i, line in enumerate(lines) if line == FENCE]
        self.assertGreaterEqual(
            len(fences), 2, "STATUS.md carries no fenced code block"
        )
        for key, index in stated.items():
            self.assertIn(
                index,
                range(fences[0], fences[1]),
                f"{key!r} is stated outside the first fenced code block of STATUS.md",
            )

    def test_no_hygiene_path_states_a_status_field(self):
        for rel in hygiene_paths():
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"{rel} is inventoried but is not a file")
            for number, line in enumerate(path.read_bytes().split(b"\n"), start=1):
                for key in STATUS_KEYS:
                    self.assertFalse(
                        line.startswith(key.encode()),
                        f"{rel}:{number} states the living status ({key!r}), but {rel} "
                        f"is an item 10 hygiene path pinned by its full bytes; keep the "
                        f"status in STATUS.md and link to it",
                    )

    def test_inventory_keeps_readme_and_excludes_status_md(self):
        paths = set(hygiene_paths())
        self.assertIn(
            "README.md",
            paths,
            "README.md left the item 10 hygiene inventory; the attestation would "
            "stop claiming README hygiene at all",
        )
        self.assertNotIn(
            "STATUS.md",
            paths,
            "STATUS.md is living status; an item 10 hygiene path must be stable "
            "by construction",
        )

    def test_readme_status_heading_links_to_status_md(self):
        self.assertTrue(STATUS.is_file(), "STATUS.md does not exist")
        lines = README.read_text(encoding="utf-8").splitlines()
        headings = [i for i, line in enumerate(lines) if line == "## Status"]
        self.assertEqual(
            len(headings), 1, "`README.md#status` needs exactly one `## Status` heading"
        )
        start = headings[0] + 1
        end = next(
            (i for i in range(start, len(lines)) if lines[i].startswith("## ")),
            len(lines),
        )
        body = "\n".join(lines[start:end])
        self.assertRegex(
            body,
            r"\]\(STATUS\.md(?:#[^)\s]*)?\)",
            "the README `## Status` section does not link to STATUS.md",
        )


if __name__ == "__main__":
    unittest.main()
