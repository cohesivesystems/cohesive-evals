public static class SchemaChanges
{
    public static async Task Apply(Func<string,Task> sql)
    {
        await sql("alter table customers add column external_reference text");
#if MANAGERS
        await sql("""
        alter table customers add column manager_id text;
        create index on customers(manager_id,id);
        create table account_managers(id text collate "C" primary key,name text not null);
        """);
#endif
#if ALIASES
        await sql("""
        create table facility_aliases(id text collate "C" primary key, customer_id text not null,
            facility_id text not null, name text not null, unique(customer_id,facility_id));
        create index on facility_aliases(facility_id,customer_id);
        """);
#endif
#if ASSIGNMENTS
        await sql("""
        create table equipment_assignments(id text collate "C" primary key,load_id text collate "C" not null,
            equipment_id text not null);
        create index on equipment_assignments(load_id,id);
        create index on equipment_assignments(equipment_id,load_id);
        """);
#endif
#if ACTIVE
        await sql("alter table stops add column cancelled boolean not null default false");
#endif
#if SHIPMENT_NOTES
        await sql("alter table dispatch_notes rename column load_id to shipment_id");
#endif
    }
}
