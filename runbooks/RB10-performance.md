# RB10: Online response slow / WLM goal missed

**Situations:** WLM_OnlineAPI_Goal_Missed, ZCON_Response_Slow

## 1. Check impact
How slow, for whom, since when? `python -m zlab perf report --minutes 15` and
compare with your baseline. Tell the incident channel the PI and p90 now.

## 2. Look (don't change anything yet)
```
python -m zlab perf report --minutes 15
python -m zlab perf cpu --minutes 5
python -m zlab zos "D A,L"
python -m zlab ims "/DIS ACTIVE"
python -m zlab perf wlm
```

## 3. Likely causes
- **WAIT high, EXEC normal**: not enough servers. IMS regions stopped or too
  few for the load, or CICS at MAXTASKS. Confirm with `/DIS ACTIVE` and `perf capacity`.
- **EXEC high**: the work is starved. Something at the same or higher WLM
  importance is using the CPU (`perf cpu`, `D A,L`), often misclassified work.
  On a real system also check I/O and DB2/IMS lock waits.
- **Everything slow after a change**: maintenance (RB06) or a config deploy.

## 4. Fix
Start or add regions (`/STA REGION n`). For a CPU hog: `RESET job,SRVCLASS=DISCRETN`
to stop it competing, or `C job` if it's runaway and its owner agrees. Fix the
WLM classification rule afterwards, under a change record.

## 5. Verify and close
Same load, same window: `python -m zlab perf report --minutes 5` shows PI ≤ 1.
Record before/after numbers in the incident note; they're your evidence.
