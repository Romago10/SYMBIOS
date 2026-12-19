"""Metric contract tests: actual runner records plus deliberate protocol deviations."""
import copy
import unittest
from uuid import UUID

from praxis.metrics import build_report, complementarity
from praxis.runner import run_matched
from symbios.store import EventStore


def _group(session, phase):
    return next(g for g in session["groups"] if g["phase"]==phase)


def _reseq(records):
    for i,e in enumerate(records,1):
        e["seq"]=i
    return records


class MetricsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with EventStore(":memory:") as store:
            run=run_matched(store,seed=42)
            cls.events=store.replay(run.session_ids[0]) # baseline
            cls.both=store.replay()

    def setUp(self):
        self.events=copy.deepcopy(type(self).events)

    def session(self):
        return build_report(self.events)["sessions"][0]

    def test_units_denominators_sources_and_missingness(self):
        s=self.session()
        train,probe=_group(s,"training"),_group(s,"transfer")
        self.assertEqual(train["accuracy"]["unit"],"training_attempt")
        self.assertEqual(train["accuracy"]["denominator"],12)
        self.assertEqual(probe["accuracy"]["unit"],"designated_unaided_probe_task")
        self.assertEqual(probe["accuracy"]["eligible"],6)
        self.assertEqual(probe["accuracy"]["observed"],5)
        self.assertEqual(probe["accuracy"]["missing_reasons"],{"row_limit":1})
        self.assertEqual(probe["accuracy"]["value"],0.8)
        self.assertEqual(probe["condition"],"unaided")
        self.assertEqual(probe["condition_assignment"],"baseline")
        self.assertIsNone(probe["active_policy_version"])
        self.assertEqual(train["evidence_counts"]["machine-verified"],12)
        self.assertEqual(probe["evidence_counts"]["machine-verified"],6)
        self.assertEqual(probe["boolean_outcomes_by_source"]["machine-verified"],5)

    def test_prompt_counts_and_recovery_windows(self):
        train,probe=_group(self.session(),"training"),_group(self.session(),"transfer")
        self.assertEqual(train["prompt_use"]["by_type"]["conceptual_hint"],4)
        self.assertEqual(train["prompt_use"]["by_level"]["2"],4)
        self.assertEqual(train["prompt_use"]["denominator"],6)
        self.assertEqual(probe["prompt_use"]["value"],0)
        self.assertEqual(probe["prompt_use"]["observed"],6)
        recovery=train["error_recovery"]
        self.assertEqual((recovery["numerator"],recovery["denominator"]),(2,6))
        self.assertEqual(recovery["missing_reasons"],{"censored_no_observed_recovery_opportunity":2})
        self.assertEqual(recovery["excluded"],4) # correct attempts, not errors
        self.assertIsNone(probe["error_recovery"]["value"])

    def test_calibration_pairs_targets_and_zero_elapsed(self):
        last=next(e for e in self.events if e["event_type"]=="outcome")
        last["payload"]["elapsed_ms"]=0
        s=self.session()
        train,probe=_group(s,"training"),_group(s,"transfer")
        self.assertEqual(train["calibration"]["value"],0.25)
        self.assertEqual(train["calibration"]["denominator"],6)
        self.assertEqual(probe["calibration"]["denominator"],5)
        self.assertEqual(probe["calibration"]["missing"],1)
        self.assertEqual(train["attempt_elapsed"]["missing"],12)
        self.assertIsNone(train["attempt_elapsed"]["value"])
        self.assertEqual(train["scorer_elapsed"]["observed"],12)

    def test_non_machine_evidence_not_silently_reclassified(self):
        outcome=next(e for e in self.events if e["event_type"]=="outcome")
        outcome["payload"]["evidence"]["source"]="self-reported"
        train=_group(self.session(),"training")
        self.assertEqual(train["accuracy"]["observed"],11)
        self.assertEqual(train["accuracy"]["exclusion_reasons"],{"non_machine_evidence:self-reported":1})
        self.assertEqual(train["evidence_counts"]["self-reported"],1)

    def test_missing_outcome_and_missing_end_not_completed(self):
        last_outcome=max(i for i,e in enumerate(self.events) if e["event_type"]=="outcome")
        del self.events[last_outcome]
        self.events.pop() # no session_ended
        _reseq(self.events)
        s=self.session()
        probe=_group(s,"transfer")
        self.assertEqual(s["status"],"incomplete")
        self.assertEqual(probe["completed_tasks"],5)
        self.assertEqual(probe["accuracy"]["eligible"],6)
        self.assertIn("probe_incomplete",probe["accuracy"]["missing_reasons"])

    def test_probe_assistance_excludes_instead_of_scoring_as_wrong(self):
        i=next(i for i,e in enumerate(self.events) if e["event_type"]=="attempt" and e["condition"]=="unaided")
        attempt=self.events[i]
        config=self.events[0]["payload"]["configuration"]
        e=copy.deepcopy(attempt)
        e.update({"event_id":str(UUID(int=999)), "event_type":"assistance","actor":"ai",
                  "policy_version":config["policy_version"],"model_id":config["model_id"],
                  "payload":{"type":"conceptual_hint","prompt_level":2,"text":"synthetic violation"}})
        self.events.insert(i,e)
        _reseq(self.events)
        probe=_group(self.session(),"transfer")
        self.assertEqual(probe["accuracy"]["excluded"],1)
        self.assertEqual(probe["accuracy"]["exclusion_reasons"],{"assistance_during_probe":1})
        self.assertEqual(probe["prompt_use"]["all_recorded_by_type"]["conceptual_hint"],1)

    def test_wrong_phase_and_duplicate_outcome_are_excluded(self):
        outcome=next(e for e in self.events if e["event_type"]=="outcome")
        task=outcome["task_id"]
        outcome["payload"]["phase"]="transfer"
        train=_group(self.session(),"training")
        self.assertEqual(train["accuracy"]["exclusion_reasons"],{"outcome_contract_mismatch":2})
        self.assertEqual(train["invalid_tasks"],1)
        self.assertEqual(next(t for t in train["tasks"] if t["task_id"]==task)["status"],"excluded")
        self.events=copy.deepcopy(type(self).events)
        i=next(i for i,e in enumerate(self.events) if e["event_type"]=="outcome")
        extra=copy.deepcopy(self.events[i])
        extra["event_id"]=str(UUID(int=999))
        self.events.insert(i+1,extra)
        train=_group(_reseq_and_session(self.events),"training")
        self.assertEqual(train["accuracy"]["exclusion_reasons"],{"unlinked_or_duplicate_outcome":2})

    def test_prediction_requires_prospective_target_and_evidence_link(self):
        first=next(e for e in self.events if e["event_type"]=="prediction")
        outcome=next(e for e in self.events if first["event_id"] in e["evidence_ids"] and e["event_type"]=="outcome")
        outcome["evidence_ids"].remove(first["event_id"])
        train=_group(self.session(),"training")
        self.assertEqual(train["calibration"]["exclusion_reasons"],{"prediction_outcome_link_mismatch":1})
        self.assertEqual(train["calibration"]["observed"],5)

    def test_unmatched_pair_invalidates_transfer_only(self):
        plan=self.events[0]["payload"]["configuration"]["task_plan"]
        probe=next(t for t in plan if t["phase"]=="transfer")
        probe["pair_id"]="unmatched"
        presentation=next(e for e in self.events if e["event_type"]=="task_presented" and e["task_id"]==probe["task_id"])
        presentation["payload"]["pair_id"]="unmatched"
        s=self.session()
        self.assertEqual(_group(s,"transfer")["accuracy"]["exclusion_reasons"],{"unmatched_training_pair":1})
        self.assertEqual(_group(s,"training")["accuracy"]["observed"],12)

    def test_no_human_or_unplanned_metrics_and_legacy_history(self):
        other=copy.deepcopy(self.events)
        other[0]["payload"]["configuration"]["data_mode"]="human"
        self.assertEqual(build_report(other)["sessions"][0]["reason"],"non_synthetic_mode_not_supported")
        self.assertEqual(build_report(self.events[1:])["sessions"][0]["status"],"unreportable")
        extra=copy.deepcopy(next(e for e in self.events if e["event_type"]=="attempt"))
        extra["task_id"]="unexpected"
        extra["event_id"]=str(UUID(int=888))
        self.events.insert(-1,extra)
        s=_reseq_and_session(self.events)
        self.assertEqual(s["unexpected_task_event_counts"],{"unexpected":1})
        self.assertEqual(s["status"],"incomplete")

    def test_unavailable_acquisition_retention_and_complementarity(self):
        report=build_report(self.events)
        self.assertIsNone(report["sessions"][0]["acquisition"]["value"])
        self.assertFalse(report["sessions"][0]["retention_collected"])
        self.assertIsNone(report["complementarity"]["value"])
        self.assertEqual(report["complementarity"]["human_only_accuracy"]["observed"],0)
        self.assertIsNone(report["complementarity"]["human_only_accuracy"]["value"])

    def test_complementarity_requires_exact_comparable_complete_sets(self):
        joint={"a":True,"b":True}; human={"a":True,"b":False}; ai={"a":False,"b":True}
        value=complementarity(joint,human,ai,comparable=True)
        self.assertEqual(value["value"],0.5)
        self.assertEqual(value["denominator"],2)
        self.assertEqual(value["ai_only_accuracy"]["denominator"],2)
        self.assertIsNone(complementarity(joint,human,ai)["value"])
        self.assertIsNone(complementarity(joint,human,{"a":True},comparable=True)["value"])
        missing=complementarity(joint,human,{"a":False,"b":None},comparable=True)
        self.assertIsNone(missing["value"])
        self.assertEqual(missing["missing"],1)

    def test_matched_comparison_requires_same_seed_and_plan(self):
        all_records=copy.deepcopy(type(self).both)
        first=next(e for e in all_records if e["event_type"]=="session_started")
        first["payload"]["configuration"]["seed"]+=1
        self.assertEqual(build_report(all_records)["matched_comparisons"][0]["reason"],"unmatched_configuration_or_plan")

    def test_early_end_followed_by_events_is_unreportable(self):
        end=self.events.pop()
        self.events.insert(2,end)
        _reseq(self.events)
        self.assertEqual(self.session()["reason"],"invalid_session_end")

    def test_acquisition_and_actual_prespecified_retention(self):
        records=_probe_fixture(self.events[0]["payload"]["configuration"])
        session=build_report(records)["sessions"][0]
        acquisition=session["acquisition"]
        self.assertEqual(acquisition["value"],1.0)
        self.assertEqual(acquisition["pre"]["denominator"],1)
        self.assertEqual(acquisition["post"]["denominator"],1)
        self.assertTrue(session["retention_collected"])
        self.assertEqual(_group(session,"retention")["accuracy"]["value"],1.0)
        records=_probe_fixture(self.events[0]["payload"]["configuration"], missing_post=True)
        session=build_report(records)["sessions"][0]
        self.assertIsNone(session["acquisition"]["value"])
        self.assertEqual(session["acquisition"]["pre"]["denominator"],1)
        self.assertEqual(session["acquisition"]["post"]["missing"],1)
        self.assertFalse(session["retention_collected"])

    def test_unprespecified_and_early_retention_excluded(self):
        for mode in ("missing_due","early"):
            records=_probe_fixture(self.events[0]["payload"]["configuration"], retention_mode=mode)
            group=_group(build_report(records)["sessions"][0],"retention")
            self.assertEqual(group["accuracy"]["exclusion_reasons"],{"retention_followup_not_verified":1})

    def test_wait_is_counted_separately_as_zero_level(self):
        assistance=next(e for e in self.events if e["event_type"]=="assistance")
        assistance["payload"].update({"type":"wait","prompt_level":0,"text":""})
        assistance["model_id"]=None
        prompts=_group(self.session(),"training")["prompt_use"]
        self.assertEqual(prompts["by_type"]["wait"],1)
        self.assertEqual(prompts["by_level"]["0"],1)
        self.assertEqual(prompts["numerator"],4)

    def test_empty_report_does_not_invent_zero_accuracy(self):
        report=build_report([])
        self.assertEqual(report["sessions"],[])
        self.assertEqual(report["matched_comparisons"],[])
        self.assertIsNone(report["complementarity"]["value"])


def _probe_fixture(base_config, *, missing_post=False, retention_mode="valid"):
    config=copy.deepcopy(base_config)
    def item(name):
        return {"task_id":name,"pair_id":"synthetic-pair","split":"probe","phase":name,
                "condition":"unaided","designated_attempt_index":1,
                "prediction_target":"first_attempt_correct","prediction_attempt_index":1}
    config["task_plan"]=[item("pre"),item("post"),item("retention")]
    retention=config["task_plan"][-1]
    if retention_mode!="missing_due":
        retention.update({"retention_from_task_id":"post","retention_due_utc":"2026-12-20T00:00:00Z"})
    with EventStore(":memory:") as store:
        n=0
        def append(kind,payload,*,task=None,refs=(),stamp="2026-12-19T00:00:00Z"):
            nonlocal n
            n+=1
            return store.append({"event_id":str(UUID(int=n)),"session_id":str(UUID(int=1000)),
                "timestamp_utc":stamp,"schema_version":1,"actor":"system","event_type":kind,
                "task_id":task,"condition":"unaided" if task else config["condition_assignment"],
                "policy_version":None,"model_id":None,"payload":payload,"evidence_ids":list(refs)})
        append("session_started",{"configuration":config})
        for name,correct in (("pre",False),("post",None if missing_post else True),("retention",True)):
            stamp="2026-12-21T00:00:00Z" if name=="retention" and retention_mode!="early" else "2026-12-19T00:00:00Z"
            presented=append("task_presented",{"task_id":name,"pair_id":"synthetic-pair","split":"probe",
                "task_set_version":config["task_set_version"]},task=name,stamp=stamp)
            pred=append("prediction",{"target":"first_attempt_correct","probability":0.5},task=name,refs=[presented],stamp=stamp)
            attempt=append("attempt",{"candidate":"SELECT 1","attempt_index":1,"elapsed_ms":None},task=name,stamp=stamp)
            if name=="post" and missing_post:
                continue
            append("outcome",{"correct":correct,"error_class":None,"elapsed_ms":0,
                "scorer_version":config["scorer_version"],"phase":name,
                "evidence":{"source":"machine-verified"},"task_complete":True,"attempt_index":1,
                "designated_submission":True,"prediction_target":"first_attempt_correct"},
                task=name,refs=[attempt,pred],stamp=stamp)
        append("session_ended",{"status":"incomplete" if missing_post else "completed"},stamp="2026-12-21T00:00:00Z")
        return store.replay()


def _reseq_and_session(records):
    return build_report(_reseq(records))["sessions"][0]


if __name__=="__main__":
    unittest.main()
