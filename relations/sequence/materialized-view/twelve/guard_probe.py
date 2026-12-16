"""Compile fast ordinary scalar checks beside the original predicates in a disposable SDK."""
import shutil

from retirement import HERE, substitute


def guards(relations, folder):
    """Preflight the specialized expression before either worker starts its schedule."""
    shutil.copy(HERE / "GuardProbe.cs", relations)
    page = relations / "Authoring/TypedPageProbe.cs"
    original = "guards.Add(row => ObservationValidator.ValidateProjectedField(row[ordinal], field, graph));"
    if page.read_text().count(original) != 2:
        raise ValueError("Expected root and child output guards")
    page.write_text(page.read_text().replace(original, original + """
                    checks.Add(FanoutProbe.Check(slots, ordinal, kind, field.Constraints.IsEmpty, guards[^1]));"""))
    substitute(page,
               ("internal bool SupportsTypedPages", "public bool SupportsTypedPages"),
               ("var guards = new List<Func<ObservationValue[], bool>>();", """FanoutProbe.Verify(graph);
            var checks = new List<Expression>();
            var guards = new List<Func<ObservationValue[], bool>>();"""),
               ("return new(compiler.Compile(branch), create, [.. guards]);", """var predicate = checks.Aggregate((Expression)Expression.Constant(true),
                (all, check) => Expression.AndAlso(all, check));
            var fast = Expression.Lambda<Func<ObservationValue[], bool>>(predicate, slots).Compile();
            return new(compiler.Compile(branch), create, [.. guards], fast);"""),
               ("bool>[] Guards)", "bool>[] Guards, Func<ObservationValue[], bool> Fast)"),
               ("foreach (var guard in Guards)", """if (FanoutProbe.Trial == 1) return Fast(slots);
            foreach (var guard in Guards)"""))
    substitute(folder / "references/Cohesive.cs",
               ("static readonly RootedRelation<Document> Plan", "public static readonly RootedRelation<Document> Plan"))
    substitute(folder / "scorer/Program.cs",
               ('Console.WriteLine("ready");', '''if (!Search.Plan.SupportsTypedPages) throw new InvalidOperationException("Missing typed plan");
FanoutProbe.Reset();
Console.WriteLine("ready");'''))
