"""Compare completion and first-correction checks without publishing participant source."""
from conditional import checklist, inventory, warehouse


def outcomes(folder, session, summary):
    """Assess both arms with the same file checklist, independently of the stopping decision."""
    original = inventory(folder / "trees" / warehouse.CS / "work")
    check = summary["verification"] or {}
    second = check.get("recheck", {})
    draft = session / "verification/work"
    final = session / "work"
    before = checklist(draft, original)[1] if draft.exists() else None
    after = checklist(final, original)[1]
    changed = None
    if draft.exists():
        left, right = inventory(draft), inventory(final)
        changed = any(left.get(k) != right.get(k) for k in left.keys() | right.keys() if k != "SUBMISSION.md")
    return dict(decision=check.get("decision", "continue" if check else "no-budget"),
                draftFilesComplete=not before if before is not None else None, finalFilesComplete=not after,
                draftDocsMissing="SUBMISSION.md" in before if before is not None else None,
                finalDocsMissing="SUBMISSION.md" in after, codeEdited=changed,
                firstCorrection=second.get("outcome"), correctionDecision=second.get("decision"),
                correctionSeconds=second.get("verificationSeconds"), correctionBalance=second.get("remaining"))
