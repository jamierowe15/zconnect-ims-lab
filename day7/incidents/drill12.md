# Drill 12 - System Automation - z/OS Connect restart loop

Symptom: Loans API refused connections; ZCEESRV went into PROBLEM after 2 automated restarts.

Root cause: Change CHG0042311 deleted key ring ZCEE.RING.2026, but server.xml still pointed at it.

Fix: Pointed server.xml at ZCEE.RING.2027, ran INGREQ RESET to re-arm automation, then started ZCEESRV.

Prevention: Certificate-renewal changes must update every server.xml that uses the old ring before the ring is deleted.

Explain it in 3 minutes: The z/OS Connect server crashed and System Automation restarted it twice, but both restarts failed with BAQ7004E because the key ring in server.xml no longer existed. The certificate team had deleted the expired 2026 ring, but nobody updated the server config to use the 2027 ring. Automation correctly stopped after its restart limit and paged me, because restarting can't fix a configuration problem. I checked the syslog, compared the RACF key rings with server.xml, pointed the server at the 2027 ring, reset the resource in automation so the restart counter went back to zero, and started it. All resources came back UP. To prevent it, certificate changes should include a step to find and update every server that uses the old ring before deleting it.
