"""Recheck conservative capability mapping without replacing mechanisms or gaps."""
import json,pathlib,collections,sys
R=pathlib.Path(__file__).parent
def verify(report=None):
    cap=json.loads((R/"capabilities.json").read_text())
    report_path=pathlib.Path(report) if report else R/"test-results.json"
    test=json.loads(report_path.read_text())
    checks={c["id"]:c for section in ("regression","extensions","advanced","acoustic","feel","sound_sources","studio") for c in test[section]["checks"]}
    counts=collections.Counter(x["status"] for x in cap["items"]);missing={}
    for item in cap["items"]:
        bad=[ref for ref in item["test_ids"] if not checks.get(ref,{}).get("pass",False)]
        if bad:missing[item["id"]]=bad
    acoustic=cap["extensions"]["acoustic_performance"]["items"]
    feel=cap["extensions"]["humanize"]
    sources=cap["extensions"]["sound_sources"]
    for item in acoustic+[feel,sources,cap["extensions"]["studio"]]:
        bad=[ref for ref in item["test_ids"] if not checks.get(ref,{}).get("pass",False)]
        if bad:missing[item["id"]]=bad
    return {"schema":"ai-instrument.coverage-check/0.10","humanize_checks":len(feel["test_ids"]),"sound_source_checks":len(sources["test_ids"]),"acoustic_groups":len(acoustic),"counts":dict(counts),"families_with_current_pass_evidence":len(cap["items"])-sum(k in {x["id"] for x in cap["items"]} for k in missing),"missing_or_failed":missing,"passed":len(cap["items"])==65 and not missing}
if __name__=="__main__":
    r=verify(sys.argv[1] if len(sys.argv)>1 else None);print(json.dumps(r,indent=2));sys.exit(0 if r["passed"] else 1)
