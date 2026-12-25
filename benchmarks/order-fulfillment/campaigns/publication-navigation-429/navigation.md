## Warehouse publication

Start in `src/Fulfillment.Application`. Bash and rg are available. To read the write path and publication binding with startup, run

```sh
(cd src/Fulfillment.Application && cat Quantities.cs Publication.cs Program.cs)
```

- Quantities.cs handles v2 line and stock reads and writes.
- Publication.cs connects the query, change capture, search target and publication routes.
- PickList.cs defines eligibility, joins and mapped source rows.
- Program.cs registers the database, hosted worker and HTTP handlers.
- CONTRACT.md describes the original order API. The current task defines the warehouse extension.
