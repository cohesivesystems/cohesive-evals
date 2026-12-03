# Review reassigned warehouse work

[Issue #110](https://github.com/cohesivesystems/cohesive-evals/issues/110) · [Author packet](task.md) · [Independent grader](verify_moves.py)

Each participant starts with its own actual PostgreSQL archive and a native Elasticsearch snapshot containing its promoted alias, documents and versions. All three restored into fresh clusters. The evaluator compared the complete A, B and H documents and versions and read the pages through the cold application. The source manifests of the two native arms are identical.

The serial SQL writer moves line P020-0 from order P020 at A to P001 at B, reverses it and repeats the original move. Both orders cease to be complete tickets while the line is moved. The grader checks both full pages, the cutoff replacement at A, three stable distinct review items, and the unchanged version at H. It also exercises rollback, a same-parent rewrite, independent consumer outages, restarts and replay. The inherited app fails the review-list assertion with 404. Authoring limits carry forward unchanged.
