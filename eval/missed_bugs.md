# Why bugs are missed (baseline, 3 runs)

qwen2.5:7b-instruct, personas Dev and Priya, commit `008f810`. Traced from the saved step records.

* **NR** never reached: no tester got to the page.
* **NT** reached, not triggered: on the page, but never did what sets the bug off.
* **NN** triggered, not noticed: it happened, and no finding came out.
* **found** reported correctly in that run.

## 18 original bugs (6 found in every run)

| Bug | Run 1 | Run 2 | Run 3 | What happened |
|---|---|---|---|---|
| signup-03 vague error | NN | found | NN | The rejecting click was the tester's last step, so the error was never read |
| signup-04 misleading button | NN | NN | NN | "Create account" pressed; the label check did not report it |
| signup-05 data loss | NN | NT | found | Loss is only detected if the same text is typed again |
| signup-06 broken Back | NT | NT | NT | Browser Back never used from step 2 |
| checkout-02 misleading button | NT | NT | NT | "Save for later" never clicked |
| checkout-03 hidden required field | NT | NT | NT | An earlier "Invalid input." always blocked the form first |
| checkout-05 data loss | NR | NR | NR | Review page needs a valid shipping form first |
| checkout-06 dead end | NT | NT | NT | "Add gift options" never clicked |
| settings-02 misleading checkbox | NN | NN | NN | Status turned to "enabled"; the label check did not report it |
| settings-03 vague error | NT | NT | NT | Only valid names typed |
| settings-04 data loss | NT | NN | NT | The field reverted to its old value; the detector only looks for an empty field |
| settings-05 broken Back | found | NT | NT | Browser Back rarely used |
| settings-06 dead end | NT | NT | NT | "Export my data" never clicked |

Always found: signup-01, signup-02, checkout-01, checkout-04, settings-01. The sixth find differs by run.

## 8 development bugs (none found)

| Bug | Run 1 | Run 2 | Run 3 | What happened |
|---|---|---|---|---|
| library address wiped | NT | NT | NT | Testers click the dropdown but never choose from it |
| library hidden required field | NT | NT | NT | Stuck on the dropdown before reaching that error |
| library unlabelled button | NR | NR | NR | Never got past the join form |
| library broken back link | NR | NR | NR | Never got past the join form |
| clinic dead-end page | NR | NR | NR | "First time with us?" never clicked |
| clinic broken Back | NN | NT | NT | Back used in run 1 only |
| clinic unexplained rejection | NN | NN | NN | "Sorry, something isn't right" was not counted as vague |
| clinic "Save details" books | NT | NT | NT | The form was always rejected first |

## Totals over missed bug-runs

Most misses are **not triggered**: testers never do the thing that sets the bug off. Phase 3's prober
targets this. The next largest are detector gaps: wording (fixed in Phase 0), the unread last click,
and data loss that restores an old value.
