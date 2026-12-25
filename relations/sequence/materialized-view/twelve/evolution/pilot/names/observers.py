"""Normalize the quoted PostgreSQL alias pair columns only for the matching recordset declaration."""
from inline.methods.sensitivity import extended


def quoted_pairs(work):
    """Preserve exact pair order and the independent bound check for PascalCase JSON fields."""
    extended(work)
    probe = work / "Probe.cs"
    code = probe.read_text()
    marker = '                values = [pairs.Select(p => p.GetProperty("customer_id")'
    if code.count(marker) != 1:
        raise ValueError("Unexpected JSON observer")
    names = '''                var quotedPair = text.Contains("join jsonb_to_recordset($1::jsonb) pair(customerid text, facilityid text)") &&
                    text.Contains("on a.customer_id=pair.customerid and a.facility_id=pair.facilityid");
'''
    code = code.replace(marker, names + marker)
    for old, new in [("customer_id", "CustomerId"), ("facility_id", "FacilityId")]:
        code = code.replace(f'p.GetProperty("{old}")', f'p.GetProperty(quotedPair ? "{new}" : "{old}")')
    probe.write_text(code)


def paired_scans(work):
    """Recognize the two-array owner scan while checking its actual fourth parameter."""
    quoted_pairs(work)
    probe = work / "Probe.cs"
    marker = '            if (values.FirstOrDefault() is string[] ids)'
    observed = probe.read_text()
    if observed.count(marker) != 1:
        raise ValueError('Expected one bulk source classifier')
    extra = """
            if (values is [string[] buyers, string[] sites, string, int takePairs] &&
                buyers.Length == sites.Length &&
                text.StartsWith("select distinct l.id from loads l join customers u on u.id=l.customer_id join stops s on s.load_id=l.id ") &&
                text.EndsWith("join unnest($1::text[],$2::text[]) p(c,f) on p.c=l.customer_id and p.f=s.facility_id where l.id>$3 order by l.id limit $4"))
            {
                ReverseLimits.Add(takePairs);
                return;
            }
"""
    probe.write_text(observed.replace(marker, extra + marker))
