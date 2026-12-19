import Examples.Shipping
import Examples.Reassignment

#eval (Picking.reassignment (Picking.cutover (History.extend (Picking.extend Pilot.deployment)))).exportVerified
