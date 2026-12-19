import Examples.Shipping
import Examples.Reassignment

/-! The inherited search subscription stays in place. The ordinary reassignment
declaration adds the review subscription. The optional archive demonstrates a
second independently controlled materialization of the very same projection. -/
namespace OutboxProbe
open Cohesive Cohesive.Infra Cohesive.Portable Cohesive.Storage Picking

def index := inheritedIndex (cutover (History.extend (Picking.extend Pilot.deployment)))
def service := reassignment index
def archive := reviews.subscribe "warehouse/archive" 1

def pair : Deployment :=
  realize { service.application with
    apis := { name := "archive", endpoints := [.get "archive" "/archive" archive] } ::
      service.application.apis }
    { service.infrastructure with
      streamStores? := some (service.infrastructure.streamStores?.getD [] ++
        [{ view := archive, control? := some "/archive-control" }]) }

#eval pair.exportVerified
end OutboxProbe
