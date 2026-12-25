using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Model;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.Execution;
using Cohesive.Processes.IR;
using static Shop;
using static BasketRules;

// Each fixed-size graph takes all locks in line order before submitting the header,
// reserving individual lines and writing one outbox event.
sealed record Items2(Request Header, Request L0, Request L1);

[Process("shop/place-2", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place2 : ProcessModel<Items2, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items2 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items5(Request Header, Request L0, Request L1, Request L2, Request L3, Request L4);

[Process("shop/place-5", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place5 : ProcessModel<Items5, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items5 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Take, input.L2.Sku, input.L2);
        await process.Transition(Take, input.L3.Sku, input.L3);
        await process.Transition(Take, input.L4.Sku, input.L4);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Hold, input.L2.Id, input.L2);
        await process.Transition(Hold, input.L3.Id, input.L3);
        await process.Transition(Hold, input.L4.Id, input.L4);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items6(Request Header, Request L0, Request L1, Request L2, Request L3, Request L4, Request L5);

[Process("shop/place-6", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place6 : ProcessModel<Items6, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items6 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Take, input.L2.Sku, input.L2);
        await process.Transition(Take, input.L3.Sku, input.L3);
        await process.Transition(Take, input.L4.Sku, input.L4);
        await process.Transition(Take, input.L5.Sku, input.L5);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Hold, input.L2.Id, input.L2);
        await process.Transition(Hold, input.L3.Id, input.L3);
        await process.Transition(Hold, input.L4.Id, input.L4);
        await process.Transition(Hold, input.L5.Id, input.L5);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items7(Request Header, Request L0, Request L1, Request L2, Request L3, Request L4, Request L5, Request L6);

[Process("shop/place-7", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place7 : ProcessModel<Items7, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items7 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Take, input.L2.Sku, input.L2);
        await process.Transition(Take, input.L3.Sku, input.L3);
        await process.Transition(Take, input.L4.Sku, input.L4);
        await process.Transition(Take, input.L5.Sku, input.L5);
        await process.Transition(Take, input.L6.Sku, input.L6);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Hold, input.L2.Id, input.L2);
        await process.Transition(Hold, input.L3.Id, input.L3);
        await process.Transition(Hold, input.L4.Id, input.L4);
        await process.Transition(Hold, input.L5.Id, input.L5);
        await process.Transition(Hold, input.L6.Id, input.L6);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items8(Request Header, Request L0, Request L1, Request L2, Request L3, Request L4, Request L5, Request L6, Request L7);

[Process("shop/place-8", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place8 : ProcessModel<Items8, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items8 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Take, input.L2.Sku, input.L2);
        await process.Transition(Take, input.L3.Sku, input.L3);
        await process.Transition(Take, input.L4.Sku, input.L4);
        await process.Transition(Take, input.L5.Sku, input.L5);
        await process.Transition(Take, input.L6.Sku, input.L6);
        await process.Transition(Take, input.L7.Sku, input.L7);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Hold, input.L2.Id, input.L2);
        await process.Transition(Hold, input.L3.Id, input.L3);
        await process.Transition(Hold, input.L4.Id, input.L4);
        await process.Transition(Hold, input.L5.Id, input.L5);
        await process.Transition(Hold, input.L6.Id, input.L6);
        await process.Transition(Hold, input.L7.Id, input.L7);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items9(Request Header, Request L0, Request L1, Request L2, Request L3, Request L4, Request L5, Request L6, Request L7, Request L8);

[Process("shop/place-9", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place9 : ProcessModel<Items9, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items9 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Take, input.L2.Sku, input.L2);
        await process.Transition(Take, input.L3.Sku, input.L3);
        await process.Transition(Take, input.L4.Sku, input.L4);
        await process.Transition(Take, input.L5.Sku, input.L5);
        await process.Transition(Take, input.L6.Sku, input.L6);
        await process.Transition(Take, input.L7.Sku, input.L7);
        await process.Transition(Take, input.L8.Sku, input.L8);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Hold, input.L2.Id, input.L2);
        await process.Transition(Hold, input.L3.Id, input.L3);
        await process.Transition(Hold, input.L4.Id, input.L4);
        await process.Transition(Hold, input.L5.Id, input.L5);
        await process.Transition(Hold, input.L6.Id, input.L6);
        await process.Transition(Hold, input.L7.Id, input.L7);
        await process.Transition(Hold, input.L8.Id, input.L8);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items10(Request Header, Request L0, Request L1, Request L2, Request L3, Request L4, Request L5, Request L6, Request L7, Request L8, Request L9);

[Process("shop/place-10", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place10 : ProcessModel<Items10, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items10 input)
    {
        await process.Transition(Take, input.L0.Sku, input.L0);
        await process.Transition(Take, input.L1.Sku, input.L1);
        await process.Transition(Take, input.L2.Sku, input.L2);
        await process.Transition(Take, input.L3.Sku, input.L3);
        await process.Transition(Take, input.L4.Sku, input.L4);
        await process.Transition(Take, input.L5.Sku, input.L5);
        await process.Transition(Take, input.L6.Sku, input.L6);
        await process.Transition(Take, input.L7.Sku, input.L7);
        await process.Transition(Take, input.L8.Sku, input.L8);
        await process.Transition(Take, input.L9.Sku, input.L9);
        await process.Transition(Submit, input.Header.Id, input.Header);
        await process.Transition(Hold, input.L0.Id, input.L0);
        await process.Transition(Hold, input.L1.Id, input.L1);
        await process.Transition(Hold, input.L2.Id, input.L2);
        await process.Transition(Hold, input.L3.Id, input.L3);
        await process.Transition(Hold, input.L4.Id, input.L4);
        await process.Transition(Hold, input.L5.Id, input.L5);
        await process.Transition(Hold, input.L6.Id, input.L6);
        await process.Transition(Hold, input.L7.Id, input.L7);
        await process.Transition(Hold, input.L8.Id, input.L8);
        await process.Transition(Hold, input.L9.Id, input.L9);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}
