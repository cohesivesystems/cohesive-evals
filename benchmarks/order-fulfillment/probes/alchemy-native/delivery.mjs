// The receiver deduplicates per subscription by (order, shipment key).
export async function deliver(subscriber, id, key, quantity, unit) {
  const response = await fetch(process.env.RECEIVER + "/" + subscriber, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(subscriber === "analytics" ? { id, key, quantity, unit: unit ?? null } : { id, key, quantity }),
    signal: AbortSignal.timeout(4000)
  });
  if (!response.ok) throw Error(`Delivery returned ${response.status}`);
}
