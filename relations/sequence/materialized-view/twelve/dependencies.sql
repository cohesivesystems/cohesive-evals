-- Both destinations are logged and reference the same #741 documents. Never modify the SDK schema.
begin;
create table edges (like cohesive_root_dependencies including indexes);
alter table edges add foreign key(scope,root) references cohesive_root_documents on delete cascade;
create table owners (
    scope uuid, root text collate "C", keys text[] collate "C" not null,
    primary key(scope,root),
    foreign key(scope,root) references cohesive_root_documents on delete cascade);
-- Charge GIN maintenance on insertion instead of leaving work on a pending list.
create index owners_keys on owners using gin(keys) with(fastupdate=off);

-- Length prefix keeps input and lookup boundaries distinct even with embedded punctuation.
create function pg_temp.token(text,text) returns text language sql immutable strict as
    'select length($1)::text || '':'' || $1 || $2';
create temp table seed as
    select d.*, ((dense_rank() over(order by root)-1)/20)::int as page
    from cohesive_root_dependencies d;
create index on seed(page);
analyze seed;
create temp table metrics(round int, layout text, operation text, execution_ms float8,
                          planning_ms float8, fk_calls int, fk_ms float8);
create temp table checks(name text, passed boolean);

insert into checks select 'fixture', count(*)=5696 and count(distinct root)=512
    and count(distinct scope)=1 and count(distinct page)=26 from seed;
create temp table probes as
    select input_id,lookup,count(*) as n from seed where lookup in ('single','group')
    group by input_id,lookup;
insert into probes select input_id,lookup,count(*) from seed group by input_id,lookup
    having count(*)=512 order by input_id,lookup limit 1;
insert into checks select 'selectivity', array_agg(n order by n)=array[1,64,512]::bigint[] from probes;

create function pg_temp.measure(i int, label text, op text, statement text) returns void
language plpgsql as $$
declare plan jsonb;
begin
    execute 'explain (analyze, timing on, format json) ' || statement into plan;
    insert into metrics values(i,label,op,(plan->0->>'Execution Time')::float8,
        (plan->0->>'Planning Time')::float8,coalesce((plan#>>'{0,Triggers,0,Calls}')::int,0),
        (plan#>>'{0,Triggers,0,Time}')::float8);
end $$;

-- Change one lookup on the first full page. Page-local wanted rows stand
-- in for the adapter's zipped arrays, outside the measured statements.
create temp table wanted as select * from seed where page=0;
analyze wanted;
create function pg_temp.reconcile(i int, label text, op text) returns void
language plpgsql as $$
begin
    if label='edges' then
        -- Match #741's indexed scope + owner array and three-column EXCEPT.
        perform pg_temp.measure(i,label,op,format($stmt$
            with desired as (
                select input_id,lookup,root from wanted
            ), existing as (
                select input_id,lookup,root from edges where scope=%1$L and root=any(%2$L::text[])
            ), removed as (
                delete from edges d using (select * from existing except select * from desired) stale
                where d.scope=%1$L and (d.input_id,d.lookup,d.root)=(stale.input_id,stale.lookup,stale.root)
            )
            insert into edges select %1$L,added.* from (select * from desired except select * from existing) added
        $stmt$, (select scope from wanted limit 1), array(select distinct root from wanted)));
    else
        perform pg_temp.measure(i,label,op,$stmt$
            insert into owners
            select scope,root,array_agg(pg_temp.token(input_id,lookup) order by input_id,lookup)
            from wanted group by scope,root
            on conflict (scope,root) do update set keys=excluded.keys
            where owners.keys is distinct from excluded.keys
        $stmt$);
    end if;
end $$;

do $$
declare layouts text[]; i int; label text; query text; probe record; scope_id uuid; cursor_id text;
begin
    select scope into strict scope_id from (select distinct scope from seed) s;
    for i in 0..6 loop
        layouts := case when i%2=1 then array['edges','owners'] else array['owners','edges'] end;
        truncate edges,owners;
        foreach label in array layouts loop
            for p in 0..25 loop
                query := case when label='edges' then
                    'insert into edges select scope,input_id,lookup,root from seed where page=' || p
                else
                    'insert into owners select scope,root,array_agg(pg_temp.token(input_id,lookup) order by input_id,lookup)
                     from seed where page=' || p || ' group by scope,root'
                end;
                perform pg_temp.measure(i,label,'insert',query);
            end loop;
            execute 'analyze ' || label;
            for probe in select * from probes order by n loop
                -- Use identical cursors from the source, including the final empty call.
                for cursor_id in select '' union all
                    select root from (select root,row_number() over(order by root) as pos from seed
                        where input_id=probe.input_id and lookup=probe.lookup) s
                    where pos%20=0 or pos=probe.n loop
                    query := format('select root from %I where scope=%L and root>%L and ',label,scope_id,cursor_id)
                        || case when label='edges' then format('input_id=%L and lookup=%L',probe.input_id,probe.lookup)
                           else format('keys @> array[%L]',pg_temp.token(probe.input_id,probe.lookup)) end
                        || ' order by root limit 20';
                    perform pg_temp.measure(i,label,case when probe.n=512 then 'all' else probe.lookup end,query);
                end loop;
            end loop;
        end loop;
        insert into checks select 'all-keys-'||i, not exists(
            (select * from edges except all select scope,input_id,lookup,root from seed)
            union all (select scope,input_id,lookup,root from seed except all select * from edges)
        ) and not exists(
            (select scope,root,unnest(keys) from owners except all
                select scope,root,pg_temp.token(input_id,lookup) from seed)
            union all (select scope,root,pg_temp.token(input_id,lookup) from seed except all
                select scope,root,unnest(keys) from owners));
        -- Both layouts must retain every unrelated key, remove the old
        -- mapping and admit the new one. Restore the source before repeating.
        foreach label in array layouts loop
            perform pg_temp.reconcile(i,label,'unchanged');
        end loop;
        update wanted set lookup='relocated' where lookup='single';
        foreach label in array layouts loop
            perform pg_temp.reconcile(i,label,'changed');
        end loop;
        insert into checks
        with expected as (
            select scope,input_id,case when lookup='single' then 'relocated' else lookup end as lookup,root
            from seed
        ), packed as (
            select scope,root,pg_temp.token(input_id,lookup) from expected
        )
        select 'changed-'||i,
            not exists((select * from edges except all select * from expected)
                union all (select * from expected except all select * from edges))
            and not exists((select scope,root,unnest(keys) from owners except all select * from packed)
                union all (select * from packed except all select scope,root,unnest(keys) from owners))
            and (select count(*) from edges where lookup='relocated')=1;
        update wanted set lookup='single' where lookup='relocated';
        perform pg_temp.reconcile(i,'edges','restore');
        perform pg_temp.reconcile(i,'owners','restore');
    end loop;
end $$;

-- Check reverse containment independently of the array construction and timed queries.
insert into checks select 'reverse', bool_and(
    array(select root from owners o where o.scope=k.scope and
          o.keys @> array[pg_temp.token(k.input_id,k.lookup)] order by root)=k.roots)
from (select scope,input_id,lookup,array_agg(root order by root) roots
      from seed group by scope,input_id,lookup) k;
insert into checks select 'distinct-pairs',
    pg_temp.token('a:', 'b') <> pg_temp.token('a', ':b');
savepoint before_delete;
delete from cohesive_root_documents where root='0001';
select
    not exists(select from edges where root='0001') and
    not exists(select from owners where root='0001') and
    (select count(*) from owners)=511 as cascaded \gset
rollback to before_delete;
insert into checks values('cascade', :'cascaded'::boolean);
insert into checks select 'rollback', (select count(*) from edges)=5696 and (select count(*) from owners)=512
    and exists(select from cohesive_root_documents where root='0001');
do $$
begin
    begin
        insert into owners select scope,'missing',keys from owners limit 1;
        insert into checks values('orphan',false);
    exception when foreign_key_violation then
        insert into checks values('orphan',true);
    end;
end $$;
select json_build_object('checks',(select json_object_agg(name,passed order by name) from checks),
    'runs',(select json_agg(t order by round,layout,operation) from
        (select round,layout,operation,count(*) as calls,round(sum(execution_ms)::numeric,3) as ms,
         round(sum(planning_ms)::numeric,3) as plan_ms,sum(fk_calls) as fk_calls,
         round(sum(fk_ms)::numeric,3) as fk_ms from metrics where round>0 and operation<>'restore'
         group by round,layout,operation) t));
rollback;
