# Retained checks

The routing audit and both-scale cold-read/dependency-loss checks reproduced byte-identical evidence from #82 and #84. The independent 6,000-commit trace and 19 repository tests passed.

The older #79 physical-plan gate failed on the first EF 1M fixture. The real initial HTTP query returned 50 rows using 3,205 primary-key index loops and a sort of 100 rows. The gate expects a single priority-index scan. The other three trials passed. On a complete fresh rerun all four passed the ordered-page checks and the 50/58/50 priority scans. The original EF application binary and query were used in both runs. See the original and repeat auto_explain plans alongside this note.

Two further diagnostic fixtures held the source rows, EF binary and request parameters fixed while refreshing PostgreSQL statistics between requests. The priority index was selected for all 12 and 60 requests, respectively. The original plan difference remains unexplained. No grader thresholds, source data, query hints or planner settings were changed.
