"""Guard candidate CI trigger coverage using actual staging/build inputs.

This is a source-only check: no compiler, native case, browser, or download.
It deliberately accepts only the simple quoted path-list syntax used by the
three workflows, rather than implementing general YAML/GitHub glob parsing.
"""
import ast
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = tuple(".github/workflows/" + name + ".yml" for name in
                  ("multiscale-gui", "windows-multiscale", "linux-gui-candidate"))
CHECK = "tools/release/test_candidate_ci_coverage.py"


def filters(text):
    match = re.search(r"^  pull_request:\n(?:    #[^\n]*\n)*    paths:\n"
                      r"((?:      - '[^'\n]+'\n)+)", text, re.M)
    if not match:
        raise ValueError("expected an explicit pull_request quoted paths list")
    values = [ast.literal_eval(line.strip()[2:]) for line in match[1].splitlines()]
    for value in values:
        bare = value[:-3] if value.endswith("/**") else value
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", bare) or ".." in bare.split("/"):
            raise ValueError("unsupported candidate trigger pattern: " + value)
    return values


def covered(path, patterns):
    return any(path == pattern or (pattern.endswith("/**") and
               path.startswith(pattern[:-2])) for pattern in patterns)


def staging_inputs():
    """Read package source references, so a newly staged file is checked too."""
    inputs = set(WORKFLOWS) | {CHECK, "CMakeLists.txt", "tools/linux/candidate.py"}

    def add(path):
        source = ROOT / path
        if source.is_dir():
            inputs.update(p.relative_to(ROOT).as_posix() for p in source.rglob("*")
                          if p.is_file() and "__pycache__" not in p.parts)
        elif source.is_file():
            inputs.add(source.relative_to(ROOT).as_posix())
        else:
            raise ValueError("missing staging/build source: " + str(path))

    # Windows resource-copy sources include the complete static GUI, curated
    # model trees and reference files, rather than a mirrored list of globs.
    stage = (ROOT / "cmake/StageWindows.cmake").read_text(encoding="utf-8")
    for path in re.findall(r'eon_stage_(?:file|tree)\("([^"$]+)"', stage):
        add(path)
    # Sibling GUI modules are read from the packaging loop as source filenames.
    packaged_modules = re.search(r"foreach\(module IN ITEMS ([^)]*)\)", stage)
    if not packaged_modules:
        raise ValueError("missing Windows GUI module inventory")
    for name in packaged_modules[1].split():
        add("gui/" + name + ".py")
    add("tools/windows/TrackedResources.cmake")

    # Linux's explicitly shipped GUI modules and extra source-relative paths.
    module = ast.parse((ROOT / "tools/linux/candidate.py").read_text(encoding="utf-8"))
    modules = next(ast.literal_eval(node.value) for node in module.body
                   if isinstance(node, ast.Assign) and any(
                       isinstance(t, ast.Name) and t.id == "GUI_MODULES" for t in node.targets))
    for name in modules:
        add("gui/" + name)
    for node in ast.walk(module):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(
                ("validation/", "experimental/")):
            add(node.value)

    add("gui/plot")
    add("gui/artery")
    add("cmake")
    add("include")
    add("src")
    for cmake, base in (("cmake/WindowsApp.cmake", ROOT),
                        ("experimental/transient-api/CMakeLists.txt", ROOT / "experimental/transient-api")):
        inputs.add(cmake)
        text = (ROOT / cmake).read_text(encoding="utf-8")
        include = re.search(r"target_include_directories\(eon-transient PRIVATE\s+([^)]*)\)", text)
        if not include:
            raise ValueError("missing transient include inventory: " + cmake)
        for path in include[1].split():
            add((base / path).resolve().relative_to(ROOT))
    add("experimental/transient-api/main.cpp")

    # All executables explicitly placed in the Windows portable directory.
    windows = (ROOT / "cmake/WindowsApp.cmake").read_text(encoding="utf-8")
    packaged = re.search(r"set_target_properties\((.*?)\s+PROPERTIES RUNTIME_OUTPUT_DIRECTORY", windows, re.S)
    if not packaged:
        raise ValueError("missing packaged executable inventory")
    source = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8") + windows
    for target in packaged[1].split():
        definition = re.search(r"add_executable\(" + re.escape(target) + r"\s+([^)]*)\)", source)
        if not definition:
            raise ValueError("missing packaged executable source: " + target)
        for path in definition[1].split():
            add(path)
    return inputs


class CandidateCoverage(unittest.TestCase):
    def test_all_actual_candidate_inputs_trigger_each_gate(self):
        inputs = staging_inputs()
        self.assertGreater(len(inputs), 100)
        for workflow in WORKFLOWS:
            with self.subTest(workflow=workflow):
                text = (ROOT / workflow).read_text(encoding="utf-8")
                missing = sorted(path for path in inputs if not covered(path, filters(text)))
                self.assertEqual([], missing, "candidate changes would bypass qualification")
                self.assertIn("-B " + CHECK, text)

    def test_prior_gui_and_native_source_omissions_are_detected(self):
        patterns = filters((ROOT / WORKFLOWS[0]).read_text(encoding="utf-8"))
        for pattern, source in (("gui/**", "gui/server.py"),
                                ("src/**", "src/simulation.cpp"),
                                ("examples/**", "examples/mixed.yaml")):
            with self.subTest(pattern=pattern):
                self.assertIn(source, staging_inputs())
                self.assertFalse(covered(source, [p for p in patterns if p != pattern]))

    def test_historical_evidence_only_changes_do_not_restart_candidate_jobs(self):
        unrelated = ("docs/production-evidence.md", "tools/production/receipt.json",
                     "validation/replay/doyle2021/replay.csv",
                     "experimental/hybrid-be-tangent/test_phase_inverse.cpp")
        for workflow in WORKFLOWS:
            patterns = filters((ROOT / workflow).read_text(encoding="utf-8"))
            for path in unrelated:
                with self.subTest(workflow=workflow, path=path):
                    self.assertFalse(covered(path, patterns))


if __name__ == "__main__":
    unittest.main()
