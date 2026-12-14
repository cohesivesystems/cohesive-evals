Shipment[] shipments = [new("c"), new("b"), new("a")];
Stop[] stops = [new("a","a",8), new("z","a",-1), new("b","b",2), new("x","a",-1)];
var page = await Solution.Manifests(shipments, stops);
Check("roots", page.Select(s => s.Id).SequenceEqual(["a","b","c"]));
Check("order", page[0].Visits.SequenceEqual([new Visit("x",-1), new Visit("z",-1), new Visit("a",8)]));
Check("ownership", page[1].Visits.SequenceEqual([new Visit("b",2)]) && page[2].Visits.Count == 0);
var moved = await Solution.Manifests(shipments, [stops[0], stops[1] with { ShipmentId = "b" }, stops[2], stops[3]]);
Check("move", moved[0].Visits.Select(s => s.Id).SequenceEqual(["x","a"]) &&
              moved[1].Visits.Select(s => s.Id).SequenceEqual(["z","b"]));
