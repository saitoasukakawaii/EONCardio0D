"""Review exact dependency profiles without reclassifying historical studies."""
import json
from pathlib import Path
from check_registry import REGISTRY, check, git_hash

PROFILES = Path(__file__).with_name("impact_profiles.json")


def match_profile(report, profiles, hash_file=git_hash):
    actual = {p for paths in report["changed"].values() for p in paths}
    for profile in profiles:
        expected = profile["hashes"]
        # The original registry predates the split into solver and adapters.
        # New implementation files must be pinned too, without rebasing the archive.
        extra = profile.get("additional_sources", {})
        if (actual == set(expected) and
                all(hash_file(p) == h for p, h in expected.items()) and
                all(hash_file(p) == h for p, h in extra.items())):
            return profile["id"]
    return None


def main():
    r = json.loads(REGISTRY.read_text(encoding="utf-8"))
    profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    if profiles["schema_version"] != 1:
        raise ValueError("Unknown impact profile schema")
    report = check(r)
    print(json.dumps(report, indent=2, ensure_ascii=True))
    profile = match_profile(report, profiles["profiles"])
    if profile is None:
        raise SystemExit("Unexpected dependency change; impact review required")
    print("Matched reviewed dependency profile:", profile)
    print("Historical classifications, numerical results, and thresholds unchanged.")


if __name__ == "__main__":
    main()
