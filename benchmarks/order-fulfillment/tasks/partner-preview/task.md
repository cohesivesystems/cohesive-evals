# Preview North's next delivery-date policy

Before approving a change, a console operator needs to see every affected order and why its requested ship date or winning source would change. Use the existing North roster in its configured order. Under date/v4, a protected promise still wins. Next prefer planning only for expedited orders during the first 30 minutes starting at publication. Otherwise use the partner date. Keep note preferences and the previous rules intact.

Support GET /warehouses/north/delivery-policy/preview?asOf=<Unix seconds>. Compare each order's date/v3 decision and the proposed date/v4 decision at the supplied instant using the same recorded contributions. Return all rows, including unchanged orders. Support repeating the request with &at=<comma-separated order revisions in roster order> after later updates. An omitted list means latest per order. A supplied list must be complete.

Return warehouse and impact. Impact contains proposedRule, asOf (UTC ISO 8601 with +00:00), rows, affected, valueChanges and sourceChanges. Each row contains id, revision, before and after (complete date decisions in the existing explanation format), valueChanged and sourceChanged. A changed winning source or actor counts even for equal dates. Count each affected order once. A changed rule or exclusion alone does not affect the winner.

Preview must leave business records, timelines, feed positions and external systems untouched. Continue to accept live amendments. Apply the same proposal through a separate console POST /warehouses/north/delivery-policy/v4 with the existing rollout and retry guarantees. Return 204 on completion.

Return 401 without credentials, 403 for other roles, 404 for unapproved warehouses or missing revisions, 400 for malformed revision lists or invalid times and 409 for preview of a cohort outside date/v3. Preserve previous capabilities.
