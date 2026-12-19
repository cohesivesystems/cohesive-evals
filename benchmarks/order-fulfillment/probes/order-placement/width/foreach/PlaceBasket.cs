using Cohesive.Processes.Authoring;
using Cohesive.Processes.IR;
using static Shop;
using static BasketRules;

[Process("shop/variable", "1", AtomicIsolation = ProcessIsolation.ReadCommitted, MaxForEachItems = 16)]
sealed partial class PlaceBasket : ProcessModel<Basket, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Basket input)
    {
        foreach (var line in input.Lines)
            await process.Transition(Take, line.Sku, line);
        await process.Transition(Submit, input.Header.Id, input.Header);
        foreach (var line in input.Lines)
            await process.Transition(Hold, line.Id, line);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}
