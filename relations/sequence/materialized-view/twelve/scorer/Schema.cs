static class Schema
{
    public const string Sources = """
    create table loads(id text collate "C" primary key, reference text, carrier_id text, customer_id text, equipment_id text);
    create index on loads(carrier_id,id);
    create index on loads(customer_id,id);
    create index on loads(equipment_id,id);
    create table customers(id text primary key, name text);
    create table carriers(id text primary key, name text);
    create table equipment(id text primary key, type_id text);
    create index on equipment(type_id,id);
    create table equipment_types(id text primary key, name text);
    create table stops(id text collate "C" primary key, load_id text collate "C", sequence int, facility_id text);
    create index on stops(load_id);
    create index on stops(facility_id,load_id);
    create table shipments(id text collate "C" primary key, load_id text, name text);
    create table tracking_events(like shipments including all);
    create table dispatch_notes(like shipments including all);
    create index on shipments(load_id);
    create index on tracking_events(load_id);
    create index on dispatch_notes(load_id);
    insert into customers values('x','Retail');
    insert into carriers values('x','Rail');
    insert into equipment values('unit','x'),('other','y');
    insert into equipment_types values('x','Box'),('y','Van');
    """;
}
