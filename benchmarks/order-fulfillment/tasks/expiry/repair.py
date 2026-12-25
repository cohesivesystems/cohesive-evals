"""Complete the frozen code-only author's recovery store using both partner bindings and the original warehouse."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from sdk_release import upgrade


def repair(roots, arm, output, feed):
    """Apply the author's delta once, keep each arm's original admission behavior and wire actual recovery."""
    patch = HERE / "evidence/cohesive/preflight-session/submission.patch"
    project = Path("src/Fulfillment.Application")
    shutil.copytree(roots / arm / "work", output, ignore=shutil.ignore_patterns("bin", "obj"))
    app = output / project
    with TemporaryDirectory() as directory:
        native = Path(directory)
        shutil.copytree(roots / "cohesive/work" / project, native / project)
        subprocess.run(["git", "apply", "--no-index", str(patch)], cwd=native, check=True)
        filename = "PartnerReservationStore.cs"
        authored = (native / project / filename).read_text()
        if arm == "conventional":
            old = (app / filename).read_text()
            start, end = "    public async Task<int> Admit", "    public async Task<PartnerReservationView?> Read"
            authored = authored[:authored.index(start)] + old[old.index(start):old.index(end)] + authored[authored.index(end):]
        (app / filename).write_text(authored)
        shutil.copyfile(native / project / "partner-recovery.sql", app / "partner-recovery.sql")
    csproj = app / "Fulfillment.Application.csproj"
    csproj.write_text(csproj.read_text().replace("</Project>", '<ItemGroup><EmbeddedResource Include="partner-recovery.sql" /></ItemGroup></Project>'))
    if arm != "conventional":
        upgrade(output, feed, "4709a416", "fffe951a73a6c25164691d0e42b2bf77ccdb93d7fa5651dd5edecf9b5c2c9e0c", "342e949b0dffa123028fe3eb407eb3d25d4cf290c9a9e9bac8ff64c3d2d60c22")
    shutil.copyfile(HERE / "repairs/ReplacementWorker.cs", app / "ReplacementWorker.cs")
    client = "ConventionalClient.cs" if arm == "conventional" else "CohesiveClient.cs"
    shutil.copyfile(HERE / "repairs" / client, app / "ReplacementClient.cs")
    program = app / "Program.cs"
    s = program.read_text().replace("builder.Services.AddHostedService<PartnerReservations>();",
        '''builder.Services.AddHostedService<PartnerReservations>();
builder.Services.AddSingleton(p => new ReplacementClient(p.GetRequiredService<IHttpClientFactory>().CreateClient("PartnerInventory")));
builder.Services.AddHostedService<ReplacementWorker>();''')
    program.write_text(s.replace("PartnerReservations.Map(app);",
        "await PartnerReservationStore.Migrate(app.Services.GetRequiredService<NpgsqlDataSource>());\n"
        "PartnerReservations.Map(app);\nReplacementWorker.Map(app);"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path)
    parser.add_argument("arm", choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output", type=Path)
    parser.add_argument("feed", type=Path)
    args = parser.parse_args()
    repair(args.roots.resolve(), args.arm, args.output.resolve(), args.feed.resolve())
