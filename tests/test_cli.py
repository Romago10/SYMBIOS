"""Offline bundle, export, failure preservation and HTML structural tests."""
import copy
import csv
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from praxis.metrics import build_report
from symbios import cli
from symbios.store import EventStore


class ReportParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []
        self.hrefs = []
        self.tags = []
        self.open_details = 0
        self.events = 0
        self.stack = []
        self.void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
                     "meta", "param", "source", "track", "wbr"}
        self.unbalanced = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        if "href" in values:
            self.hrefs.append(values["href"])
        if tag == "details" and "open" in values:
            self.open_details += 1
        if tag == "li" and values.get("class") == "event":
            self.events += 1
        if tag not in self.void:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.unbalanced.append(tag)
        else:
            self.stack.pop()


class CliTests(unittest.TestCase):
    def setUp(self):
        for name in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            guard = patch(name, side_effect=AssertionError("network forbidden"))
            guard.start()
            self.addCleanup(guard.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "demo"

    def test_complete_bundle_and_hashes(self):
        manifest = cli.create_demo(self.output, seed=42)
        self.assertEqual(manifest["status"], "completed")
        self.assertEqual(manifest["event_count"], 148)
        self.assertEqual(set(p.name for p in self.output.iterdir()), {
            "events.sqlite", "events.jsonl", "metrics.json", "metrics.csv", "report.html", "manifest.json"
        })
        self.assertEqual(json.loads((self.output/"manifest.json").read_text()), manifest)
        for name, info in manifest["artifacts"].items():
            data = (self.output/name).read_bytes()
            self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(info["bytes"], len(data))

    def test_jsonl_and_database_replay_identical_report(self):
        cli.create_demo(self.output)
        records = [json.loads(line) for line in (self.output/"events.jsonl").read_text().splitlines()]
        with EventStore(self.output/"events.sqlite") as store:
            self.assertEqual(records, store.replay())
        self.assertEqual(build_report(records), json.loads((self.output/"metrics.json").read_text()))
        self.assertEqual(len(records),148)

    def test_csv_rows_match_json_and_null_is_blank(self):
        cli.create_demo(self.output)
        report = json.loads((self.output/"metrics.json").read_text())
        expected = {(s["session_id"],g["phase"],name):g[name]
                    for s in report["sessions"] for g in s["groups"]
                    for name in cli._METRICS}
        with (self.output/"metrics.csv").open(newline="",encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows),24)
        for row in rows:
            metric=expected[(row["session_id"],row["phase"],row["metric"])]
            for key in cli._COUNT_FIELDS + ("value",):
                self.assertEqual(row[key],"" if metric[key] is None else str(metric[key]))
            for key in ("missing_reasons","exclusion_reasons"):
                self.assertEqual(json.loads(row[key]),metric[key])
            self.assertEqual(row["data_mode"],"synthetic")

    def test_html_event_anchors_local_files_and_structure(self):
        cli.create_demo(self.output)
        text=(self.output/"report.html").read_text(encoding="utf-8")
        parser=ReportParser()
        parser.feed(text)
        parser.close()
        self.assertEqual(parser.stack, [])
        self.assertEqual(parser.unbalanced, [])
        self.assertEqual(len(set(parser.ids)),len(parser.ids))
        self.assertEqual(parser.events,148)
        self.assertEqual(parser.open_details,0)
        for href in parser.hrefs:
            if href.startswith("#"):
                self.assertIn(href[1:],parser.ids)
            else:
                self.assertIn(href,("events.jsonl","events.sqlite","metrics.json","metrics.csv","manifest.json"))
                self.assertTrue((self.output/href).is_file())
        self.assertNotIn("script",parser.tags)
        self.assertNotIn("iframe",parser.tags)
        self.assertIn("Synthetic engineering run only",text)
        self.assertIn("33.3%",text)
        self.assertIn("50.0%",text)
        self.assertIn("80.0%",text)
        self.assertIn("1 missing",text)

    def test_plain_language_overview_precedes_collapsed_technical_report(self):
        cli.create_demo(self.output)
        page = (self.output/"report.html").read_text(encoding="utf-8")
        start = page.index('<section class="intro"')
        boundary = page.index('<details class="technical-report"')
        overview = page[start:boundary]
        for phrase in (
            "Can AI help us learn to do more on our own?",
            "not a human learning study",
            "This is not a recorded experiment",
            "4 of 12", "6 of 12", "4 of 5",
            "1 missing", "0 excluded",
            "It does not show that adaptive coaching improves real human learning.",
        ):
            self.assertIn(phrase, overview)
        self.assertEqual(overview.count("4 of 5"), 2)
        for phrase in ("task_presented", "SELECT ", "Brier score", "model backed"):
            self.assertNotIn(phrase, overview)
        self.assertTrue(page[boundary:].startswith('<details class="technical-report" id="technical-report">'))
        self.assertIn("Interaction evidence", page[boundary:])
        self.assertIn("Run provenance", page[boundary:])
        # Missing values remain unmeasured and excluded observations are visible.
        unobserved = {"value": None, "denominator": 0, "numerator": None, "missing": 2, "excluded": 1}
        cell = cli._plain_metric(unobserved, "correct independent tasks", "Example", "fixed")
        self.assertIn("Not measured", cell)
        self.assertIn("2 missing", cell)
        self.assertIn("1 excluded", cell)

    def test_html_escapes_untrusted_text_and_attributes(self):
        cli.create_demo(self.output)
        records=[json.loads(line) for line in (self.output/"events.jsonl").read_text().splitlines()]
        report=json.loads((self.output/"metrics.json").read_text())
        data=copy.deepcopy(records)
        attack='<script>alert(1)</script><img src="https://example.invalid/"><a href="javascript:alert(1)">x</a>'
        attempt=next(e for e in data if e["event_type"]=="attempt")
        attempt["payload"]["candidate"]=attack
        text=cli._render_html(report,data)
        parser=ReportParser()
        parser.feed(text)
        self.assertNotIn("script",parser.tags)
        self.assertNotIn("img",parser.tags)
        self.assertNotIn("javascript:alert(1)",parser.hrefs)
        self.assertIn("&lt;script&gt;",text)
        self.assertNotIn(attack,text)

    def test_existing_output_refused_and_not_modified(self):
        self.output.mkdir()
        sentinel=self.output/"keep.txt"
        sentinel.write_text("existing",encoding="utf-8")
        with self.assertRaises(FileExistsError):
            cli.create_demo(self.output)
        self.assertEqual(sentinel.read_text(),"existing")
        self.assertEqual([p.name for p in self.output.iterdir()],["keep.txt"])

    def test_invalid_seed_refused_before_output_creation(self):
        for seed in (True,-1,2**32,3.5):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                cli.create_demo(self.output,seed=seed)
            self.assertFalse(self.output.exists())

    def test_failed_run_retains_incomplete_manifest_and_database(self):
        with patch("praxis.runner.score",side_effect=RuntimeError("injected synthetic failure")):
            with self.assertRaises(RuntimeError):
                cli.create_demo(self.output)
        manifest=json.loads((self.output/"manifest.json").read_text())
        self.assertEqual(manifest["status"],"incomplete")
        self.assertEqual(manifest["error_type"],"RuntimeError")
        self.assertIn("events.sqlite",manifest["artifacts"])
        with EventStore(self.output/"events.sqlite") as store:
            self.assertEqual(store.replay()[-1]["payload"]["status"],"incomplete")
        self.assertFalse((self.output/"report.html").exists())

    def test_cli_exit_status_success_and_collision(self):
        out,err=io.StringIO(),io.StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            rc=cli.main(["demo","--seed","42","--output",str(self.output)])
        self.assertEqual(rc,0)
        self.assertIn("148 events",out.getvalue())
        self.assertEqual(err.getvalue(),"")
        before=(self.output/"manifest.json").read_bytes()
        with redirect_stdout(io.StringIO()),redirect_stderr(err):
            rc=cli.main(["demo","--output",str(self.output)])
        self.assertEqual(rc,1)
        self.assertIn("already exists",err.getvalue())
        self.assertEqual(before,(self.output/"manifest.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
