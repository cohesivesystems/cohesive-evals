-- Replay one verified generation. All permanent objects are disposable logged
-- copies. Seed the same old keys before each arm to exercise existing postings.
begin;
create extension pageinspect;
create table prior_docs (scope uuid, root text collate "C", primary key(scope,root));
insert into prior_docs select scope, root from cohesive_root_documents;
insert into prior_docs select md5(n::text)::uuid, root
from cohesive_root_documents cross join generate_series(0,5) n;
create table indexed (
    scope uuid, root text collate "C", keys text[] collate "C" not null,
    primary key(scope,root), foreign key(scope,root) references prior_docs on delete cascade);
create table plain (like indexed including indexes);
alter table plain add foreign key(scope,root) references prior_docs on delete cascade;
create index indexed_keys on indexed using gin(keys) with (fastupdate=off);

-- Both inputs are ready before EXPLAIN. Reconstruct the SDK's three parallel
-- arrays from the length-prefixed tokens and retain exact arrays for the control.
-- Count actual posting-tree pages outside EXPLAIN. Metapage statistics can
-- lag until vacuum, which would change the history under test.
create function pg_temp.data_pages() returns int language sql as $$
    select count(*)::int
    from generate_series(1, pg_relation_size('indexed_keys') / current_setting('block_size')::int - 1) b
    cross join lateral gin_page_opaque_info(get_raw_page('indexed_keys', b)) p
    where 'data' = any(p.flags)
$$;

create type packed_row as (root text, keys text[]);
create temp table pages as
with numbered as (
    select *, (row_number() over(order by root)-1)/50 as page from cohesive_root_dependencies
), tokens as (
    select page, root, split_part(k, ':', 1)::int as n, substr(k, strpos(k, ':')+1) as payload
    from numbered cross join lateral unnest(keys) u(k)
), raw as (
    select page, array_agg(left(payload,n)) as inputs, array_agg(substr(payload,n+1)) as lookups,
           array_agg(root) as owners
    from tokens group by page
), ready as (
    select page, array_agg(root order by root) as ids,
           array_agg(row(root,keys)::packed_row order by root) as packed
    from numbered group by page
)
select * from raw join ready using(page);

create temp table results (position serial, retired int, arm text, ms float8, wal bigint, pages int, roots int, memberships int, data_before int, data_after int);
create procedure pg_temp.replay(arm text, retired int) language plpgsql as $$
declare
    target text := case when arm like '%_gin' then 'indexed' else 'plain' end;
    generation uuid;
    upsert text;
    batch record;
    plan jsonb;
    matches boolean;
    elapsed float8 := 0;
    bytes bigint := 0;
    batches int := 0;
    roots int;
    memberships int;
    before_pages int;
    after_pages int;
begin
    select distinct scope into strict generation from cohesive_root_dependencies;
    execute format('truncate %I', target);
    -- Keep the current generation live in both cases. In the churn control,
    -- insert the replacement before deleting its predecessor, without vacuum.
    for n in 0..retired loop
        execute format('insert into %I select $1,root,keys from cohesive_root_dependencies order by root', target)
            using md5(n::text)::uuid;
        if n > 0 then
            execute format('delete from %I where scope=$1', target) using md5((n-1)::text)::uuid;
        end if;
    end loop;
    if target = 'indexed' then
        before_pages := pg_temp.data_pages();
    end if;
    -- The last verified operation is the 64-owner refresh. It uses the same
    -- upsert as the scan. Restore the separator normalized by pg_stat_statements.
    select replace(replace(query, '$6', ''':'''), '"public".cohesive_root_dependencies', quote_ident(target))
        into strict upsert from pg_stat_statements
        where dbid=(select oid from pg_database where datname=current_database())
          and calls=2 and query like 'with packed%insert into "public".cohesive_root_dependencies%';
    if arm like 'ready%' then
        upsert := format('insert into %I as stored(scope,root,keys)
            select $1, root, keys from unnest($2::packed_row[])
            on conflict(scope,root) do update set keys=excluded.keys
            where stored.keys is distinct from excluded.keys', target);
    end if;
    for batch in select * from pages order by page loop
        if arm like 'ready%' then
            execute 'explain (analyze, wal, timing off, format json) ' || upsert into plan
                using generation, batch.packed;
        else
            execute 'explain (analyze, wal, timing off, format json) ' || upsert into plan
                using generation, batch.inputs, batch.lookups, batch.owners, batch.ids;
        end if;
        elapsed := elapsed + (plan#>>'{0,Execution Time}')::float8;
        bytes := bytes + (plan#>>'{0,Plan,WAL Bytes}')::bigint;
        batches := batches + 1;
    end loop;
    execute format('select count(*),sum(cardinality(a.keys)),bool_and(a.keys is not distinct from b.keys)
                    from (select * from %I where scope=$1) a
                    full join cohesive_root_dependencies b using(scope,root)', target)
        into roots, memberships, matches using generation;
    if matches is not true or roots <> 512 or memberships <> 5696 or batches <> 11 then
        raise exception 'Replay mismatch for %', arm;
    end if;
    if target = 'indexed' then
        after_pages := pg_temp.data_pages();
    end if;
    insert into results(retired,arm,ms,wal,pages,roots,memberships,data_before,data_after)
        values(retired,arm,elapsed,bytes,batches,roots,memberships,before_pages,after_pages);
end $$;
-- RUNS
select json_agg(r order by position) from results r;
rollback;
