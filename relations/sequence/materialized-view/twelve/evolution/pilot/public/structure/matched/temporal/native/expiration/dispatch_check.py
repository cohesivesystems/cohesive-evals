"""Test a single dispatch substitution on an isolated copy of the failed final."""
import argparse
from pathlib import Path
from cohesive_evals.evidence import sha, dump, read_json
from expiry import checks, qualify17, replace
from study import seal
from repair_study import verdict


def check(args):
    """Keep the repair outside the official grades, validate its parent and unchanged driver."""
    name = "Cohesive-1-1"
    source = args.output / "final" / name / "submission.cs"
    grade = read_json(args.output / "final/grades" / name / "grade.json")
    if grade["kind"] != "runtime" or grade["source"] != sha(source):
        raise ValueError(name)
    old = ": view.ApplyAsync(before, after);"
    new = ": ((IMaterializedView<Document>)view).ApplyAsync(before, after);"
    folder = args.output / "dispatch"
    folder.mkdir()
    patched = folder / "test.cs"
    patched.write_text(replace(source.read_text(), old, new))
    seal(patched, folder / name, name)
    with checks():
        qualify17.evaluate(args, folder, dict(name=name, arm="Cohesive", stage=14))
        result = read_json(folder / "grades" / name / "grade.json")
        if result["source"] != sha(patched) or any(grade[k] != result[k] for k in ("images","scorer")):
            raise ValueError(name)
        dump(folder / "diagnosis.json", dict(name=name, source=sha(source), old=old, new=new,
                                            patched=sha(patched), outcome=verdict(result)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked", "matrix", "output"):
        parser.add_argument(key, type=Path)
    check(parser.parse_args())
