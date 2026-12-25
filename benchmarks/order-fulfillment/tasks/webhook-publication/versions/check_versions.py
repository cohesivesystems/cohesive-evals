"""Challenge W7 with validly signed payloads that violate projection or redelivery rules."""

import argparse
from functools import partial
from pathlib import Path

from qualify_versions import qualify, t
from check_redelivery import check


def controls(parents, references, output):
    """Reproject a past shipment, ignore cancellation versions and alter only signed whitespace."""
    verify = partial(check, parents, references, output, grader=qualify)
    project = Path(t.PROJECT)
    return [
        verify("conventional", "reproject-history", project / "ShipmentCustomer.cs",
               "body = reader.GetFieldValue<byte[]>(1);",
               """body = reader.GetFieldValue<byte[]>(1);
            if (topic == "shipment" && target.PayloadVersion == 2)
            {
                using var old = System.Text.Json.JsonDocument.Parse(body);
                var data = old.RootElement;
                var fact = new ShipmentNotice(data.GetProperty("orderId").GetString()!,
                    data.GetProperty("quantity").GetInt32(), data.GetProperty("remaining").GetInt32(), topic);
                body = System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(target.Shipment(id, fact),
                    System.Text.Json.JsonSerializerOptions.Web);
            }""", "replay/bytes"),
        verify("cohesive", "legacy-cancellation", project / "Program.cs",
               "subscriber.Cancellation(eventId, fact.OrderId)",
               'new { eventId, fact.OrderId, status = "Cancelled" }', "schema/v2"),
        verify("alchemy", "reencode-history", Path("src/order.ts"),
               "original.body, true, req.signal", 'original.body + " ", true, req.signal', "replay/bytes"),
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parents", type=Path)
    parser.add_argument("references", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = controls(args.parents.resolve(), args.references.resolve(), args.output.resolve())
    t.record(args.output / "controls.json", result)
    print(result)
