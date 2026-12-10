"""Upgrade the native predictor transport while preserving the frozen worker and revision-fenced score store."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from sdk_release import upgrade


def replace(path, old, new):
    """Apply an exact wiring change, stopping when the participant source differs."""
    text=path.read_text()
    if text.count(old)!=1:
        raise ValueError(f"Expected a unique anchor in {path.name}")
    path.write_text(text.replace(old,new))


def repair(work, arm, output, feed):
    """Reproduce the code-only implementation in the MCP arm, then bind the same typed predictor in both."""
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    if arm=="cohesive-mcp":
        subprocess.run(["git","apply","--no-index",str(HERE/"evidence/cohesive/session/submission.patch")],cwd=output,check=True)
    app=output/"src/Fulfillment.Application"
    replace(app/"Fulfillment.Application.csproj","</Project>",'<ItemGroup><PackageReference Include="Cohesive.Integrations" Version="[0.1.0-eval.3312bd13]"/></ItemGroup></Project>')
    upgrade(output,feed,"3312bd13","a1238236fe9dcd57264c22c2ffbf7e4425af1c09d50f8c57cf0e1235e91126b9","97a833f3775ffe788e6934be5105a578984482a02512d92a83f386a537421ecd")
    program=app/"Program.cs"
    text=program.read_text()
    begin=text.index("builder.Services.AddHttpClient<CutoffRiskWorker>")
    end=text.index("builder.Services.AddSingleton<IFulfillmentBackend",begin)
    program.write_text(text[:begin]+'''builder.Services.AddHttpClient("forecasts",client =>
{
    client.BaseAddress = new Uri("http://127.0.0.1:8383");
    client.Timeout = TimeSpan.FromSeconds(2);
});
builder.Services.AddSingleton(p => new Forecasting().Predict.BindRepeatableJsonQuery(
    p.GetRequiredService<IHttpClientFactory>().CreateClient("forecasts"), "predict"));
builder.Services.AddHostedService<CutoffRiskWorker>();
'''+text[end:])
    worker=app/"CutoffRiskWorker.cs"
    replace(worker,"using System.Text.Json;","using System.Text.Json;\nusing Cohesive.Integrations.Authoring;")
    replace(worker,"CutoffRiskWorker(HttpClient client,","CutoffRiskWorker(RepeatableJsonQuery<CarrierPrediction,CarrierEstimate> client,")
    text=worker.read_text()
    a=text.index("            using var response =")
    b=text.index("                await store.Save",a)
    worker.write_text(text[:a]+'''            var estimate = await client.ExecuteAsync(prediction, stoppingToken);
            if (estimate.ModelVersion == prediction.ModelVersion && estimate.RiskBasisPoints is >= 0 and <= 10000)
'''+text[b:])
    shutil.copyfile(HERE/"repairs/Forecasting.cs",app/"Forecasting.cs")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    parser.add_argument("feed",type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.arm,args.output.resolve(),args.feed.resolve())
