"""Qualify the two opt-in capabilities on the same isolated #386 database as the author."""
from author_database import CONNECTION

ENV = ["-e", "COHESIVE_PUBLICATION_EXPLAIN=1", "-e", f"COHESIVE_PERFORMANCE_CONNECTION={CONNECTION}"]


async def costs(compare):
    """Check scan estimates before any evaluator writes, with no application worker running."""
    stats = await compare(6, "performance", relation="picking_stock")
    plan = await compare(7, "performance", relation="public.picking_stock", column="location")
    if not plan["genericPlan"] or stats["genericPlan"] is not None:
        raise ValueError("Expected an optional generic plan")
    if not 0 < len(plan["genericPlan"]) <= 16 or not 0 < len(plan["indexes"]) <= 16:
        raise ValueError("Plan or index inventory outside the advertised limits")
    for field in ("sequentialScans", "sequentialRowsRead", "indexEntriesRead", "indexes"):
        if stats[field] != plan[field]:
            raise ValueError(f"Unexpected table activity during planning for {field}")
    return plan


async def routes(compare, columns):
    """Check known keys from the frozen warehouse restore against direct and indirect capture."""
    line = (await compare(8, "publication", source="picking_line", key="H0000"))["explanation"]
    stock = (await compare(9, "publication", source="public.picking_stock", key="A"))["explanation"]
    if columns['"public"."picking_line"'] != "order_id" or columns['"public"."picking_stock"'] != "location":
        raise ValueError("Wrong capture columns")
    if (line["page"], line["route"], line["pendingChange"], line["pagePending"]) != ("H", "Mutable", True, False):
        raise ValueError("Unexpected order routing")
    if (stock["page"], stock["route"], stock["pagePending"]) != ("A", "Direct", True):
        raise ValueError("Unexpected stock routing")
    return dict(line=line, stock=stock)
