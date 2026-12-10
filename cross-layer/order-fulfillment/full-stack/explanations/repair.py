"""Reuse each warehouse's existing ranked query inside the same transaction that records its evidence."""
import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from sdk_release import upgrade


def repair(work, arm, output, feed):
    """Build an assessment reference, retaining the condition's existing page and source mappings."""
    shutil.copytree(work, output, ignore=shutil.ignore_patterns("bin","obj"))
    app = output / "src/Fulfillment.Application"
    shutil.copyfile(HERE / "repairs/Assessments.cs",app / "Assessments.cs")
    if arm == "conventional":
        p = app / "OrderStore.cs"
        s = p.read_text()
        a = s.index("        // One statement reads the ticket")
        s = s[:a] + """        await using var connection = await database.OpenConnectionAsync(cancellationToken);
        return await PickList(location,connection,null,cancellationToken);
    }

    internal static async Task<PickListEntry[]> PickList(string location,NpgsqlConnection connection,
        NpgsqlTransaction? transaction,CancellationToken cancellationToken)
    {
""" + s[a:].replace('database.CreateCommand("""','new NpgsqlCommand("""',1).replace('""");','""",connection,transaction);',1)
        p.write_text(s)
        register = ("builder.Services.AddSingleton<OnPickingPage>((site,id,tx,ct) => Contains(site,id,tx,ct));\n"
                    "static async Task<bool> Contains(string site,string id,NpgsqlTransaction tx,CancellationToken ct) =>\n"
                    "    (await OrderStore.PickList(site,tx.Connection!,tx,ct)).Any(e => e.OrderId == id);")
        ticket_sql = ("SELECT a.location,a.priority,o.status,o.remaining,o.shipping_hold,o.released "
                      "FROM orders o JOIN picking_assignment a ON a.order_id=o.id WHERE o.id=$1")
    else:
        upgrade(output,feed,"4a2396da","24421522c7494a8bc0d2424f08b306266d50ca2bf98b79ca489d15e30571245e",
                "d88338cee65e312a7d632cf6c0b2519ad2dd1edddee96f002c5291b03a742803")
        p = app / "PickList.cs"
        s = p.read_text()
        a = s.index("    public static CurrentPage PreparePage")
        b = s.index("    static readonly PostgresPersistenceBindings",a)
        s = s[:a]+"""    public sealed class Pages(NpgsqlDataSource db)
    {
        readonly PostgresQueryReader<string,Entry[]> reader = Warehouse.Bind(db, authority:"orders").Query(
            Eligible, maximumRows:1144, maximumBytes:1144L*((1L<<30)+sizeof(int)));

        public async Task<Entry[]> Read(string id, NpgsqlTransaction? tx, CancellationToken ct)
        {
            var rows = tx is null ? await reader.ReadAsync(id,ct) : await reader.ReadAsync(tx,id,ct);
            return rows.OrderByDescending(x=>x.Priority).ThenBy(x=>x.OrderId,StringComparer.Ordinal).Take(50).ToArray();
        }
    }

"""+s[b:]
        p.write_text(s)
        register = """builder.Services.AddSingleton<PickList.Pages>();
builder.Services.AddSingleton<OnPickingPage>(sp =>
{
    var pages = sp.GetRequiredService<PickList.Pages>();
    return async (site,id,tx,ct) => (await pages.Read(site,tx,ct)).Any(e => e.OrderId == id);
});"""
        ticket_sql = "SELECT location,priority,status,remaining::integer,held,released::integer FROM picking_orders WHERE id=$1"
    (app / "TicketSql.cs").write_text('namespace Fulfillment.Application;\ninternal static class TicketSql\n{\n'
        + f'    internal const string ById = "{ticket_sql}";\n}}\n')
    p = app / "Program.cs"
    s = p.read_text().replace("var app = builder.Build();",register+"\nbuilder.Services.AddSingleton<Assessments>();\nvar app = builder.Build();")
    s = s.replace("p => PickList.PreparePage(p.GetRequiredService<NpgsqlDataSource>())",
                  "p => (site,ct) => p.GetRequiredService<PickList.Pages>().Read(site,null,ct)")
    p.write_text(s.replace("HistoryImport.Map(app);","await Assessments.Map(app);\nHistoryImport.Map(app);"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    parser.add_argument("feed",type=Path)
    args = parser.parse_args()
    repair(args.work.resolve(),args.arm,args.output.resolve(),args.feed.resolve())
