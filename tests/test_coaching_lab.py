import json
import unittest
from unittest.mock import patch

from praxis import coaching_lab as L
from praxis.cross_domain_cases import BASE
from symbios.model import ModelAdapterError


class CoachingLabTests(unittest.TestCase):
    def test_proposal_confirmation_replacement_cancel_revoke(self):
        base = L.Preferences()
        with self.assertRaises(ValueError):
            base.confirm()
        with self.assertRaises(ValueError):
            base.propose("other")
        proposed = base.propose("principle-hint")
        self.assertEqual(proposed.permitted, tuple(BASE))
        self.assertIsNone(proposed.confirmed)
        confirmed = proposed.confirm()
        self.assertEqual(confirmed.permitted, (*BASE, "principle-hint"))
        self.assertIsNone(confirmed.draft)
        alternative = confirmed.propose("self-check")
        self.assertEqual(alternative.permitted, confirmed.permitted)
        self.assertEqual(alternative.cancel(), confirmed)
        changed = alternative.confirm()
        self.assertEqual(changed.permitted, (*BASE, "self-check"))
        self.assertEqual(changed.revoke(), base)
        self.assertEqual(alternative.revoke(), base)

    def test_offline_mapping_is_explicit_and_respects_authorization(self):
        for i, preference in [(1, "principle-hint"), (2, "step-cue"), (3, "self-check")]:
            request = L.REQUESTS[i]
            pending = L.Preferences().propose(preference)
            for strategy in ("direct", "need-routed"):
                result = L.decide(pending, request, strategy)
                self.assertEqual(result.code, "clarify")
                self.assertEqual(result.source, "scripted_authorized_clarification_fallback")
                enabled = L.decide(pending.confirm(), request, strategy)
                self.assertEqual(enabled.code, preference)
                self.assertTrue(enabled.hint)
                self.assertEqual(enabled.source, "scripted_mapped")
                self.assertIsNone(enabled.model_id)
                self.assertEqual(L.decide(pending.confirm().revoke(), request, strategy).code, "clarify")

    def test_gate_does_not_invoke_selector_even_with_preference(self):
        def forbidden(*_):
            self.fail("Called model for independent time or no request")
        state = L.Preferences().propose("self-check").confirm()
        for req, source in zip(L.REQUESTS[-2:], ("explicit_pause", "no_request")):
            for strategy in ("direct", "need-routed"):
                result = L.decide(state, req, strategy, forbidden)
                self.assertEqual((result.code, result.source, result.permitted, result.hint),
                                 ("wait", source, ("wait",), ""))

    def test_live_choice_validated_and_router_not_allowed_to_override_permissions(self):
        state = L.Preferences().propose("step-cue").confirm()
        request = L.REQUESTS[1]
        def bad(*_):
            return "principle-hint", "qwen3:4b", None
        with self.assertRaises(ModelAdapterError):
            L.decide(state, request, "direct", bad)
        outcome = L.decide(state, request, "need-routed",
                           lambda *_: ("explain_relationship", "qwen3:4b", None))
        self.assertEqual(outcome.code, "clarify")
        self.assertEqual(outcome.source, "model_need_authorized_clarification_fallback")
        with self.assertRaises(ModelAdapterError):
            L.decide(state, request, "need-routed", lambda *_: ("bad-need", "qwen3:4b", None))
        result = L.decide(state, request, "direct", lambda *_: ("wait", "qwen3:4b", "a"*64))
        self.assertEqual(result.source, "direct_model_choice")
        self.assertEqual(result.inventory_digest, "a"*64)
        self.assertEqual(result.hint, "")

    def test_only_authored_requests_are_allowed(self):
        with self.assertRaises(ValueError):
            L.decide(L.Preferences(), L.Request("Private", "my personal details", "general_start"), "direct")
        with self.assertRaises(ValueError):
            L.decide(L.Preferences(), L.REQUESTS[0], "other")

    def test_live_configuration_requires_both_review_flags(self):
        with patch("symbios.model.OllamaAdapter._exchange") as exchange:
            for cloud, license_ok in ((False, True), (True, False), (False, False)):
                with self.assertRaises(ModelAdapterError):
                    L.local_selector("qwen3:4b", 5, confirm_cloud_disabled=cloud,
                                     confirm_local_model_license=license_ok)
            L.local_selector("qwen3:4b", 5, confirm_cloud_disabled=True,
                             confirm_local_model_license=True)
            exchange.assert_not_called()

    def test_live_uses_existing_transport_schema_and_only_synthetic_projection(self):
        model = "qwen3:4b"
        observations = []
        def exchange(adapter, method, path, body, limit, deadline):
            self.assertEqual(adapter.host, "127.0.0.1")
            observations.append((method, path))
            if path == "/api/tags":
                return {"models": [{"name": model, "model": model, "size": 100,
                                     "details": {"format": "gguf"}, "digest": "e"*64}]}
            self.assertEqual((method, path), ("POST", "/api/chat"))
            data = json.loads(body)
            field = data["format"]["required"][0]
            visible = json.loads(data["messages"][1]["content"])
            self.assertNotIn("fake_need", visible)
            self.assertNotIn("author_acceptable", visible)
            if field == "action":
                self.assertEqual(visible["learner_statement"], L.REQUESTS[1].statement)
                self.assertEqual(set(visible), {"task", "learner_statement", "permitted_actions"})
                self.assertEqual(data["format"]["properties"][field]["enum"], [*BASE, "principle-hint"])
                chosen = "principle-hint"
            else:
                self.assertEqual(visible, {"observable_statement": L.REQUESTS[1].statement})
                chosen = "explain_relationship"
            self.assertFalse(data["stream"])
            self.assertFalse(data["think"])
            self.assertNotIn("tools", data)
            return {"model": model, "done": True, "done_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps({field: chosen})}}

        with patch("symbios.model.OllamaAdapter._exchange", new=exchange):
            select = L.local_selector(model, 5, confirm_cloud_disabled=True, confirm_local_model_license=True)
            state = L.Preferences().propose("principle-hint").confirm()
            for strategy in ("direct", "need-routed"):
                result = L.decide(state, L.REQUESTS[1], strategy, select)
                self.assertEqual(result.code, "principle-hint")
                self.assertEqual(result.model_id, model)
                self.assertEqual(result.inventory_digest, "e"*64)
            self.assertEqual(observations, [("GET", "/api/tags"), ("POST", "/api/chat")]*2)

    def test_live_callable_rejects_unapproved_synthetic_input_and_vocabulary(self):
        with patch("symbios.model.OllamaAdapter._exchange") as exchange:
            select = L.local_selector("qwen3:4b", 5, confirm_cloud_disabled=True,
                                      confirm_local_model_license=True)
            for request, permitted in [
                (L.REQUESTS[-1], tuple(BASE)),
                (L.Request("private", "not authored", "general_start"), tuple(BASE)),
                (L.REQUESTS[0], (*BASE, "transfer-prompt")),
            ]:
                with self.assertRaises(ModelAdapterError):
                    select(request, permitted, "direct")
            exchange.assert_not_called()

    def test_live_bad_wire_response_fails_instead_of_rendering_untrusted_text(self):
        model = "qwen3:4b"
        def exchange(adapter, method, path, body, limit, deadline):
            if path == "/api/tags":
                return {"models": [{"name": model, "model": model, "size": 100,
                                     "details": {"format": "gguf"}, "digest": "e"*64}]}
            return {"model": model, "done": True,
                    "message": {"role": "assistant", "content": '{"action":"principle-hint"}'}}
        with patch("symbios.model.OllamaAdapter._exchange", new=exchange):
            select = L.local_selector(model, 5, confirm_cloud_disabled=True,
                                      confirm_local_model_license=True)
            # Principle-hint is not in the unconfirmed schema.
            with self.assertRaises(ModelAdapterError):
                L.decide(L.Preferences(), L.REQUESTS[1], "direct", select)

    def test_cli_transitions_and_no_automatic_decisions(self):
        answers = iter(["2", "p", "1", "2", "c", "2", "3", "p", "2", "x", "2",
                        "r", "2", "6", "7", "q"])
        output = []
        L.lab(ask=lambda _: next(answers), emit=output.append)
        decisions = [line for line in output if line.startswith("Decision: ")]
        self.assertEqual(decisions, ["Decision: Ask a clarifying question"]*2 +
                         ["Decision: Explain the idea", "Decision: Ask a clarifying question",
                          "Decision: Explain the idea", "Decision: Ask a clarifying question",
                          "Decision: Wait", "Decision: Wait"])
        self.assertTrue(any("Proposed only" in s for s in output))

    def test_failure_has_no_hint_or_fake_fallback(self):
        def fail(*_):
            raise ModelAdapterError("bad response")
        answers = iter(["2", "q"])
        output = []
        L.lab(selector=fail, ask=lambda _: next(answers), emit=output.append)
        self.assertTrue(any("failed. No hint" in s for s in output))
        self.assertFalse(any(s.startswith("Coach (authored text):") for s in output))
        self.assertFalse(any(s.startswith("Decision:") for s in output))


if __name__ == "__main__":
    unittest.main()
