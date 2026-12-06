from __future__ import annotations

from typing import Any


def _scope_matches(target: dict[str, Any], row: dict[str, Any]) -> bool:
    for key in ("tenant_id", "temporal_scope", "environment"):
        if target.get(key) is not None and row.get(key) != target[key]:
            return False
    return True


def evaluate(args: dict[str, Any]) -> dict[str, Any]:
    cases=args["cases"]
    predictions={str(row["id"]):row for row in args["predictions"]}
    results=[]
    status_correct=value_correct=0
    claim_count=cited_claims=valid_citations=all_citations=0
    supported_evidence_total=supported_evidence_found=0
    for case in cases:
        case_id=str(case["id"]); target=case["target"]; expected=case["expected"]
        prediction=predictions.get(case_id)
        if not prediction:
            results.append({"id":case_id,"missing_prediction":True,"status_correct":False,"value_correct":False})
            continue
        status_ok=prediction.get("status")==expected.get("status")
        value_ok=prediction.get("value")==expected.get("value")
        status_correct+=int(status_ok); value_correct+=int(value_ok)
        evidence=[row for row in case.get("evidence",[]) if row.get("subject")==target.get("subject") and row.get("predicate")==target.get("predicate") and _scope_matches(target,row)]
        supported_evidence_total+=len(evidence)
        cited=set()
        claim_rows=[]
        for claim in prediction.get("claims",[]):
            claim_count+=1
            cited_ids=claim.get("citations",[]); all_citations+=len(cited_ids); cited.update(cited_ids)
            valid=[]
            for evidence_row in case.get("evidence",[]):
                if evidence_row.get("id") in cited_ids:
                    scope_ok=_scope_matches(claim,evidence_row)
                    matches=(evidence_row.get("subject")==claim.get("subject") and evidence_row.get("predicate")==claim.get("predicate") and
                             evidence_row.get("object")==claim.get("value") and evidence_row.get("polarity")==claim.get("polarity") and scope_ok)
                    if matches: valid.append(evidence_row["id"])
            if valid:
                cited_claims+=1; valid_citations+=len(valid)
            claim_rows.append({"subject":claim.get("subject"),"predicate":claim.get("predicate"),"valid_citations":valid,"citation_count":len(cited_ids)})
        supported_evidence_found+=len({row.get("id") for row in evidence}&cited)
        results.append({"id":case_id,"status_correct":status_ok,"value_correct":value_ok,
                        "expected_status":expected.get("status"),"predicted_status":prediction.get("status"),
                        "complete":bool(prediction.get("complete")),"claims":claim_rows,
                        "target_evidence_count":len(evidence)})
    case_count=len(cases)
    return {"case_count":case_count,"status_accuracy":status_correct/case_count if case_count else 0,
            "value_accuracy":value_correct/case_count if case_count else 0,
            "claim_citation_precision":cited_claims/claim_count if claim_count else None,
            "citation_precision":valid_citations/all_citations if all_citations else None,
            "target_evidence_recall":supported_evidence_found/supported_evidence_total if supported_evidence_total else None,
            "results":results,
            "note":"Deterministic comparison against supplied expected labels and evidence; this does not score answer fluency or independently verify the gold labels."}
