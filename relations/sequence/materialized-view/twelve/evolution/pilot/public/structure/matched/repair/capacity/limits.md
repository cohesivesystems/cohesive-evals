`SourceRows` limits matching physical rows per table. `ExecutionRows` bounds
each derived path and query execution. Two baskets referencing one store
consume one Store read row and two path rows. An optional miss consumes
one path row and no physical row.
