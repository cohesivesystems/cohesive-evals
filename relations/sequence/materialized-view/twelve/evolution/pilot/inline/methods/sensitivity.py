"""Supplement the pilot observer for the inline projection rerun."""
from diagnostic import observe_reverse_arrays


def extended(work):
    """Normalize equivalent joined alias reads to the exact pair assertion."""
    observe_reverse_arrays(work)
    probe = work/'Probe.cs'
    text = probe.read_text()
    marker = '            // Normalize JSON records'
    if text.count(marker) != 1:
        raise ValueError("Unexpected alias observer")
    alias = '''
            // A bounded existence check over at most the two changed alias images.
            if (text.StartsWith("select p.customer_id,p.facility_id from unnest($1::text[], $2::text[]) p(customer_id,facility_id) ") &&
                text.Contains("where exists ( select 1 from stops s join loads l on l.id=s.load_id ") &&
                text.EndsWith("where l.customer_id=p.customer_id and s.facility_id=p.facility_id and not s.cancelled ) limit 101") &&
                values is [string[] customers, string[] facilities] &&
                customers.Length == facilities.Length && customers.Length <= 2)
            {
                Queries.Add((text, values));
                return;
            }
            if (text.StartsWith("select root from (select distinct s.load_id as root from stops s join loads l on l.id=s.load_id ") &&
                text.Contains("join customers c on c.id=l.customer_id ") && text.Contains("on (c.id,s.facility_id)=(p.c,p.f)"))
            {
                if (values is [string[] a, string[] b, string, int page] && a.Length==b.Length &&
                    text.Contains("join unnest($1::text[], $2::text[])") &&
                    text.EndsWith("owners where root>$3 order by root limit $4"))
                {
                    ReverseLimits.Add(page);
                    return;
                }
                if (values is [string[] x, string, int boundRows, string[] y] && x.Length==y.Length &&
                    text.Contains("join unnest($1::text[], $4::text[])") &&
                    text.EndsWith("owners where root collate c>$2 order by root collate c limit $3"))
                {
                    ReverseLimits.Add(boundRows);
                    return;
                }
            }
            if (text.Contains("join facility_aliases ") &&
                text.Contains("a.customer_id=pair.customerid and a.facility_id=pair.facilityid") &&
                text.Contains("from jsonb_to_recordset($1::jsonb) as pair(customerid text, facilityid text)") &&
                values is [string joined])
            {
                using var parsed = System.Text.Json.JsonDocument.Parse(joined);
                var entries = parsed.RootElement.EnumerateArray().ToArray();
                values = [entries.Select(p => p.GetProperty("CustomerId").GetString()).ToArray(),
                          entries.Select(p => p.GetProperty("FacilityId").GetString()).ToArray()];
                text = text.Replace("join facility_aliases ", "from facility_aliases ");
            }
            if (text.Contains("from unnest($1::text[],$2::text[]) as pair(customer_id,facility_id)") &&
                text.Contains("join facility_aliases a on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id"))
                text = text.Replace("join facility_aliases ", "from facility_aliases ");
'''
    probe.write_text(text.replace(marker,alias+marker))
