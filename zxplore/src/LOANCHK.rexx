/* REXX - LOANCHK: Day 5 companion. Validate loan amounts before      */
/* LOANCALC runs, so a bad record is caught instead of abending S0C7. */
"EXECIO * DISKR INDD (STEM rec. FINIS"
if rc <> 0 then do
  say 'LOANCHK cannot read INDD, EXECIO rc='rc
  exit 12
end
bad = 0; total = 0
do i = 1 to rec.0
  id  = substr(rec.i, 1, 8)
  amt = substr(rec.i, 9, 7)
  if verify(amt, '0123456789') = 0 then total = total + amt
  else do
    bad = bad + 1
    say 'LOANCHK BAD RECORD' i id 'AMOUNT "'amt'"'
  end
end
say 'LOANCHK RECORDS' rec.0 'BAD' bad 'TOTAL' total
if bad > 0 then exit 4
exit 0
