    // Independent coverage of the six other delivery types. Reuse the
    // scorer's exact root-read, committed-write and cold-read checks.
    if (args[3] == "supplement")
    {
        await Sql("delete from carriers where id='x'");
        foreach (var id in shared) expected[id] = expected[id] with { CarrierName = null, Profile = null };
        await Change(new Carrier("x", "Rail"), null, shared);
        // The profile still exists but no longer has an owner.
        await profiles.ReplaceOneAsync(p => p.Id == "x", new Profile("x", "Verified"));
        await Change(new Profile("x", "Trusted"), new Profile("x", "Verified"));
        await Sql("insert into carriers values('x','Express')");
        foreach (var id in shared) expected[id] = expected[id] with { CarrierName = "Express", Profile = "Verified" };
        await Change<Carrier>(null, new("x", "Express"), shared);

        await Sql("delete from customers where id='x'");
        foreach (var id in shared) expected[id] = expected[id] with { CustomerName = null, Preferences = null };
        await Change(new Customer("x", "Retail"), null, shared);
        await Sql("update equipment set type_id='y' where id='unit'");
        foreach (var id in shared) expected[id] = expected[id] with { EquipmentType = "Van" };
        await Change(new Equipment("unit", "x"), new Equipment("unit", "y"), shared);
        await Sql("update equipment_types set name='Unused' where id='x'");
        await Change(new EquipmentType("x", "Box"), new EquipmentType("x", "Unused"));

        await Sql("update stops set load_id='Z' where id='a'");
        expected["A"] = expected["A"] with { Stops = expected["A"].Stops.Skip(1).ToArray() };
        expected["Z"] = expected["Z"] with { Stops = [new("a", 1, null)] };
        await Change(new Stop("a", "A", 1, "late"), new Stop("a", "Z", 1, "late"), "A", "Z");

        await Sql("delete from tracking_events where id='1'");
        expected["A"] = expected["A"] with { Events = [new("2", "late")] };
        await Change(new TrackingEvent("1", "A", "early"), null, "A");
        await Sql("insert into dispatch_notes values('3','Z','independent')");
        expected["Z"] = expected["Z"] with { Notes = [new("3", "independent")] };
        await Change<DispatchNote>(null, new("3", "Z", "independent"), "Z");

        Console.WriteLine(JsonSerializer.Serialize(new { deliveries = 9 }));
        return;
    }
