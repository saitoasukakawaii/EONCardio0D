import unittest
from check_impact import match_profile


class ImpactProfileTest(unittest.TestCase):
    def test_extracted_source_is_required_and_pinned(self):
        profiles = [{"id": "split", "hashes": {"a": "1"}, "additional_sources": {"b": "2"}}]
        report = {"changed": {"paper": ["a"]}}
        self.assertEqual(match_profile(report, profiles, {"a": "1", "b": "2"}.get), "split")
        self.assertIsNone(match_profile(report, profiles, {"a": "1"}.get))
        self.assertIsNone(match_profile(report, profiles, {"a": "1", "b": "3"}.get))

    def test_exact_hash_and_path_match(self):
        profiles = [{"id": "reviewed", "hashes": {"a": "1", "b": "2"}}]
        report = {"changed": {"paper1": ["a"], "paper2": ["a", "b"]}}
        self.assertEqual(match_profile(report, profiles, {"a": "1", "b": "2"}.get), "reviewed")
        self.assertIsNone(match_profile(report, profiles, {"a": "1", "b": "3"}.get))
        self.assertIsNone(match_profile({"changed": {"paper1": ["a"]}}, profiles, {"a": "1", "b": "2"}.get))
        self.assertIsNone(match_profile({"changed": {"paper1": ["a", "b", "c"]}}, profiles, {"a": "1", "b": "2", "c": "3"}.get))
        self.assertIsNone(match_profile({"changed": {}}, profiles, {}.get))


if __name__ == "__main__":
    unittest.main()
