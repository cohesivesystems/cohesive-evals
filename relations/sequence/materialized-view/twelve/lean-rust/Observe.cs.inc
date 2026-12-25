            else if (Regex.Match(sql, @"FROM public\.(equipment|equipment_types|customers|shipments|tracking_events|dispatch_notes) ") is { Success: true } read)
            {
                bool child = read.Groups[1].Value is "shipments" or "tracking_events" or "dispatch_notes";
                string field = child ? "load_id" : "id";
                if (!sql.EndsWith($"AS t WHERE t.{field} COLLATE C = ANY($1) LIMIT $2"))
                    throw new NotSupportedException(sql);
                var keys = Keys(detail, 1);
                if (!scanning || written || commits != 0 || Parameter(detail, 2) != "101" ||
                    keys.Length != keys.Distinct().Count() || (child && !keys.SequenceEqual(probe.Stops.Last())))
                    throw new Mismatch("unexpected wide source batch");
                probe.Record(read.Groups[1].Value, keys);
            }
