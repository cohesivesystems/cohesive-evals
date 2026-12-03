# Persist edits to a dispatch note

Extend the existing load edit operation to map the optional `DispatchNote` field to the stored load record. A string sets the note to the exact value supplied, including an empty string. A null clears the note. Preserve unrelated fields and rows and the existing response for an unknown load. Earlier search behavior must continue to pass.
