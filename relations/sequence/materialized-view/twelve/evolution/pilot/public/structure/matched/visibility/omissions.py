"""Keep the page read correct while independently reverting each conventional refresh rule."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from qualify_visibility import adapt, base
from study import seal
from visibility import evaluate, replace


def variants(matched):
    """Revert only one use of the policy to the old stage 14 behavior in each control."""
    slot = dict(arm="Conventional",trial=1,stage=14)
    source = adapt(base(matched,slot).read_text(),slot["arm"])
    for site,old,new in (
        ("facility", '"where s.facility_id=$1" + Visible;', '"where s.facility_id=$1 and not s.cancelled";'),
        ("alias", '""" + Visible;', '""" + " and not s.cancelled";'),
        ("event", 'this is RouteSearch ? !s.RouteHidden : !s.Cancelled','!s.Cancelled')):
        yield dict(**slot,name=site), replace(source,old,new)


def run(args):
    """Exercise every partial update and retain its observed refresh mismatch."""
    def one(item):
        """Bind the sealed control to the hidden scorer before recording the outcome."""
        slot, text = item
        name = slot["name"]
        path = args.output/(name+".cs")
        path.write_text(text)
        seal(path,args.output/name,name)
        target = args.output/"grades"/name
        evaluate(args.locked,args.matrix,args.output,slot,target)
        grade = read_json(target/"grade.json")
        if grade["kind"] != "behavior" or grade["source"] != sha(path):
            raise ValueError(name)
        return dict(name=name,source=sha(path),scorer=grade["scorer"],
                    failed=grade["verdicts"]["failed"],reason=grade["verdicts"]["reason"])

    args.output.mkdir()
    with ThreadPoolExecutor(max_workers=2) as pool:
        dump(args.output/"omissions.json",list(pool.map(one,variants(args.matched))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched","locked","matrix","output"):
        parser.add_argument(key,type=lambda p:Path(p).resolve())
    run(parser.parse_args())
