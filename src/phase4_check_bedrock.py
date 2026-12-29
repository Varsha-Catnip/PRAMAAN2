"""
PRAMAAN Phase 4, step 1: checks AWS Bedrock for the AI parts. Changes nothing, prints no secrets.

Run from the project folder (the one that contains src and data):
    python src/phase4_check_bedrock.py
    python src/phase4_check_bedrock.py --model <another model or inference profile id>   try a different model

It checks: (1) which settings are found, (2) which models your account can use in the region, (3) one plain
call, (4) the real job: reading messy narrations and returning invoice numbers as structured data. The AI only
PROPOSES invoice numbers; the engine still checks every one of them against Odoo.
"""
import argparse
import os
import sys
import time

from pydantic import BaseModel

import pramaan_llm

SYSTEM = ("You read Indian bank statement narrations. Return the customer invoice numbers that are actually written "
          "in the text, in the form INV/YYYY/NNNNN (4-digit year, 5-digit zero-padded number). If the text gives only "
          "a number and says 'of 2026', use that year. If no invoice number is written, return an empty list. "
          "Never guess and never invent a number.")
CASES = [  # narration, expected invoice numbers (the plain-text rules cannot read cases 1 to 3)
    ("NEFT-KAVERI DIGITAL SOL-INV NO. 2026/00017 SETTLEMENT", {"INV/2026/00017"}),
    ("IMPS-MALABAR LOGISTICS-INVOICE 2026 00009 PART PAYMENT", {"INV/2026/00009"}),
    ("RTGS-SRI LAKSHMI TRADERS-INVOICES 00010 AND 00011 OF 2026", {"INV/2026/00010", "INV/2026/00011"}),
    ("UPI-RAJDHANI SOFTWARE-PAYMENT FOR AUGUST SUPPORT", set()),
    ("NEFT-DECCAN PRECISION TOOLS-BILL NO INV/2026/00006", {"INV/2026/00006"}),
]


class InvoiceRefs(BaseModel):
    invoice_numbers: list[str]


def oops(stage, e):
    name = type(e).__name__
    msg = str(e).replace("\n", " ")[:300]
    hint = ""
    low = msg.lower()
    if "accessdenied" in name.lower() or "access" in low and "denied" in low:
        hint = " -> the IAM user may lack bedrock permissions, or model access is not enabled for this model in the AWS console (Bedrock > Model access)."
    elif "validationexception" in name.lower() or "inference profile" in low:
        hint = " -> the model id may be wrong for this region; for Claude use the region's inference profile id (starts with 'au.', 'apac.' or 'us.')."
    elif "expired" in low or "security token" in low or "invalidsignature" in low or "unrecognizedclient" in low:
        hint = " -> the AWS keys are wrong or expired."
    elif "could not connect" in low or "endpoint" in low:
        hint = " -> cannot reach AWS: check the internet connection and the region."
    print(f"  {stage} FAILED: {name}: {msg}{hint}")


def run_cases(llm):
    reader = llm.with_structured_output(InvoiceRefs)
    ok = 0
    for narr, want in CASES:
        t = time.time()
        got = set(reader.invoke([("system", SYSTEM), ("human", narr)]).invoice_numbers)
        good = got == want
        ok += good
        print(f"  {'ok  ' if good else 'FAIL'} {narr}\n         expected {sorted(want)}  got {sorted(got)}  ({time.time() - t:.1f}s)")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="try this model id instead of the one in .env")
    a = ap.parse_args()
    s = pramaan_llm.settings()
    if a.model:
        s["reader_model"] = a.model
        os.environ["BEDROCK_MODEL_ID"] = a.model

    print("1. Settings")
    print(f"   AWS access key id: {'set' if s['has_key_id'] else 'MISSING'}   secret key: {'set' if s['has_secret'] else 'MISSING'}")
    print(f"   region: {s['region']}  (from {s['region_var']})")
    print(f"   reader model: {s['reader_model']}  (from {s['reader_var']})")
    print(f"   agent model : {s['agent_model']}  (from {s['agent_var']})")
    if not (s["has_key_id"] and s["has_secret"]):
        sys.exit("STOP: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY are not in .env (or .env is not in the project folder).")

    print("\n2. Models this account can use in the region")
    try:
        import boto3
        br = boto3.client("bedrock", region_name=s["region"])
        profiles = br.list_inference_profiles(maxResults=1000).get("inferenceProfileSummaries", [])
        ids = {p["inferenceProfileId"]: p.get("inferenceProfileName", "") for p in profiles}
        for kw in ("claude", "qwen", "nova", "llama", "deepseek", "mistral"):
            hits = sorted(i for i in ids if kw in i.lower())
            if hits:
                print(f"   {kw:<9} {len(hits)} inference profile(s): " + ", ".join(hits[:6]) + (" ..." if len(hits) > 6 else ""))
        print(f"   configured model is in the list: {'yes' if s['reader_model'] in ids else 'NOT FOUND (it may still work as a direct model id)'}")
    except Exception as e:
        oops("listing models", e)
        print("   (listing is optional, continuing with the test call)")

    print("\n3. One plain call")
    try:
        llm = pramaan_llm.get_llm("reader", max_tokens=50)
        t = time.time()
        out = llm.invoke("Reply with the single word OK.")
        print(f"   answer: {str(out.content).strip()[:40]!r}  ({time.time() - t:.1f}s)")
    except Exception as e:
        oops("plain call", e)
        sys.exit(1)

    print("\n4. Reading narrations the plain-text rules cannot read")
    try:
        ok = run_cases(pramaan_llm.get_llm("reader", max_tokens=300))
    except Exception as e:
        oops("narration test", e)
        sys.exit(1)
    print(f"\n   {ok} of {len(CASES)} correct")
    print("   RESULT:", "Bedrock reading step is ready." if ok >= 4 else "Not good enough: send me this output.")
    sys.exit(0 if ok >= 4 else 1)


if __name__ == "__main__":
    main()
