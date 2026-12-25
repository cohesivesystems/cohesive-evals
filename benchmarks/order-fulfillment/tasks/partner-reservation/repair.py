"""Retain conventional admission and scheduling as controls; bind the native provider through its declared Request."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from sdk_release import upgrade


def replace(path, old, new):
    """Reject a drifted participant source before changing its wiring."""
    source = path.read_text()
    if source.count(old) != 1:
        raise ValueError(f"Expected one matching anchor in {path}")
    path.write_text(source.replace(old,new))


def repair(work, output, feed):
    """Apply the frozen conventional store and worker, replacing their provider realization and order lookup."""
    shutil.copytree(work, output, ignore=shutil.ignore_patterns("obj","bin"))
    app = output / "src/Fulfillment.Application"
    project = app / "Fulfillment.Application.csproj"
    replace(project, "</Project>", '<ItemGroup><PackageReference Include="Cohesive.Integrations" Version="[0.1.0-eval.4a2396da]"/></ItemGroup></Project>')
    upgrade(output, feed, "4a2396da", "6817f2f0219c93901001fca8d9e863bbe94a92c57245e72cd65a85f8aed01a5a", "bdad4d114fb9ce19f75cfd52bf1cd3b16ccd5fcd0622df2ca00e6ff4fede3dae")
    patch = (HERE / "evidence/conventional/session/submission.patch").read_text()
    for filename in ("PartnerReservationStore.cs", "PartnerReservations.cs"):
        subprocess.run(["git","apply","--unsafe-paths","--include","src/Fulfillment.Application/"+filename,"-p1","-"],
                       input=patch,text=True,cwd=output,check=True)
    store = app / "PartnerReservationStore.cs"
    replace(store, "PartnerReservationStore(NpgsqlDataSource database)", "PartnerReservationStore(NpgsqlDataSource database, IFulfillmentBackend backend)")
    replace(store, "        var sku =", "        if (await backend.GetOrder(intent.OrderId) is null) return StatusCodes.Status404NotFound;\n        var sku =")
    replace(store, "SELECT id, $2, $3, $4 FROM orders WHERE id = $1", "VALUES ($1,$2,$3,$4)")
    worker = app / "PartnerReservations.cs"
    replace(worker, "IHttpClientFactory clients,", "Cohesive.Integrations.Authoring.IdempotentJsonRequest<PartnerIntent, PartnerReceipt> partner,")
    source = worker.read_text()
    start = source.index("            using var client =")
    end = source.index("                await store.Complete", start)
    source = source[:start] + """            var receipt = await partner.ExecuteAsync(pending.Key, pending.Intent, cancellationToken);
            var reference = receipt.Reference;
            if (!string.IsNullOrEmpty(reference))
""" + source[end:]
    source = source[:source.index("    private static async Task<string?> ReadReference")] + "}\n"
    worker.write_text(source.replace("using System.Net;\n","").replace("    private sealed record ProviderReply(string? Reference);\n",""))
    program = app / "Program.cs"
    replace(program, "var app = builder.Build();", """builder.Services.AddSingleton<PartnerReservationStore>();
builder.Services.AddHttpClient("PartnerInventory", client =>
{
    client.BaseAddress = new Uri("http://127.0.0.1:8181");
    client.Timeout = TimeSpan.FromSeconds(1);
}).ConfigurePrimaryHttpMessageHandler(() => new HttpClientHandler { AllowAutoRedirect = false });
builder.Services.AddSingleton(p => new PartnerInventory().Reserve.BindIdempotentJson(
    p.GetRequiredService<IHttpClientFactory>().CreateClient("PartnerInventory"), "reservations", "reservations/by-key"));
builder.Services.AddHostedService<PartnerReservations>();
var app = builder.Build();""")
    replace(program,"ReviewService.Map(app);","ReviewService.Map(app);\nPartnerReservations.Map(app);")
    shutil.copyfile(HERE / "repairs/PartnerInventory.cs", app / "PartnerInventory.cs")
    shutil.copyfile(HERE / "repairs/reservation.sql",output / "partner.sql")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work","output","feed"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.output.resolve(),args.feed.resolve())
