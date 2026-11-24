# Day 4: SMP/E install and maintenance, change control, deploying through environments

**Goal:** install and patch the product the way a systems programmer does,
and push a change from DEV to PROD with every gate a bank needs.

**Posting requirements covered:** R15 to R18.

## 1. SMP/E vocabulary

| Term | Meaning |
|---|---|
| SYSMOD | any change: FUNCTION (the product), PTF (IBM fix), APAR (temporary fix), USERMOD (yours) |
| FMID | the product's function ID, here `HZCL300` (lab z/OS Connect 3.0) |
| ++VER PRE/REQ/SUP | prerequisites, co-requisites, and what this SYSMOD supersedes |
| CSI zones | GLOBAL (what you received), TARGET `ZLABT` (what's running), DLIB `ZLABD` (the "known good" copy) |
| ++HOLD | SYSTEM hold = action needed (restart, config); ERROR hold = PTF in error (PE) |

The names `HZCL300`, `UI9000n` and `PH9000n` are invented for the lab, but
they follow the real IBM format.

The lifecycle you must be able to recite:

```
RECEIVE ─▶ APPLY CHECK ─▶ APPLY ─▶ test (DEV, QAT) ─▶ ACCEPT
                            │
                            └── problem before ACCEPT? ─▶ RESTORE
```

## 2. What `init` already did

`jcl/SMPINST.jcl` RECEIVEd, APPLYed and ACCEPTed the base FUNCTION. The
server reads its level and behaviour from the target library `SBAQLIB`
(`.zos/smpe/SBAQLIB/BAQVERS`, `BAQCONF`).

```
python -m zlab smpe "SET BDY(GLOBAL). LIST SYSMODS."
python -m zlab zcee call GET /zosConnect/info
```

## 3. Apply the maintenance (change CHG0001)

Read `change/CHG0001-zcee-ptf-ui90003.md` first. Then work it in pieces so you
see each rule (or just run `jcl/SMPPTF.jcl`):

```
python -m zlab smpe "SET BDY(GLOBAL). RECEIVE SELECT(UI90001 UI90002 UI90003). RECEIVE HOLDDATA."
python -m zlab smpe "SET BDY(ZLABT). APPLY SELECT(UI90002)."                       # RC 8: needs UI90001
python -m zlab smpe "SET BDY(ZLABT). APPLY CHECK SELECT(UI90003) GROUPEXTEND."     # dry run: shows the SYSTEM HOLD
python -m zlab smpe "SET BDY(ZLABT). APPLY SELECT(UI90001 UI90002)."
python -m zlab smpe "SET BDY(ZLABT). APPLY SELECT(UI90003) BYPASS(HOLDSYSTEM)."    # only because the change plans the restart
```

Now look at `/zosConnect/info`: `restartNeeded: true`. The new code is
installed but **not running**. That's what UI90003's HOLD is telling you.
Restart and verify:

```
python -m zlab zcee stop
python -m zlab zcee start
python -m zlab zcee call GET "/banking/v1/accounts/1999999999?customerNumber=00000001"   # now 404
python -m zlab zcee call GET /zosConnect/health                                          # from UI90001
```

**Backout practice:** `RESTORE SELECT(UI90002)` alone fails: UI90003 needs it.
`RESTORE SELECT(UI90002 UI90003)` works. Once something is ACCEPTed it can't
be RESTOREd. That's why you test before ACCEPT, and run
`REPORT ERRSYSMODS` first (`jcl/SMPACC.jcl`).

## 4. Change records

A bank won't let any of this near PROD without a change record. Copy
`change/CHG-TEMPLATE.md` for your own. The validator enforces the rules most
shops have:

```
python -m zlab change validate change/CHG0001-zcee-ptf-ui90003.md
python -m zlab change validate change/CHG-TEMPLATE.md        # fails: unfilled fields
```

It checks that every field is filled in, risk is LOW/MEDIUM/HIGH, HIGH risk
has CAB approval, the implementer is not the approver, and there's a backout
plan and a validation step.

## 5. DEV → QAT → PROD

```
python -m zlab deploy DEV                       # validates the bundle, then deploys (the running server uses DEV)
python -m zlab deploy QAT                       # only what is already in DEV
python -m zlab deploy PROD                      # refused: no change record
python -m zlab deploy PROD --change change/CHG0001-zcee-ptf-ui90003.md
python -m zlab deploy status                    # same bundle hash everywhere = no drift
```

Bundle validation catches mistakes before any server sees them: an API that
points at a service that doesn't exist, or a field name that isn't in the
copybook. Break `openapi.json` on purpose and run `deploy DEV` to see it.

## Checkpoint

- [ ] I can recite RECEIVE → APPLY CHECK → APPLY → ACCEPT and when to RESTORE.
- [ ] I can explain PRE, SUP, SYSTEM hold vs ERROR hold, and GROUPEXTEND.
- [ ] I can explain why the fix only took effect after a restart.
- [ ] I can write a change record that passes validation and a backout plan I'd trust at 2 a.m.
- [ ] `python -m unittest tests.test_day4` passes.
