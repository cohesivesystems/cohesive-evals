# Discovery screen 01

[Tracking #248](https://github.com/cohesivesystems/cohesive-evals/issues/248) ·
[SDK coordination](https://github.com/cohesivesystems/cohesive/issues/788) ·
[Integrated study](../../../order-fulfillment/campaigns/transfer-01/README.md)

## Early diagnostic from one complete block

In [Claude access repeat 2](access-diagnostic.json), all three submissions denied
the valid holder. The five negative cases passed. All sessions completed under
budget. This block was selected because the same failure recurred. It cannot
estimate a treatment effect or a native adoption rate.

The common implementation mistake was to require both Subject and Initiator on
an undelegated request. Both are optional in the
[pinned identity type](https://github.com/cohesivesystems/cohesive/blob/bb2f8e534d77407a2228d20f229f5f0193aaf1d6/src/Cohesive.Identity/IdentityContext.cs).
The baseline and guides submissions required both to be present and equal to Actor.
The combined submission explicitly rejected either null before checking the grants.
It had two completed learn and two lookup calls. These counts do not tell us what
the author understood. The [reference](../../domains/order-fulfillment/tasks/access/Reference.cs)
uses the built-in admission policy and leaves resource ownership to the later check.

A follow-up SDK candidate could demonstrate the actor-only admission path with
an explicit grant and show how to read its result. Keep the current SDK packages
and tasks fixed. Evaluate a candidate against all access repeats and models in
a new matched block. Retain submitted code and raw controller logs locally.
