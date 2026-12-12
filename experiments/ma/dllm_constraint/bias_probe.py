"""Diagnostic only: repeat first four groups of both earlier cohorts.
Preserve original MA candidates, fixed model, and query masks. Examine
prefix-length/conditioning bias with matched token positions; not new accuracy data.
Masking/shuffling history changes semantics, not just position; neither is a true null.
"""
from .native_shadow import main,CASES as OLD
from .native_contrast import CASES as NEW
if __name__=="__main__":
 main(OLD,output="dllm-bias-old.json",bias_probe=True,group_limit=4)
 main(NEW,output="dllm-bias-new.json",bias_probe=True,group_limit=4)
