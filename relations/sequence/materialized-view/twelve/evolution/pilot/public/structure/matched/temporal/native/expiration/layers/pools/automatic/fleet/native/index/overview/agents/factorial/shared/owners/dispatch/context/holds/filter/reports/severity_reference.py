"""Adapt the first pair's existing incremental reports with fixed sharing levels."""
from sharing import replace


def reference(text, arm):
    """Preserve each starter's grouping and eligibility while updating threshold accounting."""
    native = arm == "Cohesive"
    for method, field, measure, counts in (
        ("Contention", "SharedUnits", "sharedUnits", "Units"),
        ("Dispatch", "SharedUnnamedUnits", "dispatchSharedUnnamed", "UnnamedUnits"),
    ):
        signature, = [line for line in text.splitlines() if line.endswith(" " + method + "()")]
        overload = signature[:-1] + "int minimumLoads)"
        text = replace(text, signature, f"{signature} => {method}(2);\n\n{overload}")
        if native:
            text = replace(text, f".Measure {measure};", f".Measure[] {measure};")
            start = text.index(f"        {measure} = ")
            declaration = text[start:text.index(";", start) + 1]
            selector = declaration.split(" = ", 1)[1].removesuffix(";").replace("minimumOwners: 2", "level")
            text = replace(text, declaration,
                           f"        {measure} = Enumerable.Range(2, 3).Select(level =>\n            {selector}).ToArray();")
            group = "groups" if method == "Contention" else "dispatchGroups"
            text = replace(text, f"{overload}\n        => {group}.Snapshot", f"""{overload}
    {{
        CheckLevel(minimumLoads);
        var selected = {measure}[minimumLoads - 2];
        return {group}.Snapshot""")
            end = f"counts[{measure}]" + ("));" if group == "groups" else "),\n            dispatchOrder);")
            text = replace(text, end, end.replace(measure, "selected") + "\n    }")
        else:
            text = replace(text, f"public int {field};", f"public readonly int[] {field} = new int[3];")
            text = replace(text, overload + "\n    {", overload + "\n    {\n        CheckLevel(minimumLoads);")
            text = replace(text, f"totals.{field});", f"totals.{field}[minimumLoads - 2]);")
            for adding in (True, False):
                access = ".GetValueOrDefault(assignment.EquipmentId)" if adding else "[assignment.EquipmentId]"
                level = "1" if adding else "2"
                delta = "++" if adding else "--"
                indent = " " * (20 if counts == "Units" and not adding else 16)
                value = f"totals.{counts}{access}"
                before = f"if ({value} == {level})\n{indent}    totals.{field}{delta};"
                after = f"int crossed = {value}" + (" + 1;" if adding else ";")
                after += f"\n{indent}if (crossed is >= 2 and <= 4)\n{indent}    totals.{field}[crossed - 2]{delta};"
                text = replace(text, before, after)
    anchor = "public sealed class FleetPools\n{"
    return replace(text, anchor, anchor + """
    static void CheckLevel(int minimumLoads)
    {
        if (minimumLoads is < 2 or > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));
    }
""")
