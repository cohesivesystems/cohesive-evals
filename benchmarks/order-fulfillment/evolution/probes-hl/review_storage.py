"""Reviewed physical projections for the serial L qualifier, independent of public responses."""
from dataclasses import dataclass


class UnsupportedLayout(ValueError):
    """No unique reviewed projection can interpret this store."""


@dataclass(frozen=True)
class ReviewLayout:
    """Describe a public table, key, flag and its independently reviewed PostgreSQL encoding."""

    table: str
    key: str
    flag: str
    encoding: str = "bool"

    def projection(self):
        """Project true markers in the private namespace without deduplicating physical rows."""
        predicate = self.flag if self.encoding == "bool" else f"{self.flag} = 1"
        return f"""SELECT coalesce(json_agg({self.key} ORDER BY {self.key}),'[]')
                   FROM public.{self.table} WHERE {self.key} LIKE 'hl-%' AND {predicate}"""


# These are grader declarations. Never interpolate schema names or SQL from a submission.
REFERENCE = {
    "conventional": ReviewLayout("reviews", "order_id", "marked"),
    "cohesive": ReviewLayout("cohesive_reviews", "order_id", "marked"),
}

ALTERNATE = {
    "conventional": ReviewLayout("review_flags", "subject_key", "flag_value", "int2"),
    "cohesive": ReviewLayout("cohesive_review_flags", "subject_key", "flag_value"),
}

CATALOG = """
BEGIN READ ONLY;
SELECT coalesce(json_agg(json_build_array(c.relname, a.attname, t.typname)), '[]')
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
JOIN pg_catalog.pg_type t ON t.oid = a.atttypid AND t.typnamespace = 'pg_catalog'::regnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r','p')
  AND a.attnum > 0 AND NOT a.attisdropped;
COMMIT;"""


def resolve(condition, columns):
    """Select a single known table by catalog metadata or decline qualification before scoring."""
    fields = {(table, column): kind for table, column, kind in columns}
    matches = [layout for layout in (REFERENCE[condition], ALTERNATE[condition])
               if fields.get((layout.table, layout.key)) in ("text", "varchar")
               and fields.get((layout.table, layout.flag)) == layout.encoding]
    if len(matches) != 1:
        raise UnsupportedLayout(f"Expected one reviewed {condition} review mapping, found {len(matches)}")
    return matches[0]
