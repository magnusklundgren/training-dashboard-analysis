#!/usr/bin/env python3
"""Saved results that a rewrite has to reproduce.

A reference is a folder with input.json and expected.json, so any language can use it.

    python3 tests/reference.py save        # invented data, tests/reference/, in git
    python3 tests/reference.py save-real   # own data, data/reference-<date>/, ignored by git
    python3 tests/reference.py check       # compare build.py with every saved reference
"""
import importlib.util, json, pathlib, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
NAMES = ("activities", "wellness", "pace", "power", "events", "settings")
sys.path.insert(0, str(HERE))
import invented  # noqa: E402


def load_build():
    spec = importlib.util.spec_from_file_location("build", REPO / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = load_build()


def compute(given):
    """Run build.py on the given data in a temporary folder and return what the page would get."""
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "data").mkdir()
        for name in NAMES:
            (root / "data" / f"{name}.json").write_text(json.dumps(given[name]))
        (root / "log.md").write_text(given["log"])
        (root / "template.html").write_text("/*DATA*/null")
        old = BUILD.ROOT, BUILD.CFG
        BUILD.ROOT, BUILD.CFG = root, dict(given["config"], coaching_dir=tmp)
        try:
            BUILD.build()
        finally:
            BUILD.ROOT, BUILD.CFG = old
        out = json.loads((root / "index.html").read_text())  # what the browser would read
    del out["built"]  # the time of the build
    return out


def differences(want, got, path=""):
    if isinstance(want, dict) and isinstance(got, dict):
        return [d for k in sorted(set(want) | set(got))
                for d in ([f"{path}.{k}: only in one of them"] if (k in want) != (k in got)
                          else differences(want[k], got[k], f"{path}.{k}"))]
    if isinstance(want, list) and isinstance(got, list):
        if len(want) != len(got):
            return [f"{path}: {len(want)} items expected, got {len(got)}"]
        return [d for i, (w, g) in enumerate(zip(want, got)) for d in differences(w, g, f"{path}[{i}]")]
    return [] if want == got else [f"{path}: expected {want!r}, got {got!r}"]


def save(folder, given):
    private = folder.parent != HERE
    folder.mkdir(mode=0o700 if private else 0o755, exist_ok=True)
    for name, value in (("input", given), ("expected", compute(given))):
        lines = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in value.items())
        path = folder / f"{name}.json"
        path.write_text("{\n" + lines + "\n}\n")
        if private:
            path.chmod(0o600)
    print("Saved", folder.relative_to(REPO))


def folders():
    return [HERE / "reference", *sorted((REPO / "data").glob("reference-*"))]


def check(folder):
    given, want = (json.loads((folder / f"{n}.json").read_text()) for n in ("input", "expected"))
    return differences(want, compute(given))


def real():
    given = {n: json.loads((REPO / "data" / f"{n}.json").read_text()) for n in NAMES}
    given["config"] = dict(BUILD.CFG)
    log = pathlib.Path(given["config"].pop("coaching_dir")).expanduser() / "log.md"
    given["log"] = log.read_text() if log.exists() else ""
    return given


def main(command):
    if command == "save":
        save(HERE / "reference", invented.scenario())
    elif command == "save-real":
        given = real()
        folder = REPO / "data" / f"reference-{given['wellness'][-1]['id']}"
        if folder.exists():
            sys.exit(f"{folder.relative_to(REPO)} exists already. Move it first if it should be replaced.")
        save(folder, given)
    elif command == "check":
        bad = 0
        for folder in folders():
            found = check(folder)
            bad += bool(found)
            print(folder.relative_to(REPO), "matches" if not found else f"has {len(found)} differences")
            for line in found[:20]:
                print("  ", line)
        sys.exit(bool(bad))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "")
