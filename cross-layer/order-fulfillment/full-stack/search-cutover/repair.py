"""Build a post-session warehouse publisher from each participant's own frozen application."""
import argparse
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from sdk_release import upgrade


def replace(path,old,new):
    """Reject a drifted source anchor instead of silently producing a partially wired application."""
    text=path.read_text()
    if text.count(old)!=1:
        raise ValueError(f"Expected one anchor in {path.name}: {old}")
    path.write_text(text.replace(old,new))


def repair(work,arm,output,release):
    """Retain the live reader, add transactional capture and bind the arm's external document target."""
    native=arm!="conventional"
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    app=output/"src/Fulfillment.Application"
    if native:
        project=app/"Fulfillment.Application.csproj"
        replace(project,"</Project>",'<ItemGroup><PackageReference Include="Cohesive.Adapters.Elastic" Version="[0.1.0-eval.e8c90c47]"/></ItemGroup></Project>')
        upgrade(output,release,"e8c90c47","411ee64686825670836afc7bd7f1c67f952be9666755f96a7da74bbc46376387",
                "d1e4096fbc7240d25ae1fec39ea3f5e99d8f1f9075c9a32dc6d642af5bb65df0")
    program=app/"Program.cs"
    if native:
        pick=app/"PickList.cs"
        replace(pick,"public static void MapPickList(this WebApplication app)","public static CurrentPage PreparePage(NpgsqlDataSource db)")
        replace(pick,"        var db = app.Services.GetRequiredService<NpgsqlDataSource>();\n","")
        replace(pick,'app.MapGet("/locations/{id}/pick-list", async (string id, CancellationToken ct) =>','return async (id, ct) =>')
        replace(pick,'.Take(50).ToArray());','.Take(50).ToArray();')
        replace(program,'app.MapPickList();','')
        reader='PickList.PreparePage(p.GetRequiredService<NpgsqlDataSource>())'
        row="PickList.Entry"
    else:
        replace(program,'app.MapGet("/locations/{id}/pick-list", async (string id, IFulfillmentBackend backend, CancellationToken cancellationToken) =>\n    Results.Ok(await backend.GetPickList(id, cancellationToken)));','')
        reader='p.GetRequiredService<IFulfillmentBackend>().GetPickList'
        row="PickListEntry"
    (app/"PickRow.cs").write_text(f"global using PickRow = Fulfillment.Application.{row};\n")
    setup=f'''builder.Services.AddSingleton(new Elastic.Clients.Elasticsearch.ElasticsearchClient(new Uri("http://127.0.0.1:9200")));
builder.Services.AddSingleton<CurrentPage>(p => {reader});
builder.Services.AddSingleton<SearchTarget>();
builder.Services.AddSingleton<WarehousePublication>();
builder.Services.AddHostedService(p => p.GetRequiredService<WarehousePublication>());
'''
    replace(program,"var app = builder.Build();",setup+"var app = builder.Build();")
    replace(program,"HistoryImport.Map(app);","HistoryImport.Map(app);\nWarehousePublication.Map(app);")
    shutil.copyfile(HERE/"repairs/WarehousePublication.cs",app/"WarehousePublication.cs")
    shutil.copyfile(HERE/"repairs"/("CohesiveTarget.cs" if native else "ConventionalTarget.cs"),app/"SearchTarget.cs")
    table,key=("cohesive_orders","order_id") if native else ("orders","id")
    sql=(HERE/"repairs/capture.sql").read_text()+f"""
CREATE OR REPLACE TRIGGER pick_order_change AFTER INSERT OR UPDATE OR DELETE ON {table}
FOR EACH ROW EXECUTE FUNCTION enqueue_pick_change('{key}');
"""
    (output/"publish.sql").write_text(sql)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--release",type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.arm,args.output.resolve(),args.release)
