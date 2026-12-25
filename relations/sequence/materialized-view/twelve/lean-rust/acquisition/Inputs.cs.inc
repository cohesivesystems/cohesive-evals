    // Validate tagged result slots and their real binds before handing each
    // logical read to the existing key, page and transaction assertions.
    static IEnumerable<(string Sql, string Detail)> Inputs(string sql, string detail)
    {
        if (!sql.StartsWith("SELECT 0, batch.payload FROM ("))
        {
            yield return (sql, detail);
            yield break;
        }
        string[] branches = sql.Split(" UNION ALL ");
        string[] tables = branches.Length == 1
            ? ["equipment_types"]
            : ["stops", "shipments", "tracking_events", "dispatch_notes", "carriers", "customers", "equipment"];
        if (branches.Length != tables.Length)
            throw new Mismatch("unexpected PostgreSQL provider batch size");

        for (int i = 0; i < tables.Length; i++)
        {
            int slot = 2 * i + 1;
            string field = tables.Length > 1 && i < 4 ? "load_id" : "id";
            string suffix = $"FROM public.{tables[i]} AS t WHERE t.{field} COLLATE C = ANY";
            if (!branches[i].StartsWith($"SELECT {i}, batch.payload FROM (SELECT jsonb_build_object(") ||
                !branches[i].EndsWith($" AS payload {suffix}(${slot}) LIMIT ${slot + 1}) AS batch"))
                throw new NotSupportedException(branches[i]);
            string keys = Parameter(detail, slot);
            string take = Parameter(detail, slot + 1);
            if (keys == "{}")
            {
                if (field == "load_id" || take != "0")
                    throw new Mismatch("unexpected empty acquisition or nonzero bound");
                continue;
            }
            yield return (suffix + "($1) LIMIT $2", $"$1 = '{keys}', $2 = '{take}'");
        }
    }
