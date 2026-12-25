"""Summarize non-overlapping driver time and PostgreSQL costs for large facility renames."""
from statistics import mean

from batch_percentiles import percentiles
from fanout_profile_summary import INPUTS
from skew_summary import ARMS, HERE, quiet, read_json

READ = {7, 8, 9, 10, 11, *range(18, 26), 33}
WRITE = {3, 5, 16}


def metrics(sample):
    """Separate actual SQL and MongoDB overlap from statement totals and write calls."""
    spans = sample["stores"]
    times = {name: span["ms"] for name, span in spans["calls"].items()}
    phases = sample["phases"]

    def server(ids, key="execMs"):
        """Sum top-level counters for the selected frozen statement IDs."""
        return sum(c[key] for c in sample["server"] if c["statement"] in ids)

    result = {key: spans[key] for key in ("sqlOnly", "mongoOnly", "overlap")}
    result["union"] = sum(result.values())
    result.update(total=sample["ms"], source=phases["source"]["ms"], sourceCpu=phases["source"]["cpuMs"],
                  sourceMiB=phases["source"]["bytes"] / 2**20, reads=server(READ), reverseSql=server({36, 38}),
                  write=phases["write"]["ms"], writeCpu=phases["write"]["cpuMs"], writeSql=server(WRITE),
                  deleteSql=server({3}), insertSql=server({5}), upsertSql=server({16}),
                  writeWAL=server(WRITE, "walBytes") / 2**20, readHits=server(READ, "hits"),
                  readMiss=server(READ, "reads"), writeHits=server(WRITE, "hits"),
                  writeMiss=server(WRITE, "reads"), dirtied=server(WRITE, "dirtied"))
    result["throughDto"] = sum(phases[p]["ms"] for p in (*INPUTS, "projection") if p in phases)
    result["throughDtoCpu"] = sum(phases[p]["cpuMs"] for p in (*INPUTS, "projection") if p in phases)
    result.update(times)
    return result


def report(rows):
    """Show paired means, tails and the slowest decile without summing concurrent clocks."""
    for size in (400, 800):
        for arm in ARMS:
            data = [metrics(r["results"][arm]["samples"][-1]) for r in rows
                    if r["results"][arm]["samples"][-1]["page"] == size]
            if not data:
                continue
            print(size, arm, len(data))
            print({k: round(mean(d[k] for d in data), 3) for k in data[0]})
            ordered = sorted(data, key=lambda d: d["total"])
            split = len(ordered) * 9 // 10
            for group in (ordered[:split], ordered[split:]):
                if group:
                    print(len(group), {k: round(mean(d[k] for d in group), 2)
                                       for k in ("total", "source", "write", "commit", "reverse")})
            print("p95", round(percentiles([d["total"] for d in data])[1], 2))


def replay(rows):
    """Compare alternating text and JSONB timings on the same serialized pages."""
    for row in rows:
        print(row["arm"], row["size"], "MiB", round(row["bytes"] / 2**20, 3), "idle", row["idle"])
        print("live write wall, plan, execution", round(row["wallMs"], 3),
              *(round(sum(s[k] for s in row["writes"]), 3) for k in ("planMs", "execMs")))
        for parse in (False, True):
            samples = [s for s in row["runs"] if s["parse"] == parse]
            print("jsonb" if parse else "text",
                  {k: round(mean(s[k] for s in samples), 3) for k in ("ms", "plan", "exec")})


if __name__ == "__main__":
    cycles = [r for r in read_json(HERE / "store-profile.json")["conditions"]["runs"] if r["step"] >= 5]
    report(cycles)
    print("Low load")
    report([r for r in cycles if quiet(r)])
    replay(read_json(HERE / "payload-costs.json")["conditions"]["runs"])
