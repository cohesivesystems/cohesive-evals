-- Recover the actual lateral query from the final verified 2,047-owner change.
-- pg_stat_statements replaces the grouped token's ':' literal with $6.
select replace(query, '$6', ''':''') as sdk from pg_stat_statements
where dbid = (select oid from pg_database where datname=current_database())
  and calls=104 and rows=2047 and query like 'select distinct d.root%'
  and query like '%cohesive_root_dependencies%' \gset

create function pg_temp.pages(statement text, input_name text, facility text)
returns setof jsonb language plpgsql as $$
declare
    generation uuid;
    after_root text := '';
    ids text[];
    plan jsonb;
begin
    select distinct scope into strict generation from cohesive_root_dependencies;
    loop
        -- Dynamic EXECUTE plans with the supplied values like the unnamed SDK command.
        execute 'explain (analyze, buffers, timing off, format json) ' || statement
            into plan using generation, after_root, 20, array[facility], input_name;
        execute 'select array(select root from (' || statement || ') page)'
            into ids using generation, after_root, 20, array[facility], input_name;
        return next jsonb_build_object('cursor', after_root, 'roots', ids, 'plan', plan->0);
        exit when cardinality(ids) = 0;
        if ids[cardinality(ids)] collate "C" <= after_root then
            raise exception 'Reverse cursor did not advance';
        end if;
        after_root := ids[cardinality(ids)];
    end loop;
end $$;

-- The alternative is valid only for one key. No schema, index or planner settings change.
with variants(label, statement) as (
    values ('sdk', :'sdk')
\if :grouped
    , ('direct', $query$select root from public.cohesive_root_dependencies
        where scope=$1 and root > $2
          and keys @> array[length($5)::text || ':' || $5 || $4[1]]
        order by root limit $3$query$)
\endif
)
select jsonb_build_object('variant', label, 'query', statement, 'key', facility,
    'pages', (select jsonb_agg(page order by n)
              from pg_temp.pages(statement, :'input', facility) with ordinality p(page,n)))
from variants cross join unnest(array['single','group','other']) f(facility);
