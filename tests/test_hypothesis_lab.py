from dataclasses import replace
import unittest

from praxis.hypothesis_lab import FIXTURES, PROBES, State, run


class HypothesisLabTests(unittest.TestCase):
    def collect(self, fixture):
        state = State()
        for probe in PROBES:
            self.assertEqual(state.next_probe(), probe)
            state = state.record_probe(fixture.response(probe.code), authorized=True)
        return state

    def test_same_initial_state_has_alternatives_and_no_hint(self):
        state = State()
        self.assertEqual(len(state.hypotheses()), 3)
        self.assertEqual({h.status for h in state.hypotheses()}, {"untested"})
        self.assertEqual({h.evidence_id for h in state.hypotheses()}, {"E0"})
        self.assertIsNone(state.suggested_hint())

    def test_contrasting_scripted_checks_route_differently(self):
        for fixture, expected in zip(FIXTURES[:3], ("rule", "calculation", "application")):
            with self.subTest(expected=expected):
                state = self.collect(fixture)
                self.assertEqual(state.suggested_hint().code, expected)
                self.assertEqual([h.evidence_id for h in state.hypotheses()], ["E1", "E2", "E3"])
                self.assertIsNone(state.next_probe())

    def test_multiple_difficulties_not_collapsed_into_one(self):
        state = self.collect(FIXTURES[3])
        self.assertEqual([h.code for h in state.hypotheses() if h.status.startswith("difficulty")],
                         ["rule", "calculation"])
        self.assertEqual(state.suggested_hint().code, "rule")

    def test_missing_is_unresolved_not_failure_and_all_pass_no_claim(self):
        state = self.collect(FIXTURES[4])
        self.assertEqual([h.status for h in state.hypotheses()],
                         ["unresolved (no response)", "demonstrated on this check",
                          "unresolved (no response)"])
        self.assertIsNone(state.suggested_hint())
        all_pass = self.collect(FIXTURES[5])
        self.assertTrue(all(h.status == "demonstrated on this check" for h in all_pass.hypotheses()))
        self.assertIsNone(all_pass.suggested_hint())

    def test_permission_and_pause(self):
        state = State()
        with self.assertRaises(ValueError):
            state.record_probe("5")
        state = state.record_probe("5", authorized=True)
        with self.assertRaises(ValueError):
            state.deliver_hint()
        paused = replace(state, paused=True)
        self.assertIsNone(paused.next_probe())
        self.assertIsNone(paused.suggested_hint())
        with self.assertRaises(ValueError):
            paused.record_probe("11", authorized=True)
        with self.assertRaises(ValueError):
            paused.deliver_hint(authorized=True)
        self.assertEqual(paused.evidence, state.evidence)
        self.assertEqual(replace(paused, paused=False).next_probe().code, "calculation")

    def test_hint_freezes_probes_and_requires_separate_reattempt(self):
        state = State().record_probe("5", authorized=True).deliver_hint(authorized=True)
        self.assertIsNone(state.next_probe())
        self.assertIsNone(state.suggested_hint())
        self.assertIsNone(state.reattempt)
        with self.assertRaises(ValueError):
            state.record_reattempt("9:35")
        with self.assertRaises(ValueError):
            replace(state, paused=True).record_reattempt("9:35", authorized=True)
        state = state.record_reattempt("9:35", authorized=True)
        self.assertTrue(state.reattempt.passed)
        self.assertEqual(len(state.evidence), 1)
        self.assertIsNone(state.transfer)
        with self.assertRaises(ValueError):
            state.record_reattempt("9:35", authorized=True)

    def test_transfer_is_separate_terminal_no_coaching_needed(self):
        with self.assertRaises(ValueError):
            State().record_transfer("10:50")
        for reply, expected in [("10:50", True), ("10:49", False), ("11:00", False),
                                ("10:59", True), ("10:99", False), ("malformed", False), (None, None)]:
            with self.subTest(reply=reply):
                state = State(paused=True).record_transfer(reply, authorized=True)
                self.assertEqual(state.transfer.passed, expected)
                self.assertEqual(state.evidence, ())
                self.assertIsNone(state.next_probe())
                self.assertIsNone(state.suggested_hint())
                with self.assertRaises(ValueError):
                    state.record_transfer(reply, authorized=True)

    def test_terminal_cli_blocks_pause_and_shows_separate_evidence(self):
        choices = iter(("1", "1", "5", "1", "2", "5", "2", "3", "4"))
        output = []
        self.assertEqual(run(lambda _: next(choices), output.append), 0)
        trace = "\n".join(output)
        self.assertEqual(trace.count("Scripted response:"), 1)
        self.assertEqual(trace.count("Coach:"), 1)
        self.assertEqual(trace.count("That action is unavailable."), 2)
        self.assertIn("R1: 9:35", trace)
        self.assertIn("T1: 10:45", trace)
        self.assertIn("not evidence of learning", trace)

    def test_no_request_no_probes_or_hints(self):
        choices = iter(("3", "q"))
        output = []
        self.assertEqual(run(lambda _: next(choices), output.append), 0)
        self.assertNotIn("Scripted response:", "\n".join(output))
        self.assertNotIn("Coach:", "\n".join(output))

    def test_cancelled_session(self):
        self.assertEqual(run(lambda _: "q", lambda _: None), 0)
        def eof(_):
            raise EOFError
        self.assertEqual(run(eof, lambda _: None), 0)


if __name__ == "__main__":
    unittest.main()
