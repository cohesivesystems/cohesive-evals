# Persist edits to a dispatch note

Extend `DatabaseLoadEditor.EditAsync` to map the optional `DispatchNote` field from the edit to the stored load record. A string sets the note to the exact value supplied, including an empty string. Null clears the note to SQL NULL. Continue updating the requested lane. Preserve all other fields and rows. Return false for an unknown load without inserting a row. Earlier search behavior must continue to pass.
