-- Dynamic execution replans each page. Time the page query and array capture only.
create temp table result(value jsonb);
do $$
declare
    expected text[];
    seen text[] := '{}';
    page text[];
    cursor_id text := '';
    started timestamptz;
    elapsed interval := interval '0';
    calls int := 0;
begin
    select array_agg(id order by id) into expected from loads
    where exists (select from stops where facility_id='o0' and load_id=loads.id);
    loop
        started := clock_timestamp();
        execute 'select array(QUERY_TEXT)' into page using cursor_id, LOOKUP_VALUE, 50;
        elapsed := elapsed + (clock_timestamp() - started);
        calls := calls + 1;
        exit when cardinality(page)=0;
        if cardinality(page)>50 or calls>91 then raise exception 'invalid paging'; end if;
        seen := seen || page;
        cursor_id := page[cardinality(page)];
    end loop;
    insert into result values(jsonb_build_object('matched',seen=expected,'calls',calls,
        'roots',cardinality(seen),'ms',extract(epoch from elapsed)*1000));
end $$;
select value from result;
