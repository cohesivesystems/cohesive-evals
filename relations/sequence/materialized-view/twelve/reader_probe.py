"""Instrument compiled projection readers in the disposable high-fanout SDK only."""
import shutil

from retirement import HERE, substitute


def readers(relations):
    """Emit original, group-metered and field-metered delegates from identical branch expressions."""
    shutil.copy(HERE / "ReaderProbe.cs", relations)
    substitute(relations / "Authoring/CompiledPageReader.cs",
               ("internal ReadBranch Compile(Branch branch)", "internal ReadBranch[] Compile(Branch branch)"),
               ("var body = new List<Expression>();", """var body = new List<Expression>();
            var fields = new List<Expression>();"""),
               ("body.Add(Expression.IfThen(Expression.Not(call), Expression.Return(failure, Expression.Constant(false))));",
                """Expression Check(Expression expr) => Expression.IfThen(Expression.Not(expr),
                    Expression.Return(failure, Expression.Constant(false)));
                body.Add(Check(call));
                fields.Add(Check(Expression.Call(Expression.Constant(field), method + "Timed",
                    Type.EmptyTypes, bound[binding], argument, result)));"""),
               ("""body.Add(Expression.Label(failure, Expression.Constant(true)));
            return Expression.Lambda<ReadBranch>(Expression.Block(locals, body), source, targets, slots).Compile();""",
                """var stamp = Expression.Variable(typeof(long));
            var groups = new List<Expression>();
            void Measure(FanoutProbe.Part part, IEnumerable<Expression> items)
            {
                groups.Add(Expression.Assign(stamp, Expression.Call(typeof(FanoutProbe),
                    nameof(FanoutProbe.Start), Type.EmptyTypes)));
                groups.AddRange(items);
                groups.Add(Expression.Call(typeof(FanoutProbe), nameof(FanoutProbe.End),
                    Type.EmptyTypes, Expression.Constant(part), stamp));
            }
            Measure(FanoutProbe.Part.Empty, []);
            if (branch.Lookups.Count > 0)
                Measure(FanoutProbe.Part.Follow, body.Take(branch.Lookups.Count));
            Measure(FanoutProbe.Part.Copy, body.Skip(branch.Lookups.Count));
            ReadBranch Build(List<Expression> expressions, IEnumerable<ParameterExpression> variables)
            {
                expressions.Add(Expression.Label(failure, Expression.Constant(true)));
                return Expression.Lambda<ReadBranch>(Expression.Block(variables, expressions), source, targets, slots).Compile();
            }
            return [Build(body, locals), Build(groups, locals.Append(stamp)), Build(fields, locals)];"""),
               ("internal bool Copy(ObservationValue source", """internal bool CopyTimed(ObservationValue source, SlotCheck check, out ObservationValue value)
        {
            FanoutProbe.End(FanoutProbe.Part.Empty, FanoutProbe.Start());
            var start = FanoutProbe.Start();
            var read = source.TryReadSnapshot(layout, ordinal, name, out value);
            FanoutProbe.End(FanoutProbe.Part.Scalar, start);
            if (!read) return false;
            start = FanoutProbe.Start();
            var valid = check.Accepts(value);
            FanoutProbe.End(FanoutProbe.Part.Contract, start);
            return valid;
        }

        internal bool FollowTimed(ObservationValue source, ForwardIndex target, out ObservationValue value)
        {
            FanoutProbe.End(FanoutProbe.Part.Empty, FanoutProbe.Start());
            value = default;
            var start = FanoutProbe.Start();
            if (!source.TryReadSnapshot(layout, ordinal, name, out var field)) return false;
            var key = ReferenceKey(field);
            FanoutProbe.End(FanoutProbe.Part.Key, start);
            start = FanoutProbe.Start();
            var matched = target.TryResolve(key, out value);
            FanoutProbe.End(FanoutProbe.Part.Resolve, start);
            return matched;
        }

        internal bool Copy(ObservationValue source"""))
    substitute(relations / "Authoring/TypedPageProbe.cs",
               ("FactoryPlan(ReadBranch Read,", "FactoryPlan(ReadBranch[] Readers,"),
               ("internal bool Valid(ObservationValue[] slots)", """internal ReadBranch Read => Readers[FanoutProbe.Trial == 3 ? 0 : FanoutProbe.Trial];

        internal bool Valid(ObservationValue[] slots)"""),
               ("foreach (var guard in Guards)", """if (FanoutProbe.Trial == 3)
                for (var pass = 0; pass < 3; pass++)
                    foreach (var extra in Guards)
                        if (!extra(slots)) return false;
            var stamp = FanoutProbe.Trial == 1 ? FanoutProbe.Start() : 0;
            foreach (var guard in Guards)"""),
               ("if (!guard(slots)) return false;", """if (!guard(slots)) return false;
            if (FanoutProbe.Trial == 1) FanoutProbe.End(FanoutProbe.Part.Guards, stamp);"""),
               ("var indexes = new ForwardIndex[targets.Length];", """var stamp = FanoutProbe.Trial == 1 ? FanoutProbe.Start() : 0;
            var indexes = new ForwardIndex[targets.Length];"""),
               ("var documents = new TResult[roots.Length];", """if (FanoutProbe.Trial == 1) FanoutProbe.End(FanoutProbe.Part.Index, stamp);
            var documents = new TResult[roots.Length];"""))
