-- Replay the SDK's normalized upsert into two logged copies after all document checks.
-- Both start with a prior generation, so repeated keys already have GIN postings.
begin;
create table prior_docs (scope uuid, root text collate "C", primary key(scope,root));
insert into prior_docs select scope, root from cohesive_root_documents;
insert into prior_docs select '00000000-0000-0000-0000-000000000000', root from cohesive_root_documents;
create table indexed (
    scope uuid, root text collate "C", keys text[] collate "C" not null,
    primary key(scope,root), foreign key(scope,root) references prior_docs on delete cascade);
create table plain (like indexed including indexes);
alter table plain add foreign key(scope,root) references prior_docs on delete cascade;
create index indexed_keys on indexed using gin(keys) with (fastupdate=off);
insert into indexed select '00000000-0000-0000-0000-000000000000',root,keys from cohesive_root_dependencies;
insert into plain select * from indexed;

-- Undo the length prefix outside the measurement. The equality check below covers the round trip.
create temp table pages as
with numbered as (
    select *, (row_number() over(order by root)-1)/20 as page from cohesive_root_dependencies
), tokens as (
    select page, root, split_part(k, ':', 1)::int as n, substr(k, strpos(k, ':')+1) as payload
    from numbered cross join lateral unnest(keys) u(k)
)
select page, array_agg(left(payload,n)) as inputs, array_agg(substr(payload,n+1)) as lookups,
       array_agg(root) as owners, array_agg(distinct root order by root) as ids
from tokens group by page;

create temp table observations (destination text, page int, ms double precision, wal bigint);
create function pg_temp.replay(target text) returns void language plpgsql as $$
declare
    upsert text;
    generation uuid;
    batch record;
    plan jsonb;
    matches boolean;
begin
    select distinct scope into strict generation from cohesive_root_dependencies;
    select replace(replace(query, '$6', ''':'''), '"public".cohesive_root_dependencies', quote_ident(target))
        into strict upsert from pg_stat_statements
        where dbid=(select oid from pg_database where datname=current_database())
          and calls=26 and rows=512 and query like 'with packed%insert into "public".cohesive_root_dependencies%';
    for batch in select * from pages order by page loop
        execute 'explain (analyze, wal, timing off, format json) ' || upsert into plan
            using generation, batch.inputs, batch.lookups, batch.owners, batch.ids;
        insert into observations values(target, batch.page, (plan#>>'{0,Execution Time}')::float8,
                                        (plan#>>'{0,Plan,WAL Bytes}')::bigint);
    end loop;
    execute format('select count(*)=512 and bool_and(a.keys is not distinct from b.keys)
                    from (select * from %I where scope=$1) a
                    full join cohesive_root_dependencies b using(scope,root)', target)
        into matches using generation;
    if matches is not true then raise exception 'Replay mismatch for %', target; end if;
end $$;
do $$ begin
    if right(current_database(),1)::int % 2 = 0 then
        perform pg_temp.replay('indexed');
        perform pg_temp.replay('plain');
    else
        perform pg_temp.replay('plain');
        perform pg_temp.replay('indexed');
    end if;
end $$;
select json_object_agg(destination, totals) from (
    select destination, json_build_object('pages',count(*),'ms',sum(ms),'wal',sum(wal)) totals
    from observations group by destination
) results;
rollback;
