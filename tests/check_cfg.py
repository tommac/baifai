"""Exercise the offline checker against a real compiler verification report."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_cfg as cfg  # noqa: E402


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = cfg.SOURCE.read_bytes()
        cls.source = json.loads(cls.raw)
        cls.by_name = {fn["bind"]: fn for fn in cls.source["declarations"]}

    def test_current(self):
        result = cfg.check(self.raw, REPORT)
        self.assertEqual((result["checked_proofs"], result["unproved"]), (178, 0))
        self.assertTrue({"bin.sleb64", "bin.uleb128", "vm.i64_to_str", "bin.i64_to_str"}
                        <= set(result["checked_aliases"]))

    def test_pins(self):
        with self.assertRaises(ValueError):
            cfg.check(self.raw + b" ", REPORT)
        with self.assertRaises(ValueError):
            cfg.check(self.raw, dict(REPORT, program_id="0" * 64))
        with self.assertRaises(ValueError):
            json.loads('{"solver":1,"solver":2}', object_pairs_hook=cfg.unique)

    def test_binary_pair(self):
        if not BINARIES:
            self.skipTest("pass guest and proof-carrying binaries to exercise Section 5")
        guest, certified = BINARIES
        self.assertTrue(cfg.check(self.raw, REPORT, guest, certified)["checked_binary_pair"])
        for offset in (48, len(guest), len(guest) + 2, len(certified) - 1):
            bad = bytearray(certified)
            bad[offset] ^= 1
            # A freshly recalculated header alone must never convince the checker.
            with self.assertRaises(ValueError):
                cfg.check_binaries(guest, cfg.container(6, bytes(bad[48:])), REPORT["reports"])
        for g, c in [(guest[:-1], certified), (guest, certified + b"x"),
                     (guest, cfg.container(2, certified[48:]))]:
            with self.assertRaises(ValueError):
                cfg.check_binaries(g, c, REPORT["reports"])

    def test_forged_reports(self):
        rows = REPORT["reports"]
        bounded = dict(status="bounded_pass", solver="native-adversary",
                       cases_tested=256, unroll_depth=1)
        for mutation in (rows[:-1], rows[1:] + [rows[1]],
                         [dict(rows[0], node_id="0" * 64)] + rows[1:],
                         [dict(rows[0], certificate=bounded)] + rows[1:],
                         [dict(rows[0], certificate=dict(rows[0]["certificate"], solver="forged"))]
                         + rows[1:]):
            with self.assertRaises(ValueError):
                cfg.check(self.raw, dict(REPORT, reports=mutation))

    def test_recursive_component_is_all_or_nothing(self):
        for name, site in [("vm.invoke_fn", 6), ("vm.invoke_fn", 25),
                           ("vm.eval_region", 156), ("vm.eval_region", 216)]:
            source = copy.deepcopy(self.source)
            fn = next(f for f in source["declarations"] if f["bind"] == name)
            fn["body"]["b"][site]["i"][-2][1] = "le"
            _, proved = cfg.derive(source)
            self.assertTrue({"vm.invoke_fn", "vm.eval_region", "vm.run_tests",
                             "selfhost.run_bf_tests"}.isdisjoint(proved))

    def test_remaining_bytes_and_loop_fuel(self):
        for site in (33, 58):
            for i, op in ((0, "gt"), (1, "ge"), (2, "str_len"), (3, "ge"), (4, "or")):
                fn = copy.deepcopy(self.by_name["json.parse_value"])
                fn["body"]["b"][site]["i"][i-6][1] = op
                self.assertIsNone(cfg.obligations(fn, {}))
        fn = copy.deepcopy(self.by_name["json.parse_value"])
        fn["dec"]["b"][0]["i"][1][3] = 0
        self.assertIsNone(cfg.obligations(fn, {}))
        for name, site in [("hash.tarjan_sccs", 11), ("json.parse_string", 13)]:
            fn = copy.deepcopy(self.by_name[name])
            fn["body"]["b"][site]["i"][-1][3] = 0
            self.assertIsNone(cfg.obligations(fn, {}))

    def test_shrinking_digits(self):
        # Test the local proof without the top-level source pin so that
        # changes to rank, recurrence, guard and mask must fail on semantics.
        mutations = [
            ("bin.sleb64", 0, ("t", 1, 3), 9),
            ("bin.sleb64", 1, ("i", 4, 3), 1),
            ("bin.sleb64", 1, ("t", 1), "%9"),
            ("bin.uleb128", 0, ("i", 0, 3), 1 << 45),
            ("bin.uleb128", 2, ("i", 3, 3), 0),
            ("bin.i64_to_str", 7, ("i", 1, 3), 0),
            ("vm.i64_to_str", 9, ("i", 0, 3), -1),
        ]
        for name, b, path, value in mutations:
            with self.subTest(name=name, block=b, field=path):
                fn = copy.deepcopy(self.by_name[name])
                target = fn["body"]["b"][b]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.assertIsNone(cfg.obligations(fn, {}))

    def test_bad_arithmetic_guards_and_progress(self):
        for name, site, path, value in [
                ("vm.checked_mod", 2, ("i", 0, 3), 62),
                ("vm.checked_div", 0, ("i", 0, 3), 1),
                ("vm.checked_mul", 4, ("i", 0, 3), "$0"),
                ("vm.checked_mul", 2, ("i", 3, 1), "or"),
                ("bin.hex_to_bytes", 0, ("i", 2, 3), 2),
                ("bin.hex_to_bytes", 9, ("i", -2, 3), 3),
                ("vm.primary_alias", 4, ("i", 1, 3), 0),
                ("vm.val_cmp", 33, ("i", 1, 1), "le"),
                ("wire.init_type_pool", 7, ("t", 2, 1), 0),
                ("wire.parse_operands_from", 0, ("i", 5, 3), "$2"),
                ("json.skip_ws", 0, ("i", 1, 3), -1),
                ("bin.parse_u32_bytes", 2, ("i", 0, 1), "gt")]:
            with self.subTest(name=name, field=path):
                fn = copy.deepcopy(self.by_name[name])
                self.assertIsNotNone(cfg.obligations(fn, {}))
                target = fn["body"]["b"][site]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.assertIsNone(cfg.obligations(fn, {}))

    def test_recursive_child_must_be_smaller_and_nonnegative(self):
        original = self.by_name["wire.parse_type"]
        self.assertIsNotNone(cfg.obligations(original, {}))
        for site in (15, 24, 28, 33, 36):
            for offset, op in [(-3, "gt"), (-2, "le"), (-1, "or")]:
                fn = copy.deepcopy(original)
                fn["body"]["b"][site]["i"][offset][1] = op
                self.assertIsNone(cfg.obligations(fn, {}))
        fn = copy.deepcopy(original)
        fn["dec"]["b"][0]["i"][1][3] = 1
        self.assertIsNone(cfg.obligations(fn, {}))

    def test_counting_loops_and_call_closure(self):
        fn = copy.deepcopy(self.by_name["bin.bytes_to_hex"])
        blocks = fn["body"]["b"]
        blocks[0]["t"][1][-1] = 0
        self.assertIsNone(cfg.obligations(fn, {}))
        fn = copy.deepcopy(self.by_name["bin.bytes_to_hex"])
        blocks = fn["body"]["b"]
        blocks[1]["t"][2] = blocks[1]["t"][3]
        self.assertIsNone(cfg.obligations(fn, {}))
        source = copy.deepcopy(self.source)
        fn = next(f for f in source["declarations"] if f["bind"] == "bin.u8")
        fn["body"]["b"][0]["t"] = ["trap", "bad"]
        _, proved = cfg.derive(source)
        self.assertTrue({"bin.u8", "bin.sleb64", "bin.uleb128"}.isdisjoint(proved))


if __name__ == "__main__":
    REPORT = json.loads(Path(sys.argv.pop(1)).read_bytes(), object_pairs_hook=cfg.unique)
    BINARIES = []
    if len(sys.argv) > 2 and not sys.argv[1].startswith("-"):
        BINARIES = [Path(sys.argv.pop(1)).read_bytes() for _ in range(2)]
    unittest.main()
