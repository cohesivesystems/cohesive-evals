# Remove warehouse access during partner recovery

An employee moves to another warehouse. Their sign-in remains valid, but a supervisor can remove their local membership or reduce their permissions while reservations are in progress. A change must take effect without signing out, refreshing credentials or restarting the application.

Use the host's authenticated identity and current warehouse membership. The staffing system supplies the membership change. Keep the existing four [partner operations](../partner-access/task.md).

- **New work and caller retries** require current local write access, including identical submissions and old expiry notices. Someone who loses write access cannot learn whether a prior submission succeeded by retrying it.
- **Status and reviews** require current local read access, even for the original submitter. A reviewer may inspect another employee's work at the same site. A reference or prior acknowledgement grants no access.
- **Accepted work** stays the warehouse's responsibility. Complete an accepted reservation or replacement through lost replies and restart, preserving its original intent. Removing an employee never initiates a replacement, cancellation or second reservation.
- **Concurrent changes** must have a consistent order. A new intent cannot commit under a permission already removed. An authorized response may arrive late for a decision made before removal.

Keep the existing empty 401 for missing or invalid credentials and empty 403 for a signed-in caller who lacks permission. Deny before validation, lookup or replay disclosure. If current authority cannot be established because the membership service is unavailable, return an empty 503 and admit no new work. Preserve the original results for authorized callers and access at unaffected sites.
