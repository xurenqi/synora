"""Fixed-category diagnostics, with unchanged v1 acceptance and no raw retention."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from evals.vocabulary_discovery_holdout import cases,oracle
from synora.vocabulary_discovery import _decode,_decode_diagnostic,DIAGNOSTICS,SLOT,NAME
from synora.store import encode,Conflict
import test_vocabulary_discovery as fixture

def args(raw):
    return raw["choices"][0]["message"]["tool_calls"][0]["function"]

def mutated(raw,change):
    out=deepcopy(raw);x=json.loads(args(out)["arguments"])
    change(x);args(out)["arguments"]=encode(x)
    return out

class DecoderDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.cases={c["id"]:c for c in cases()}
        self.data=self.cases["V01"]["data"]
        self.raw=oracle(self.cases["V01"])
    def check(self,raw,code,data=None):
        data=self.data if data is None else data
        before=deepcopy(raw)
        result,actual=_decode_diagnostic(raw,data)
        self.assertEqual(result,{"status":"invalid","items":[],"uncertain":[],"spec":None})
        self.assertEqual(actual,code)
        self.assertIn(actual,DIAGNOSTICS)
        self.assertEqual(_decode(raw,data),result)
        self.assertEqual(raw,before)
    def test_envelope_and_argument_categories(self):
        self.check(None,"envelope_shape")
        self.check({"choices":[]},"envelope_shape")
        for field,value,code in (
            ("finish_reason","length","envelope_finish"),):
            r=deepcopy(self.raw);r["choices"][0][field]=value;self.check(r,code)
        for field,value,code in (
            ("content","private fixture text","envelope_mixed_output"),
            ("tool_calls",[],"envelope_call_count")):
            r=deepcopy(self.raw);r["choices"][0]["message"][field]=value;self.check(r,code)
        for field,value,code in (
            ("name","wrong-function","envelope_function"),
            ("arguments",None,"arguments_bound"),
            ("arguments","x"*16385,"arguments_bound"),
            ("arguments","{broken","arguments_json"),
            ("arguments",'{"items":[],"items":[]}',"arguments_json"),
            ("arguments",'{"items":[],"approved":true}',"arguments_fields")):
            r=deepcopy(self.raw);args(r)[field]=value;self.check(r,code)
    def test_item_and_pair_categories(self):
        for change,code in (
            (lambda x:x.update(items=[]),"items_bound"),
            (lambda x:x["items"][0].update(approved=True),"item_fields"),
            (lambda x:x["items"][0].update(dimension="Bad Name"),"item_identifier"),
            (lambda x:x["items"][0].update(value="visitor"),"pair_mismatch"),
            (lambda x:x["items"].append(deepcopy(x["items"][0])),"pair_duplicate"),
            (lambda x:x["items"][0].update(rationale=""),"review_text_bound"),
            (lambda x:x["items"][0].update(quote="not in observation"),"quote_mismatch"),
            (lambda x:x["items"][0].update(canonical_value="visitor"),"canonical_relation"),
            (lambda x:x["items"][0].update(kind="merge"),"invalid_kind")):
            with self.subTest(code=code):self.check(mutated(self.raw,change),code)
        d=deepcopy(self.data)
        d["unknown"].append({"topic":"catalog","dimension":"target_reader","value":"visitor"})
        self.check(self.raw,"pair_missing",d)
    def test_uncertain_and_alias_conflict(self):
        c=self.cases["V06"];r=oracle(c)
        self.check(mutated(r,lambda x:x["items"][0].update(quote="联络类")),"uncertain_mapping",c["data"])
        d=deepcopy(self.data)
        d["unknown"].append({"topic":"catalog","dimension":"target_reader","value":"paper"})
        d["observation"]+="目标读者也是媒介字段。"
        def conflict(x):
            y=deepcopy(x["items"][0]);y.update(value="paper",canonical_dimension="medium",
                canonical_value="paper",quote="目标读者也是媒介字段")
            x["items"].append(y)
        self.check(mutated(self.raw,conflict),"mapping_conflict",d)
    def test_valid_reference_results_unmodified(self):
        for c in self.cases.values():
            raw=oracle(c);r,code=_decode_diagnostic(raw,c["data"])
            self.assertIsNone(code)
            self.assertEqual(r,_decode(raw,c["data"]))
            self.assertEqual(set(r),{"status","items","uncertain","spec"})
            self.assertEqual(r["status"],"uncertain" if c["reference"]["kind"]=="uncertain" else "candidate")
    def test_unexpected_validation_error_no_message_leak(self):
        with patch("synora.vocabulary_discovery._extend",side_effect=ValueError("private fixture")):
            self.check(self.raw,"invalid_other")

class DiagnosticLedgerTests(unittest.TestCase):
    open=fixture.DiscoveryTests.open
    admit=fixture.DiscoveryTests.admit
    infer=fixture.DiscoveryTests.infer
    unknown=fixture.DiscoveryTests.unknown
    def setUp(self):fixture.DiscoveryTests.setUp(self)
    def test_invalid_result_contains_category_only_and_no_resend(self):
        s=self.unknown();secret="SYNTHETIC_UNRETAINED_MARKER"
        raw=fixture.reply([fixture.item(quote=secret)])
        r=self.d.infer(s,lambda p:raw,authorize=fixture.yes)
        self.assertEqual(r["status"],"invalid")
        self.assertEqual(r["diagnostic"],"quote_mismatch")
        with self.d.store.transaction(write=False) as db:
            row=db.execute("SELECT status,result FROM model_calls WHERE slot=?",(SLOT,)).fetchone()
            self.assertEqual(row["status"],"done")
            self.assertNotIn(secret,row["result"])
            value=json.loads(json.loads(row["result"])["text"])
            self.assertEqual(value,{"status":"invalid","items":[],"uncertain":[],"spec":None,"diagnostic":"quote_mismatch"})
        self.assertEqual(self.d.infer(s,lambda p:self.fail("no resend"),authorize=fixture.yes)["status"],"cached")
        with self.assertRaises(Conflict):self.d.candidate(s,authorize=fixture.yes)
        self.assertEqual(self.v.read(authorize=fixture.yes)["snapshot"]["revision"],1)
        self.assertEqual(self.cap.get(self.target)["revision"],1)

if __name__=="__main__":unittest.main()
