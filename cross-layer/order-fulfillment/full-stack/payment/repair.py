"""Replay the conventional payment study's admission, persistence and scheduling with a typed native provider."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from sdk_release import upgrade


def replace(path, anchor, new):
    """Require an exact unique source anchor before applying integration wiring."""
    text=path.read_text()
    if text.count(anchor)!=1:
        raise ValueError(f"Missing or repeated anchor in {path.name}: {anchor}")
    path.write_text(text.replace(anchor,new))


def repair(work, output, feed):
    """Keep the frozen control's worker but delegate HTTP recovery and terminal outcome decoding to Cohesive."""
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    upgrade(output,feed,"4709a416","a7a058ee375bfb9fe869be64cc668cf6ae4fbe6f6c4db1bc2a9ca1c96719405a","c9ab455020332005b56d190005450f8bfffb139012d2749480538c325d339426")
    patch=(HERE/"evidence/conventional/session/submission.patch").read_text()
    app=output/"src/Fulfillment.Application"
    for file in ("PaymentAuthorizationStore.cs","PaymentAuthorizations.cs"):
        subprocess.run(["git","apply","--include","src/Fulfillment.Application/"+file,"-p1","-"],input=patch,
                       cwd=output,text=True,check=True)
    store=app/"PaymentAuthorizationStore.cs"
    replace(store,"PaymentAuthorizationStore(NpgsqlDataSource database)","PaymentAuthorizationStore(NpgsqlDataSource database, IFulfillmentBackend backend)")
    replace(store,"SELECT COALESCE(p.amount_minor = $2, false)\n            FROM orders o LEFT JOIN payment_authorizations p ON p.order_id = o.id\n            WHERE o.id = $1",
            "SELECT amount_minor = $2 FROM payment_authorizations WHERE order_id = $1")
    replace(store,"_ => StatusCodes.Status404NotFound","_ => await backend.GetOrder(orderId) is null ? StatusCodes.Status404NotFound : StatusCodes.Status409Conflict")
    worker=app/"PaymentAuthorizations.cs"
    replace(worker,"using System.Net;","using Cohesive.Integrations.Authoring;")
    replace(worker,"    IHttpClientFactory clients,","    IdempotentJsonRequest<PaymentIntent,ProviderDecision<AuthorizedPayment,DeclinedPayment>> processor,")
    text=worker.read_text()
    start=text.index("            using var client =")
    end=text.index("        }\n        catch",start)
    text=text[:start]+"""            var decision = await processor.ExecuteAsync(pending.Key, pending.Intent, cancellationToken);
            switch (decision)
            {
                case ProviderDecision<AuthorizedPayment,DeclinedPayment>.Accepted { Receipt.Reference: { Length: > 0 } reference }:
                    await store.Complete(pending.Key, reference, cancellationToken);
                    break;
                case ProviderDecision<AuthorizedPayment,DeclinedPayment>.Rejected { Reason.Code: "declined" }:
                    await store.Complete(pending.Key, null, cancellationToken);
                    break;
            }
"""+text[end:]
    text=text[:text.index("    private async Task ApplyReply")]+"}\n"
    worker.write_text(text.replace("    private sealed record ProcessorReply(string? Reference, string? Code);\n",""))
    setup="""builder.Services.AddSingleton<PaymentAuthorizationStore>();
builder.Services.AddHttpClient(PaymentAuthorizations.ClientName, client =>
{
    client.BaseAddress = new Uri("http://127.0.0.1:8282/");
    client.Timeout = TimeSpan.FromSeconds(1);
}).ConfigurePrimaryHttpMessageHandler(() => new HttpClientHandler { AllowAutoRedirect = false });
builder.Services.AddSingleton(p => PaymentProcessor.Bind(p.GetRequiredService<IHttpClientFactory>()
    .CreateClient(PaymentAuthorizations.ClientName)));
builder.Services.AddHostedService<PaymentAuthorizations>();
"""
    replace(app/"Program.cs","var app = builder.Build();",setup+"var app = builder.Build();")
    replace(app/"Program.cs","PartnerReservations.Map(app);","PartnerReservations.Map(app);\nPaymentAuthorizations.Map(app);")
    shutil.copyfile(HERE/"repairs/PaymentProcessor.cs",app/"PaymentProcessor.cs")
    # The baseline migration follows its existing startup initializer. Reuse those exact new DDL statements.
    ddl=patch[patch.index("+            CREATE TABLE IF NOT EXISTS payment_authorizations"):].splitlines()
    statements=[]
    for line in ddl:
        if not line.startswith("+            "):
            break
        statements.append(line[13:])
    if not statements or not statements[-1].endswith("';"):
        raise ValueError("Incomplete payment schema in the frozen submission")
    (output/"payment.sql").write_text("\n".join(statements)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","output","feed"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.output.resolve(),args.feed.resolve())
