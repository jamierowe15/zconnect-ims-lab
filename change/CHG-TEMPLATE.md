# Change record template

Copy this file to `change/CHGnnnn-short-name.md`, fill in every field, then run
`python -m zlab change validate change/CHGnnnn-short-name.md`.
PROD deploys are refused unless the record is valid and `status: APPROVED`.

```
id:             CHGnnnn
title:          <one line: what is changing>
change_type:    NORMAL | STANDARD | EMERGENCY
risk:           LOW | MEDIUM | HIGH
cab_approved:   yes | no            (required "yes" for HIGH risk)
environment:    DEV, QAT, PROD
window:         <date and time, e.g. 2026-11-29 01:00-03:00 ET (Sunday change window)>
implementer:    <who does the work>
approver:       <who approved it: must not be the implementer>
status:         DRAFT | SUBMITTED | APPROVED | IMPLEMENTED | CLOSED | BACKED-OUT
sysmods:        <PTFs/APARs if any>
test_evidence:  <where the proof is: job output, test run, screenshots>
backout_plan:   <exact steps to undo; tested?>
validation:     <how you prove it worked after implementing>
```

## Description
Why the change is needed, what it touches, who is affected.

## Implementation steps
1. ...

## Backout steps
1. ...

## Communication
Who is told before and after (service desk, app teams, on-call).
