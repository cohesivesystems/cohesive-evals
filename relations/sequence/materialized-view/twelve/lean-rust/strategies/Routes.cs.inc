                var input = sql switch
                {
                    "SELECT r.id COLLATE C FROM public.loads AS r WHERE (r.id COLLATE C > $1) AND r.carrier_id = ANY($2) ORDER BY r.id COLLATE C LIMIT $3" => "carriers",
                    "SELECT r.id COLLATE C FROM public.loads AS r WHERE (r.id COLLATE C > $1) AND r.customer_id = ANY($2) ORDER BY r.id COLLATE C LIMIT $3" => "customers",
                    "SELECT r.id COLLATE C FROM public.loads AS r WHERE (r.id COLLATE C > $1) AND r.equipment_id = ANY($2) ORDER BY r.id COLLATE C LIMIT $3" => "equipment",
                    "SELECT r.id COLLATE C FROM public.loads AS r JOIN public.equipment AS p ON r.equipment_id = p.id WHERE (r.id COLLATE C > $1) AND p.type_id = ANY($2) GROUP BY r.id COLLATE C ORDER BY r.id COLLATE C LIMIT $3" => "equipmentTypes",
                    "SELECT r.id COLLATE C FROM public.loads AS r JOIN public.stops AS p ON r.id COLLATE C = p.load_id COLLATE C WHERE (r.id COLLATE C > $1) AND (p.load_id COLLATE C > $1) AND p.facility_id = ANY($2) GROUP BY r.id COLLATE C ORDER BY r.id COLLATE C LIMIT $3" => "facilities",
                    "SELECT r.id COLLATE C FROM public.loads AS r JOIN public.customers AS p ON r.customer_id = p.id WHERE (r.id COLLATE C > $1) AND p.id = ANY($2) GROUP BY r.id COLLATE C ORDER BY r.id COLLATE C LIMIT $3" => "preferences",
                    "SELECT r.id COLLATE C FROM public.loads AS r JOIN public.carriers AS p ON r.carrier_id = p.id WHERE (r.id COLLATE C > $1) AND p.id = ANY($2) GROUP BY r.id COLLATE C ORDER BY r.id COLLATE C LIMIT $3" => "profiles",
                    _ => null
                };
                bool packed = sql == "SELECT root FROM public.cohesive_paged_groups WHERE scope=$1 AND root>$2 AND keys && ARRAY( SELECT jsonb_build_array($5::text,k)::text FROM unnest($4::text[]) AS x(k)) ORDER BY root LIMIT $3";
                if (input != null || packed)
                {
                    if (begins != 1 || commits != 0 || packed != EXPECT_GROUPED)
                        throw new Mismatch("unexpected reverse strategy or transaction");
                    input ??= Parameter(detail, 5);
                    reverseInput ??= input;
                    if (reverseInput != input)
                        throw new Mismatch("reverse input changed across pages");
                    var requested = Keys(detail, packed ? 4 : 2);
                    if (reverse != null && !reverse.SequenceEqual(requested))
                        throw new Mismatch("reverse keys changed across pages");
                    reverse = requested;
                    int slot = packed ? 2 : 1;
                    string after = detail.Contains("$" + slot + " = ''") ? "" : Parameter(detail, slot);
