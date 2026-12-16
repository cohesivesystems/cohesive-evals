    const { rows } = await this.sql.query<Load>(`
      select l.id,l.reference,c.name as carrier from loads l
      left join carriers c on c.id=l.carrier_id
      where l.id=any($1)`, [ids]);
    const owners = rows.map(l => l.id);
    const stops = owners.length ? bounded((await this.sql.query<Stop>(
      "select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id limit 101",
      [owners])).rows) : [];
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.get(s.facility_id) ?? null }));
    const docs = rows.map(l => this.project({
      Id: l.id, Reference: l.reference, CarrierName: l.carrier
    }, { Stops: visits(l.id) }));
