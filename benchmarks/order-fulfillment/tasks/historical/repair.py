"""Apply the post-session warehouse import worker to a separate copy of the frozen application."""
import argparse
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent


def repair(work, output):
    """Register the PostgreSQL batch worker and its control routes without modifying frozen evidence."""
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    app = output/"src/Fulfillment.Application"
    shutil.copyfile(HERE/"repairs/HistoryImport.cs",app/"HistoryImport.cs")
    program = app/"Program.cs"
    text = program.read_text()
    for anchor,extra in (("var app = builder.Build();","builder.Services.AddSingleton<HistoryImport>();\nbuilder.Services.AddHostedService(provider => provider.GetRequiredService<HistoryImport>());\n"),
                         ("HostSetup.Configure(app);","HistoryImport.Map(app);\n")):
        if text.count(anchor)!=1:
            raise ValueError("Missing or ambiguous registration: "+anchor)
        text = text.replace(anchor,extra+anchor)
    program.write_text(text)
    relation = app/"PickList.cs"
    if relation.exists():
        # The protocol now stages 1,024 tickets alongside the previous 120 live assignments.
        # Ordinal sorting takes place after reading eligible rows, so retain the full input budget.
        query = relation.read_text()
        for previous, current in (("maximumRows: 120,", "maximumRows: 1144,"),
                                  ("maximumBytes: 120L *", "maximumBytes: 1144L *")):
            if query.count(previous) != 1:
                raise ValueError("Expected the previous stage's typed read budget")
            query = query.replace(previous,current)
        relation.write_text(query)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    repair(args.work,args.output)
