                if (sql.StartsWith("DECLARE ") || sql.StartsWith("FETCH "))
                {
                    if (begins != 1 || commits != 0)
                        throw new Mismatch("cursor outside the delivery");
                    if (sql == "DECLARE cohesive_owners NO SCROLL CURSOR FOR SELECT root FROM public.cohesive_paged_groups WHERE scope=$1 AND keys && ARRAY( SELECT jsonb_build_array($3::text,k)::text FROM unnest($2::text[]) AS x(k)) ORDER BY root")
                    {
                        if (reverse != null || probe.Roots.Count != 0)
                            throw new Mismatch("repeated owner discovery");
                        reverseInput = Parameter(detail, 3);
                        reverse = Keys(detail, 2);
                        continue;
                    }
                    var fetch = Regex.Match(sql, @"^FETCH FORWARD ([1-9][0-9]*) FROM cohesive_owners$");
                    if (!fetch.Success || reverse == null || probe.ReverseLimits.Count != probe.Roots.Count ||
                        (probe.Roots.Count > 0 && !written))
                        throw new Mismatch("unexpected owner fetch");
                    probe.ReverseLimits.Add(int.Parse(fetch.Groups[1].Value));
                    continue;
                }
                if (sql.StartsWith("SELECT root FROM public.cohesive_paged_groups"))
                    throw new Mismatch("repeated grouped seek");
                if (sql.StartsWith("WITH refreshed AS ("))
                {
                    if (!sql.StartsWith("WITH refreshed AS (INSERT INTO public.cohesive_paged_documents(scope,root,body) SELECT $1,root,body FROM unnest($2::text[],$7::jsonb[]) AS docs(root,body)") ||
                        !sql.Contains("INSERT INTO public.cohesive_paged_groups AS g(scope,root,keys)") ||
                        begins != 1 || commits != 0 || !scanning || written ||
                        !Keys(detail, 2).SequenceEqual(probe.Stops.Last()))
                        throw new Mismatch("wrong grouped write");
                    written = true;
                    continue;
                }
