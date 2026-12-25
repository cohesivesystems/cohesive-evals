-- Keep the independently verified generation intact. Replay into an empty
-- logged table with the same key, generation FK and write-monitor trigger.
create table replay_docs (like cohesive_root_source_documents including all);
alter table replay_docs add foreign key(scope) references cohesive_root_generations on delete cascade;
create trigger monitor after insert or update on replay_docs for each row execute function monitor();
create temp table pages as
with numbered as (
    select root, body, (row_number() over(order by root)-1)/50 as page
    from cohesive_root_source_documents
)
select page, jsonb_agg(body order by root)::text as flat,
       jsonb_agg(jsonb_build_object('root',root,'body',body) order by root)::text as wrapped
from numbered group by page;

create temp table results(position serial, arm text, pages int, roots int,
                          parse_ms float8, execution_ms float8, wal bigint);
create procedure pg_temp.replay(arm text) language plpgsql as $$
declare
    generation uuid;
    batch record;
    payload text;
    decoded jsonb;
    started timestamptz;
    statement text;
    plan jsonb;
    elapsed float8 := 0;
    parsing float8 := 0;
    bytes bigint := 0;
    batches int := 0;
    roots int;
    matches boolean;
begin
    select distinct scope into strict generation from cohesive_root_source_documents;
    truncate replay_docs, writes;
    statement := 'explain (analyze, wal, timing off, format json) insert into replay_docs ' ||
        case split_part(arm,'_',1)
        when 'record' then 'select $1, root, body from jsonb_to_recordset($2) d(root text, body jsonb)'
        when 'nested' then 'select $1, d->>''root'', d->''body'' from jsonb_array_elements($2) d'
        when 'flat' then 'select $1, d->>''Id'', d from jsonb_array_elements($2) d'
        end;
    if split_part(arm,'_',2) = 'upsert' then
        statement := statement || ' on conflict(scope,root) do update set body=excluded.body';
    end if;
    for batch in select * from pages order by page loop
        payload := case when arm like 'flat%' then batch.flat else batch.wrapped end;
        -- Cast once outside EXPLAIN so planning cannot fold part of the parse.
        started := clock_timestamp();
        decoded := payload::jsonb;
        parsing := parsing + extract(epoch from clock_timestamp()-started)*1000;
        execute statement into plan using generation, decoded;
        elapsed := elapsed + (plan#>>'{0,Execution Time}')::float8;
        bytes := bytes + (plan#>>'{0,Plan,WAL Bytes}')::bigint;
        batches := batches + 1;
    end loop;
    select count(*), bool_and(a.root is not null and b.root is not null and a.body is not distinct from b.body)
        into roots, matches from replay_docs a full join cohesive_root_source_documents b using(scope,root);
    if matches is not true or roots <> 100000 or batches <> 2000 or (select count(*) from writes) <> roots then
        raise exception 'Incomplete or incorrect document replay for %', arm;
    end if;
    insert into results(arm,pages,roots,parse_ms,execution_ms,wal)
        values(arm,batches,roots,parsing,elapsed,bytes);
end $$;
-- RUNS
select json_agg(r order by position) from results r;
