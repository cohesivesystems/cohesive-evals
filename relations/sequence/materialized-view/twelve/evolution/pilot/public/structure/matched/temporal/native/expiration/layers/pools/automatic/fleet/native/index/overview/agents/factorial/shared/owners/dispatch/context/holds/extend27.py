"""Install the same public history and contract in author packets and disposable scorer builds."""
from sharing import replace


def extend(work):
    """Add one optional detail field and the independent equipment hold table."""
    contract = work / "Contract.cs"
    text = replace(contract.read_text(), "string? TypeName, string? Pool = null);",
                   "string? TypeName, string? Pool = null, string? HoldReason = null);")
    contract.write_text(text + """
public sealed record EquipmentHold(string Id, string EquipmentId, long EffectiveFrom, string Name, long? ExpiresAt = null);
""")
    schema = work / "SchemaChanges.cs"
    ddl = '''        await sql("""
        create table equipment_holds(id text primary key,equipment_id text not null,effective_from bigint not null,
            name text not null,expires_at bigint check (expires_at > effective_from),unique(equipment_id,effective_from));
        """);
'''
    schema.write_text(replace(schema.read_text(), "    }\n}", ddl + "    }\n}"))
