# Import the backlog without delaying new orders

A partner found older orders missing from the warehouse. Import its backlog
once when configured. Operators must still see new orders and quantity edits
while the archive is slow, including edits to orders that also appear in the
archive. Keep the existing push and live feed behavior.

The optional `PartnerFeed__ArchivePath` is a relative path on the same partner
site. Start there without a cursor. Follow the same page format and encoding
rules as the [live feed](../partner-updates/task.md). The two cursor sequences
are unrelated. A nonempty archive page always advances. The first empty archive
page repeats its cursor and ends this import. Stop asking for archive pages and
keep the live feed running. The live feed can be idle before its first record,
in which case its cursor is null.

An archive page may take several seconds to arrive. A live update must be
visible before that page returns. Use partner revision to resolve overlaps,
even when the older copy arrives last. Keep one order, one reservation and
the original receipt. An older copy must leave the order, stock, reservation
and their history untouched. Import later archive records even after a stale
one. Preserve the existing attribution and access rules.

The partner supplies valid records. New orders start at revision 1. Available
stock covers the changes. This request covers one uninterrupted run.
