import unittest

from yomiori.library import rules


def view(summary=None, item=None):
    return rules.view(summary or {}, item or {})


class KindTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(rules.kind({"type": "article", "doi": "10.1/x", "venue_type": "journal"}), "journal")
        self.assertEqual(rules.kind({"type": "review", "doi": "10.1/x"}), "journal")
        self.assertEqual(rules.kind({"type": "article", "doi": "10.1/x", "venue_type": "conference"}), "conference")
        self.assertEqual(rules.kind({"type": "proceedings-article"}), "conference")
        self.assertEqual(rules.kind({"type": "article", "venue": "arXiv", "arxiv": "2501.00001"}), "preprint")
        self.assertEqual(rules.kind({"type": "article"}), "")  # 没有 DOI 认不准，宁可空着


class MatchTest(unittest.TestCase):
    JOURNAL = {"enabled": True, "match": "all", "conditions": [{"field": "kind", "op": "is", "value": "journal"}], "labels": ["期刊论文"]}

    def test_all_and_any(self):
        v = view({"title_en": "LLM agents for trading", "year": "2024"}, {"work_type": "journal"})
        self.assertEqual(rules.labels_for(v, [self.JOURNAL]), ["期刊论文"])
        any_rule = {"match": "any", "labels": ["新"], "conditions": [
            {"field": "year", "op": "gte", "value": "2025"}, {"field": "title", "op": "contains", "value": "llm"}]}
        self.assertEqual(rules.labels_for(v, [any_rule]), ["新"])
        self.assertEqual(rules.labels_for(v, [{**any_rule, "match": "all"}]), [])

    def test_disabled_and_empty_rules_never_fire(self):
        v = view({"title_en": "x"}, {"work_type": "journal"})
        self.assertEqual(rules.labels_for(v, [{**self.JOURNAL, "enabled": False}]), [])
        self.assertEqual(rules.labels_for(v, [{**self.JOURNAL, "conditions": []}]), [])

    def test_source_and_multi_value_fields(self):
        v = view({"title_en": "x"}, {"found_by": "topic:时序", "tags": ["A/B", "C"], "labels": ["待补全文"]})
        self.assertEqual(v["source"], "daily")
        self.assertEqual(view({}, {})["source"], "import")
        cond = lambda f, op, val="": {"labels": ["y"], "conditions": [{"field": f, "op": op, "value": val}]}
        self.assertEqual(rules.labels_for(v, [cond("source", "is", "daily")]), ["y"])
        self.assertEqual(rules.labels_for(v, [cond("category", "is", "c")]), ["y"])
        self.assertEqual(rules.labels_for(v, [cond("category", "is", "A")]), [])
        self.assertEqual(rules.labels_for(v, [cond("label", "is_not", "待补全文")]), [])
        self.assertEqual(rules.labels_for(v, [cond("doi", "empty")]), ["y"])

    def test_year_and_bad_input(self):
        v = view({"year": "2023"})
        cond = lambda op, val: {"labels": ["y"], "conditions": [{"field": "year", "op": op, "value": val}]}
        self.assertEqual(rules.labels_for(v, [cond("lte", "2023")]), ["y"])
        self.assertEqual(rules.labels_for(v, [cond("gte", "2024")]), [])
        self.assertEqual(rules.labels_for(v, [cond("gte", "abc")]), [])
        bad = {"labels": ["y"], "conditions": [{"field": "title", "op": "regex", "value": "("}]}
        self.assertEqual(rules.labels_for(view({"title_en": "("}), [bad]), [])
        self.assertEqual(rules.labels_for(v, [{"labels": ["y"], "conditions": [{"field": "nope", "op": "is", "value": "1"}]}]), [])


if __name__ == "__main__":
    unittest.main()
