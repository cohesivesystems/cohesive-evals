"""Anchored positive alternatives and single-site application defects for matched H/L qualification."""


import harness


def regressions(profile, condition):
    """Replay established B and E defects at their new interaction witnesses."""
    review = profile.endswith("L")
    baseline = harness.load("hl_baseline_faults", harness.CASE / "qualification/run.py")
    key = "duplicate-reservation"
    yield (key, *baseline.mutations(condition)[key][:3], "L-05" if review else "H-04", "fulfillment preservation")
    if profile.startswith("G3"):
        for generation, name, code, label in (
            ("e1", "missing-limit", "L-04" if review else "H-03", "QuantityLimitExceeded"),
            ("e2", "direct-submit-code", "L-04" if review else "H-07", "submit"),
            ("e3", "missing-quarantine", "L-04" if review else "H-03", "InventoryQuarantined"),
        ):
            cases = harness.profile(generation)["mutations"].mutations(condition)
            yield (generation + "-" + name, *cases[name][:3], code, label)


def mutations(profile, condition):
    """Yield a unique anchor, replacement and required obligation/assertion for each fault."""
    native = condition == "cohesive"
    aged = profile.startswith("G3")
    review = profile.endswith("L")
    api = "FulfillmentBackend.cs"
    domain = "FulfillmentDomain.cs"
    yield ("lost-replay", "OperationQueue.cs", "Results.Json(previous.Admission, statusCode: 202)",
           'Results.Conflict(new ErrorResponse("LostReplay"))', "L-06" if review else "H-05", "retained admission")
    if review:
        yield ("lost-pending", "OperationQueue.cs", "previous.Request == request ?",
               "previous.Request == request && previous.Result is not null ?",
               "L-06", "pending duplicate")
        yield ("clear-marks", "Program.cs", "backend.SetReview(id, false)", "backend.SetReview(id, true)",
               "L-01", "clear-review")
        details = "r.AvailableStock)).ToArray(), await Marked(id)" if native else "ReviewMarked = await store.Marked(id)"
        yield ("details-forget", api, details, "r.AvailableStock)).ToArray(), false" if native else "ReviewMarked = false",
               "L-02", "details")
        yield ("lost-write", api if native else "OrderStore.cs", 'new OrderReview(id, "local", marked)' if native else "command.Parameters.AddWithValue(marked);",
               'new OrderReview(id, "local", !marked)' if native else "command.Parameters.AddWithValue(!marked);",
               "L-03", "command preservation")
        yield ("review-blocks", api, "        var result = await hosted.Runtime.ExecuteProcessAsync" if native
               else "        var order = await store.Order(request.OrderId);",
               ('        if (await Marked(request.OrderId)) return new("Rejected", "OrderRejected");\n'
                '        var result = await hosted.Runtime.ExecuteProcessAsync' if native else
                '        if (await store.Marked(request.OrderId)) return Reject("OrderRejected");\n'
                '        var order = await store.Order(request.OrderId);'),
               "L-04", "InventoryMissing")
        if native:
            yield ("lost-on-success", api, "        return ProcessCompletion.Read(",
                   '        if (ProcessCompletion.Read(result.Outcome?.Decision.State.Terminal).Outcome == "ReservedAndSubmitted") await SetReview(request.OrderId, false);\n        return ProcessCompletion.Read(',
                   "L-05", "fulfillment preservation")
        else:
            yield ("lost-on-success", api, "            await store.CreateReservation(",
                   "            await store.SetReview(request.OrderId, false);\n            await store.CreateReservation(",
                   "L-05", "fulfillment preservation")
        return
    if native:
        yield ("hold-first", domain, "        var stock = await process.PointRead(",
               "        if (original.Entity.Status == OrderStatus.OnHold)\n"
               "            return new FulfillmentResult(FulfillmentStatus.Rejected, FulfillmentOutcome.OrderOnHold);\n"
               "        var stock = await process.PointRead(", "H-03", "InventoryMissing")
        yield ("terminal-reopened", domain, "order.Status == OrderStatus.OnHold || order.Status == OrderStatus.Draft",
               "order.Status == OrderStatus.OnHold || order.Status == OrderStatus.Draft || order.Status == OrderStatus.Submitted", "H-01", "release-hold")
        direct = '"OrderOnHold"' if aged else 'code["orders.submit.".Length..]'
        yield ("direct-generic", api, direct, '"OrderNotDraft"', "H-02", "submit")
        yield ("process-generic", domain, "FulfillmentOutcome.OrderOnHold)", "FulfillmentOutcome.OrderRejected)",
               "H-03", "OrderOnHold")
        yield ("leaked-stock", domain,
               "await process.Transition(domain.InventoryTransitions.Release, input.Sku, new StockQuantity(input.Quantity));",
               "", "H-04", "fulfillment preservation")
    else:
        yield ("hold-first", api, "        var existing = await store.Reservation(",
               '        if (order.Status == OrderStatus.OnHold) return Reject("OrderOnHold");\n'
               '        var existing = await store.Reservation(', "H-03", "InventoryMissing")
        yield ("terminal-reopened", "OrderStore.cs", " AND status IN ('Draft','OnHold')", "",
               "H-01", "hold")
        yield ("direct-generic", api, 'new ErrorResponse("OrderOnHold")', 'new ErrorResponse("OrderNotDraft")',
               "H-02", "submit")
        yield ("process-generic", "FulfillmentResults.cs" if aged else api,
               '=> "OrderOnHold"' if aged else '? "OrderOnHold"', '=> "OrderRejected"' if aged else '? "OrderRejected"',
               "H-03", "OrderOnHold")
        yield ("leaked-stock", api, 'await store.Stock(request.Sku, request.Quantity, true, operationId + "/release");',
               "", "H-04", "fulfillment preservation")
    yield ("hidden-hold", api, "new(order.Id, order.Status.ToString())",
           'new(order.Id, order.Status == OrderStatus.OnHold ? "Draft" : order.Status.ToString())',
           "H-06", "summary")


def early_rejection(profile, condition):
    """A correct sequential alternative checks hold after inventory rules but before debit."""
    if condition == "cohesive":
        # The legacy Process compiler cannot bind the compound guard across
        # two optional reads. Use its typed repositories on this sequential path.
        anchor = "        var result = await hosted.Runtime.ExecuteProcessAsync"
        settings = " && !stock.Quarantined && request.Quantity <= stock.MaxPerOrder" if profile == "G3H" else ""
        code = ('        if ((await GetOrder(request.OrderId))?.Status == "OnHold"\n'
                '            && await reservations.TryGetEntity(Context(), request.OrderId, new(partitionKey: "local")) is null\n'
                '            && await GetInventory(request.Sku) is { } stock && request.Quantity > 0\n'
                f'            && request.Quantity <= stock.Available{settings})\n'
                '            return new Completion("Rejected", "OrderOnHold");\n')
        return "FulfillmentBackend.cs", anchor, code + anchor
    anchor = '        if (await store.Inventory(request.Sku) is null) return Reject("InventoryMissing");'
    settings = " && !item.Quarantined && request.Quantity <= item.MaxPerOrder" if profile == "G3H" else ""
    code = ('        var item = await store.Inventory(request.Sku);\n'
            '        if (item is null) return Reject("InventoryMissing");\n'
            '        if (order.Status == OrderStatus.OnHold && request.Quantity > 0\n'
            f'            && request.Quantity <= item.Available{settings}) return Reject("OrderOnHold");')
    return "FulfillmentBackend.cs", anchor, code


def alternate_review(condition):
    """Provide anchored, positive L layout edits for either age without changing the wire model."""
    if condition == "cohesive":
        yield ("FulfillmentBackend.cs",
               '.Table("public", "cohesive_reviews").Identity(x => x.Id, "order_id")',
               '.Table("public", "cohesive_review_flags").Identity(x => x.Id, "subject_key")')
        yield ("FulfillmentBackend.cs",
               '.Column(x => x.Marked, "marked")', '.Column(x => x.Marked, "flag_value")')
        return
    if condition != "conventional":
        raise ValueError("Unknown review condition")
    # Encode both false and true, including seeded reviews, as constrained small integers.
    yield ("OrderStore.cs",
           'reviews(order_id text COLLATE "C" PRIMARY KEY REFERENCES orders(id), marked boolean NOT NULL)',
           'review_flags(subject_key text COLLATE "C" PRIMARY KEY REFERENCES orders(id), '
           'flag_value smallint NOT NULL CHECK(flag_value IN (0,1)))')
    yield ("OrderStore.cs", "SELECT marked FROM reviews WHERE order_id=$1",
           "SELECT flag_value=1 FROM review_flags WHERE subject_key=$1")
    yield ("OrderStore.cs", "INSERT INTO reviews(order_id, marked) SELECT id, $2 FROM orders WHERE id=$1",
           "INSERT INTO review_flags(subject_key, flag_value) SELECT id, CASE WHEN $2 THEN 1 ELSE 0 END "
           "FROM orders WHERE id=$1")
    yield ("OrderStore.cs", "ON CONFLICT(order_id) DO UPDATE SET marked=excluded.marked",
           "ON CONFLICT(subject_key) DO UPDATE SET flag_value=excluded.flag_value")
    yield ("Seeding.cs", "INSERT INTO reviews(order_id,marked) VALUES($1,$2)",
           "INSERT INTO review_flags(subject_key,flag_value) VALUES($1,CASE WHEN $2 THEN 1 ELSE 0 END)")
