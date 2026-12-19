import Examples.Shipping
import Examples.Reassignment

#eval (Picking.inheritedIndex (Picking.cutover
  (History.extend (Picking.extend Pilot.deployment)))).exportVerified
