import Examples.Shared.Store

/-! The public shipping contract. No caller supplies a partition, a hold
flag, or a result projection. The offline oracle uses these same transitions. -/
open Cohesive Cohesive.Portable

private def shippingCodes : ClosedResponses ShippingResult :=
  respond { accepted => 200, notPackable => 409, notUnpackable => 409,
            notPacked => 409, notShippable => 409, notCancellable => 409 }

def shippingApi : List Endpoint := [
  .get "shipping" "/orders/{id}/shipping" shippingState,
  .action "cancel" "/orders/{id}/cancel" cancelOrder (.fixed ())
    shippingCodes orderSummary .code,
  .action "pack" "/orders/{id}/pack" packOrder (.fixed ())
    shippingCodes orderSummary .code,
  .action "unpack" "/orders/{id}/unpack" unpackOrder (.fixed ())
    shippingCodes orderSummary .code,
  .action "hold" "/orders/{id}/hold" changeHold (.fixed row{ held := true })
    shippingCodes shippingState .code,
  .action "release" "/orders/{id}/release" changeHold (.fixed row{ held := false })
    shippingCodes shippingState .code,
  .action "ship" "/orders/{id}/ship" shipOrder .json
    (respond { shipped => 200, invalid => 400, held => 409, notShippable => 409 })
    shippingState .problem,
  .action "releaseQuantity" "/orders/{id}/release-quantity" grant .json
    (respond { granted => 200, invalid => 400, notHeld => 409, exceeds => 409, notPacked => 409 })
    shippingState .problem ]
