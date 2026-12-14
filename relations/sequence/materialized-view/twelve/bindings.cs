    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        view = PostgresRootedView.For<Load>(sql, "loads",
                new(Roots: size, SourceRows: 100, Dependencies: 1200))
            .Table<Carrier>("carriers")
            .Table<Customer>("customers")
            .Table<Equipment>("equipment")
            .Table<EquipmentType>("equipment_types")
            .Table<Stop>("stops")
            .Table<Shipment>("shipments")
            .Table<TrackingEvent>("tracking_events")
            .Table<DispatchNote>("dispatch_notes")
            .Bind(db.ById<Facility>("facilities"))
            .Bind(db.ById<Preferences>("preferences"))
            .Bind(db.ById<Profile>("profiles"))
            .Open(name, Plan, d => d.Id, operators);
    }
