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
sealed record Items13(Request Header,
    Request L0, Request L1, Request L2, Request L3, Request L4, Request L5,
    Request L6, Request L7, Request L8, Request L9, Request L10, Request L11,
    Request L12);

[Process("shop/place-13", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place13 : ProcessModel<Items13, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items13 input)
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
        await process.Transition(Take, input.L10.Sku, input.L10);
        await process.Transition(Take, input.L11.Sku, input.L11);
        await process.Transition(Take, input.L12.Sku, input.L12);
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
        await process.Transition(Hold, input.L10.Id, input.L10);
        await process.Transition(Hold, input.L11.Id, input.L11);
        await process.Transition(Hold, input.L12.Id, input.L12);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items14(Request Header,
    Request L0, Request L1, Request L2, Request L3, Request L4, Request L5,
    Request L6, Request L7, Request L8, Request L9, Request L10, Request L11,
    Request L12, Request L13);

[Process("shop/place-14", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place14 : ProcessModel<Items14, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items14 input)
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
        await process.Transition(Take, input.L10.Sku, input.L10);
        await process.Transition(Take, input.L11.Sku, input.L11);
        await process.Transition(Take, input.L12.Sku, input.L12);
        await process.Transition(Take, input.L13.Sku, input.L13);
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
        await process.Transition(Hold, input.L10.Id, input.L10);
        await process.Transition(Hold, input.L11.Id, input.L11);
        await process.Transition(Hold, input.L12.Id, input.L12);
        await process.Transition(Hold, input.L13.Id, input.L13);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items15(Request Header,
    Request L0, Request L1, Request L2, Request L3, Request L4, Request L5,
    Request L6, Request L7, Request L8, Request L9, Request L10, Request L11,
    Request L12, Request L13, Request L14);

[Process("shop/place-15", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place15 : ProcessModel<Items15, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items15 input)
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
        await process.Transition(Take, input.L10.Sku, input.L10);
        await process.Transition(Take, input.L11.Sku, input.L11);
        await process.Transition(Take, input.L12.Sku, input.L12);
        await process.Transition(Take, input.L13.Sku, input.L13);
        await process.Transition(Take, input.L14.Sku, input.L14);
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
        await process.Transition(Hold, input.L10.Id, input.L10);
        await process.Transition(Hold, input.L11.Id, input.L11);
        await process.Transition(Hold, input.L12.Id, input.L12);
        await process.Transition(Hold, input.L13.Id, input.L13);
        await process.Transition(Hold, input.L14.Id, input.L14);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

sealed record Items16(Request Header,
    Request L0, Request L1, Request L2, Request L3, Request L4, Request L5,
    Request L6, Request L7, Request L8, Request L9, Request L10, Request L11,
    Request L12, Request L13, Request L14, Request L15);

[Process("shop/place-16", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place16 : ProcessModel<Items16, bool>
{
    protected override async ProcessTask<bool> Execute(ProcessContext process, Items16 input)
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
        await process.Transition(Take, input.L10.Sku, input.L10);
        await process.Transition(Take, input.L11.Sku, input.L11);
        await process.Transition(Take, input.L12.Sku, input.L12);
        await process.Transition(Take, input.L13.Sku, input.L13);
        await process.Transition(Take, input.L14.Sku, input.L14);
        await process.Transition(Take, input.L15.Sku, input.L15);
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
        await process.Transition(Hold, input.L10.Id, input.L10);
        await process.Transition(Hold, input.L11.Id, input.L11);
        await process.Transition(Hold, input.L12.Id, input.L12);
        await process.Transition(Hold, input.L13.Id, input.L13);
        await process.Transition(Hold, input.L14.Id, input.L14);
        await process.Transition(Hold, input.L15.Id, input.L15);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}
