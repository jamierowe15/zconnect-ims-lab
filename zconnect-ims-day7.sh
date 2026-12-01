#!/usr/bin/env bash
# =============================================================================
#  zconnect-ims-day7.sh  -  Day 7 of the z/OS Connect & IMS Systems Programmer lab
#
#  Closes the remaining gaps from the posting:
#     Module A  System Automation  (policy, dependencies, message automation)
#     Module B  Parallel Sysplex   (XCF, CF structures, IMS data sharing,
#                                   Sysplex Distributor + dynamic VIPA)
#     Module C  Db2 for z/OS       (threads, locks, -911, EXPLAIN, RUNSTATS, REBIND)
#     Module D  HLASM / Assembler  (real program for Z Xplore + S0C7 dump reading)
#
#  Self-executing: run it with no arguments and it builds Day 7 into your repo
#  (new branch, files, self-test, commit, and a pull request if gh is set up).
#
#  Usage:   bash zconnect-ims-day7.sh            build (first run) / status
#           bash zconnect-ims-day7.sh help       all commands
# =============================================================================
set -uo pipefail

VERSION="1.2.0"
SCRIPT_NAME="zconnect-ims-day7.sh"
SCRIPT_PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(dirname "$SCRIPT_PATH")"
D7="$SCRIPT_DIR/day7"          # committed lab content
L="$D7/live"                   # runtime state + editable configs (git-ignored)
BRANCH="day7-sysauto-sysplex-db2-asm"
ZX_HLQ="${ZX_USER:-Z67944}"    # your IBM Z Xplore user ID
SELFTEST="${SELFTEST:-0}"

# ---- paths -------------------------------------------------------------------
SA_POL="$D7/sa/policy.txt";   SA_AT="$D7/sa/autotable.txt"; SA_SET="$D7/sa/settings.txt"
SA_ST="$L/sa.state";          KEYR="$L/racf.keyrings";       ZXML="$L/config/zcee/server.xml"
PS="$L/plex.state";           TCFG="$L/config/tcpip";        TACT="$L/tcpip-active"
DS="$L/db2.state";            DT="$L/db2.threads"
ADATA="$L/asm/LOANS.data";    ADUMP="$L/asm/SYSUDUMP.txt";   AS="$L/asm.state"
DR="$L/drill.state";          SYSLOG="$L/syslog.txt";        PAGES="$L/pages.log"

# ---- output helpers ------------------------------------------------------------
if [ -t 1 ]; then G=$'\e[32m'; R=$'\e[31m'; Y=$'\e[33m'; B=$'\e[1m'; C=$'\e[36m'; N=$'\e[0m'
else G=""; R=""; Y=""; B=""; C=""; N=""; fi
pass(){ printf '  %sPASS%s  %s\n' "$G" "$N" "$*"; }
warn(){ printf '  %sWARN%s  %s\n' "$Y" "$N" "$*"; }
bad(){  printf '  %sFAIL%s  %s\n' "$R" "$N" "$*"; }
hdr(){  printf '\n%s== %s ==%s\n' "$B" "$*" "$N"; }
die(){  printf '%sERROR%s %s\n' "$R" "$N" "$*" >&2; exit 1; }
now(){  date '+%Y-%m-%d %H:%M:%S'; }
syslog(){ mkdir -p "$L"; echo "$(now) $*" >> "$SYSLOG"; }

kv_get(){ [ -f "$1" ] && awk -v k="$2" 'index($0,k"=")==1{print substr($0,length(k)+2); exit}' "$1"; }
kv_set(){ local f=$1 k=$2 v=$3; touch "$f"
  awk -v k="$k" -v v="$v" 'BEGIN{d=0} index($0,k"=")==1{print k"="v; d=1; next} {print} END{if(!d)print k"="v}' "$f" > "$f.tmp" && mv "$f.tmp" "$f"; }

need_lab(){ [ -f "$SA_POL" ] || die "Day 7 isn't built in $SCRIPT_DIR. Run: bash $SCRIPT_NAME build   (or cd into your repo first)"
            [ -f "$SA_ST" ] || init_state all; }

# =============================================================================
#  STATE INITIALISATION (healthy baseline)
# =============================================================================
init_sa(){
  mkdir -p "$L/config/zcee"
  cat > "$SA_ST" <<'EOF'
IRLM     UP 0
TCPIP    UP 0
DB2P     UP 0
IMSP     UP 0
IMSMPP1  UP 0
IMSMPP2  UP 0
MQP1     UP 0
CICSP1   UP 0
ZCEESRV  UP 0
EOF
  cat > "$KEYR" <<'EOF'
# RACDCERT LISTRING (simulated)
# OWNER/RING               CERTIFICATE       EXPIRES
ZCEESRV/ZCEE.RING.2026     ZCEE.CERT.2026    2026-12-01
ZCEESRV/ZCEE.RING.2027     ZCEE.CERT.2027    2027-11-30
EOF
  cat > "$ZXML" <<'EOF'
<server description="z/OS Connect server ZCEESRV (simulated excerpt)">
  <featureManager>
    <feature>zosconnect:zosConnect-2.0</feature>
    <feature>zosconnect:imsmobile-2.0</feature>
  </featureManager>
  <httpEndpoint id="defaultHttpEndpoint" host="*" httpPort="-1" httpsPort="9443"/>
  <keyStore id="defaultKeyStore" location="safkeyring://ZCEESRV/ZCEE.RING.2026"
            type="JCERACFKS" password="password" fileBased="false" readOnly="true"/>
  <ssl id="defaultSSLConfig" keyStoreRef="defaultKeyStore"/>
  <zosconnect_zosConnectAPIs location="/var/zcee/apis"/>
</server>
EOF
}

init_plex(){
  mkdir -p "$TCFG" "$TACT"
  cat > "$PS" <<'EOF'
SYSA=ACTIVE
SYSB=ACTIVE
REPLY=
RETAINED=0
LAST_ROUTE=
EOF
  cat > "$TCFG/SYSA.profile" <<'EOF'
; TCP/IP PROFILE - SYSA (simulated excerpt)
VIPADYNAMIC
  VIPADEFINE 255.255.255.0 10.1.1.100
  VIPADISTRIBUTE DEFINE 10.1.1.100 PORT 9443 DESTIP ALL
ENDVIPADYNAMIC
EOF
  cat > "$TCFG/SYSB.profile" <<'EOF'
; TCP/IP PROFILE - SYSB (simulated excerpt)
VIPADYNAMIC
  VIPABACKUP 100 10.1.1.100
ENDVIPADYNAMIC
EOF
  cp "$TCFG/SYSA.profile" "$TACT/SYSA.active"; cp "$TCFG/SYSB.profile" "$TACT/SYSB.active"
}

init_db2(){
  cat > "$DS" <<'EOF'
STATS=CURRENT
ACCESS=I
LAST_API=
EOF
  cat > "$DT" <<'EOF'
101 ZCEESRV ZCEESRV ZCEEPLAN S  LOANDB.LOANTS 0
205 CICSP1  CICSUSR CICSPLAN IS LOANDB.LOANTS 0
EOF
}

init_asm(){
  mkdir -p "$L/asm"
  cat > "$ADATA" <<'EOF'
LN0000010125000
LN0000020087550
LN0000030012345
LN0000040250000
LN0000050043210
EOF
  rm -f "$ADUMP"
  printf 'RC=\nANSWER_OK=0\n' > "$AS"
}

init_state(){
  mkdir -p "$L"
  case "${1:-all}" in
    sa) init_sa ;; plex) init_plex ;; db2) init_db2 ;; asm) init_asm ;;
    all) init_sa; init_plex; init_db2; init_asm; : > "$SYSLOG"; : > "$PAGES"; : > "$DR"
         syslog "IPL COMPLETE - lab baseline loaded (all resources healthy)" ;;
  esac
}

# =============================================================================
#  MODULE A - SYSTEM AUTOMATION (simulated SA z/OS)
# =============================================================================
sa_get(){      awk -v n="$1" '$1==n{print $2}' "$SA_ST"; }
sa_restarts(){ awk -v n="$1" '$1==n{print $3}' "$SA_ST"; }
sa_set(){      awk -v n="$1" -v s="$2" -v r="${3:-}" '$1==n{$2=s; if(r!="")$3=r} {print}' "$SA_ST" > "$SA_ST.tmp" && mv "$SA_ST.tmp" "$SA_ST"; }
sa_deps(){     awk -v n="$1" '!/^#/ && $1==n{print $3}' "$SA_POL" | tr ',' ' ' | sed 's/^-$//'; }
sa_dependents(){ awk -v n="$1" '!/^#/ && NF>=3{k=split($3,d,","); for(i=1;i<=k;i++) if(d[i]==n) print $1}' "$SA_POL"; }

sa_precheck(){
  case "$1" in
    ZCEESRV)
      local ring; ring=$(grep -o 'safkeyring://[^"]*' "$ZXML" | head -1 | sed 's#safkeyring://##')
      if ! awk -v r="$ring" '$1==r{f=1} END{exit !f}' "$KEYR"; then
        syslog "BAQ7004E(sim) ZCEESRV keystore safkeyring://$ring could not be loaded - RACF key ring not found"
        return 1
      fi ;;
  esac
  return 0
}

sa_start(){
  local n=$1 st d; st=$(sa_get "$n")
  [ -z "$st" ] && { echo "  INGREQ: unknown resource $n"; return 1; }
  [ "$st" = UP ] && return 0
  if [ "$st" = PROBLEM ]; then echo "  INGREQ: $n is in PROBLEM state - fix the cause, then: sa reset $n"; return 1; fi
  for d in $(sa_deps "$n"); do
    sa_start "$d" || { echo "  INGREQ: $n not started - dependency $d unavailable"; return 1; }
  done
  if sa_precheck "$n"; then
    sa_set "$n" UP; syslog "AOF571I(sim) $n AVAILABLE - start complete"; echo "  $n -> UP"; return 0
  else
    sa_set "$n" DOWN; syslog "AOF572E(sim) $n START FAILED - see preceding messages"; echo "  $n -> START FAILED (run: sa log)"; return 1
  fi
}

sa_stop(){
  local n=$1 d
  for d in $(sa_dependents "$n"); do [ "$(sa_get "$d")" = UP ] && sa_stop "$d"; done
  sa_set "$n" DOWN; syslog "AOF573I(sim) $n STOPPED by INGREQ"; echo "  $n -> DOWN"
}

sa_automate(){   # message-driven automation with restart limit
  local msg=$1 n=$2 action limit r
  action=$(awk -v m="$msg" '!/^#/ && $1==m{print $3}' "$SA_AT")
  syslog "$msg $n ENDED ABNORMALLY"
  [ -z "$action" ] && { syslog "AUTO  no automation table entry for $msg - message not trapped"; return 1; }
  limit=$(kv_get "$SA_SET" RESTART_LIMIT); limit=${limit:-2}
  while :; do
    r=$(sa_restarts "$n")
    if [ "$r" -ge "$limit" ]; then
      sa_set "$n" PROBLEM
      syslog "AOF580E(sim) $n exceeded restart limit ($limit) - status PROBLEM, automation stopped, on-call paged"
      echo "$(now) PAGE sev2 $n in PROBLEM after $limit automated restarts - on-call systems programmer please investigate" >> "$PAGES"
      return 1
    fi
    sa_set "$n" DOWN "$((r+1))"
    syslog "AUTO  $msg trapped -> $action $n (attempt $((r+1)) of $limit)"
    if sa_start "$n" >/dev/null; then syslog "AUTO  $n recovered by automation"; return 0; fi
  done
}

cmd_sa(){
  need_lab
  case "${1:-list}" in
    list)  printf '%-9s %-7s %-8s %-8s %s\n' RESOURCE TYPE STATUS RESTARTS DEPENDS_ON
           awk 'NR==FNR{st[$1]=$2; rs[$1]=$3; next} !/^#/ && NF>=3{printf "%-9s %-7s %-8s %-8s %s\n",$1,$2,st[$1],rs[$1],$3}' "$SA_ST" "$SA_POL" \
             | sed -e "s/ PROBLEM / ${R}PROBLEM${N} /" -e "s/ DOWN / ${Y}DOWN${N} /" ;;
    start) [ -n "${2:-}" ] || die "usage: sa start RESOURCE"; syslog "INGREQ $2 REQ=START"; sa_start "$2" ;;
    stop)  [ -n "${2:-}" ] || die "usage: sa stop RESOURCE";  syslog "INGREQ $2 REQ=STOP";  sa_stop "$2" ;;
    reset) [ -n "${2:-}" ] || die "usage: sa reset RESOURCE"
           [ -n "$(sa_get "$2")" ] || die "unknown resource $2"
           sa_set "$2" DOWN 0; syslog "INGREQ RESET $2 - status cleared, restart counter = 0"; echo "  $2 reset (DOWN, restarts 0). Now: sa start $2" ;;
    log)   tail -n "${2:-25}" "$SYSLOG" ;;
    policy) cat "$SA_POL"; echo; cat "$SA_SET" ;;
    table) cat "$SA_AT" ;;
    pages) [ -s "$PAGES" ] && cat "$PAGES" || echo "  (no pages)" ;;
    *) echo "sa list | start R | stop R | reset R | log [n] | policy | table | pages" ;;
  esac
}

cmd_racf(){
  need_lab
  case "${1:-keyrings}" in
    keyrings) cat "$KEYR" ;;
    *) echo "racf keyrings" ;;
  esac
}

# =============================================================================
#  MODULE B - PARALLEL SYSPLEX (simulated 2-way sysplex PLEXP1)
# =============================================================================
vipa_owner(){
  local a b; a=$(kv_get "$PS" SYSA); b=$(kv_get "$PS" SYSB)
  if [ "$a" = ACTIVE ] && grep -q 'VIPADEFINE.*10\.1\.1\.100' "$TACT/SYSA.active"; then echo SYSA
  elif [ "$a" = PARTITIONED ] && [ "$b" = ACTIVE ] && grep -Eq '^[[:space:]]*VIPABACKUP[[:space:]]+[0-9]+[[:space:]]+10\.1\.1\.100' "$TACT/SYSB.active"; then echo SYSB
  else echo NONE; fi
}

cmd_plex(){
  need_lab
  local a b
  a=$(kv_get "$PS" SYSA); b=$(kv_get "$PS" SYSB)
  case "${1:-}" in
    d|display)
      case "${2:-xcf}" in
        xcf)  echo "IXC334I(sim) DISPLAY XCF - SYSPLEX PLEXP1"
              printf '  %-6s %-12s %s\n' SYSTEM STATUS NOTE
              printf '  %-6s %-12s %s\n' SYSA "$a" "$( [ "$a" = FAILED ] && echo 'status update missing - partitioning pending (see: plex d r)')"
              printf '  %-6s %-12s %s\n' SYSB "$b" ""
              echo "  XCF groups: IMSPLEX1 (IMSA,IMSB)  DXRGROUP (IRLA,IRLB)  EZBTCPCS (SYSA,SYSB)  DSNDB0G (DB2A,DB2B)" ;;
        cf)   echo "IXC360I(sim) DISPLAY XCF,STRUCTURE"
              printf '  %-16s %-5s %-9s %s\n' STRUCTURE CF MODE USED-BY
              printf '  %-16s %-5s %-9s %s\n' IRLMLOCK1 CF01 DUPLEXED "IRLM lock table (IMS data sharing)"
              printf '  %-16s %-5s %-9s %s\n' IMSOSAM01 CF02 SIMPLEX "IMS OSAM buffer cache"
              printf '  %-16s %-5s %-9s %s\n' IMSVSAM01 CF02 SIMPLEX "IMS VSAM buffer invalidation"
              printf '  %-16s %-5s %-9s %s\n' IMSMSGQ01 CF01 DUPLEXED "IMS shared message queues"
              printf '  %-16s %-5s %-9s %s\n' DSNDB0G_LOCK1 CF02 DUPLEXED "Db2 data sharing locks"
              printf '  %-16s %-5s %-9s %s\n' EZBDVIPA CF01 SIMPLEX "Sysplex-wide dynamic VIPA" ;;
        vipa) local o; o=$(vipa_owner)
              echo "EZD0101I(sim) NETSTAT VIPADYN"
              printf '  %-12s %-9s %-6s %s\n' IPADDR STATUS OWNER DISTRIBUTION
              if [ "$o" = NONE ]; then printf '  %-12s %s%-9s%s %-6s %s\n' 10.1.1.100 "$R" UNAVAIL "$N" "-" "no active stack owns or backs up this VIPA"
              else printf '  %-12s %-9s %-6s %s\n' 10.1.1.100 ACTIVE "$o" "$( [ "$o" = SYSA ] && [ "$b" = ACTIVE ] && echo 'DIST -> SYSA,SYSB' || echo "DEST -> $o only")"; fi
              echo "  Active profiles: $TACT/  (edit copies in $TCFG/ then: plex obey SYSx)" ;;
        r)    local rp; rp=$(kv_get "$PS" REPLY)
              if [ -n "$rp" ]; then echo "IEE112I(sim) OUTSTANDING REPLIES"
                echo "  $rp  SYSA LAST OPERATIVE AT 02:47:11. REPLY DOWN AFTER SYSTEM RESET, OR INTERVAL=SSSSS TO SET A REPROMPT TIME."
              else echo "  IEE112I(sim) NO OUTSTANDING REPLIES"; fi ;;
        locks) echo "DXR(sim) IRLM RETAINED LOCKS"
              echo "  Retained locks held for failed IMSA: $(kv_get "$PS" RETAINED)"
              echo "  (retained locks protect data updated by a failed member until it is backed out)" ;;
        *) echo "plex d xcf | cf | vipa | r | locks" ;;
      esac ;;
    reply)
      local rp; rp=$(kv_get "$PS" REPLY)
      [ -n "$rp" ] && [ "${2:-}" = "$rp" ] || { echo "  no outstanding reply $2 (try: plex d r)"; return 1; }
      case "${3:-}" in
        DOWN|down)
          kv_set "$PS" SYSA PARTITIONED; kv_set "$PS" REPLY ""
          syslog "IXC105I(sim) SYSPLEX PARTITIONING HAS COMPLETED FOR SYSA"
          syslog "DFS(sim) IMSB peer recovery: in-flight work for IMSA backed out, retained locks released"
          kv_set "$PS" RETAINED 0
          echo "  SYSA removed from sysplex. IMSB backed out IMSA in-flight work; retained locks released." ;;
        INTERVAL=*) syslog "IXC402D re-prompt interval set"; echo "  Re-prompt set. SYSA is still not partitioned." ;;
        *) echo "  usage: plex reply $rp DOWN   (only after the LPAR has been SYSTEM RESET)" ;;
      esac ;;
    obey)
      local s="${2:-}"; [ "$s" = SYSA ] || [ "$s" = SYSB ] || die "usage: plex obey SYSA|SYSB"
      [ "$(kv_get "$PS" "$s")" = ACTIVE ] || { echo "  $s is not active"; return 1; }
      cp "$TCFG/$s.profile" "$TACT/$s.active"
      syslog "EZZ0060I(sim) PROCESSING COMMAND: VARY TCPIP,TCPIP$s,OBEYFILE - profile reloaded"
      echo "  OBEYFILE applied on $s. VIPA owner now: $(vipa_owner)" ;;
    route)
      local n=${2:-20} i ok=0 fl=0 o ret sa=0 sb=0; o=$(vipa_owner); ret=$(kv_get "$PS" RETAINED)
      for ((i=1;i<=n;i++)); do
        if [ "$o" = NONE ]; then fl=$((fl+1)); continue; fi
        if [ "$ret" -gt 0 ] && [ $((i%4)) -eq 0 ]; then fl=$((fl+1)); continue; fi
        ok=$((ok+1))
        if [ "$o" = SYSA ] && [ "$b" = ACTIVE ] && [ $((i%2)) -eq 0 ]; then sb=$((sb+1)); elif [ "$o" = SYSA ]; then sa=$((sa+1)); else sb=$((sb+1)); fi
      done
      local pct=$(( ok*100/n ))
      echo "  Sent $n GET https://10.1.1.100:9443/loans/1001 -> OK $ok  FAILED $fl  (${pct}%)   served by SYSA:$sa SYSB:$sb"
      [ "$o" = NONE ] && echo "  failures: connect timed out - no TCP/IP stack owns VIPA 10.1.1.100"
      [ "$o" != NONE ] && [ "$ret" -gt 0 ] && echo "  failures: IMS status BA - data unavailable (retained lock held by failed IMSA)"
      kv_set "$PS" LAST_ROUTE "$pct"; syslog "ROUTE TEST $n requests ${pct}% success" ;;
    ipl)
      [ "${2:-}" = SYSA ] || die "usage: plex ipl SYSA"
      [ "$a" = PARTITIONED ] || { echo "  SYSA must be partitioned before it can rejoin"; return 1; }
      kv_set "$PS" SYSA ACTIVE; cp "$TCFG/SYSA.profile" "$TACT/SYSA.active"
      syslog "IXC(sim) SYSA joined sysplex PLEXP1; IMSA, IRLA, DB2A restarted"; echo "  SYSA re-IPLed and rejoined. VIPA owner: $(vipa_owner)" ;;
    *) echo "plex d xcf|cf|vipa|r|locks  |  plex reply ID DOWN  |  plex obey SYSx  |  plex route [n]  |  plex ipl SYSA" ;;
  esac
}

# =============================================================================
#  MODULE C - DB2 FOR z/OS (simulated subsystem DB2P)
# =============================================================================
db2_xholder(){ awk '$5=="X" && $2!="ZCEESRV"{print $1; exit}' "$DT"; }

cmd_db2(){
  need_lab
  local acc st; acc=$(kv_get "$DS" ACCESS); st=$(kv_get "$DS" STATS)
  case "${1:-}" in
    display)
      case "${2:-thread}" in
        thread) echo "DSNV401I(sim) -DB2P DISPLAY THREAD(*) REPORT FOLLOWS"
                printf '  %-8s %-8s %-8s %-8s %s\n' TOKEN NAME AUTHID PLAN "AGE(min)"
                awk '{printf "  %-8s %-8s %-8s %-8s %s\n",$1,$2,$3,$4,$7}' "$DT" ;;
        locks)  echo "DSNT396I(sim) -DB2P DISPLAY DATABASE(LOANDB) SPACENAM(*) LOCKS"
                printf '  %-8s %-6s %-8s %-6s %s\n' NAME TOKEN CONNID LOCK INFO
                awk '{split($6,o,"."); info=($5=="X" && $7>5)?"held "$7" min, no COMMIT":"" ; printf "  %-8s %-6s %-8s %-6s %s\n",o[2],$1,$2,"H-"$5,info}' "$DT" ;;
        *) echo "db2 display thread | locks" ;;
      esac ;;
    cancel)
      [ -n "${2:-}" ] || die "usage: db2 cancel TOKEN"
      awk -v t="$2" '$1==t{f=1} END{exit !f}' "$DT" || { echo "  DSNV402I no thread with token $2"; return 1; }
      local nm; nm=$(awk -v t="$2" '$1==t{print $2}' "$DT")
      awk -v t="$2" '$1!=t' "$DT" > "$DT.tmp" && mv "$DT.tmp" "$DT"
      syslog "DSNV426I(sim) -DB2P THREAD $2 ($nm) HAS BEEN CANCELED - uncommitted work rolled back"
      echo "  -CANCEL THREAD($2): $nm canceled, its uncommitted updates rolled back and locks released." ;;
    api)
      local res
      if [ -n "$(db2_xholder)" ]; then res="HTTP 500  SQLCODE=-911 SQLSTATE=40001 REASON 00C9008E (timeout waiting for lock on LOANDB.LOANTS)"; kv_set "$DS" LAST_API FAIL
      elif [ "$acc" = R ]; then res="HTTP 200  2,412 ms   (SLA 200 ms)"; kv_set "$DS" LAST_API SLOW
      else res="HTTP 200  8 ms"; kv_set "$DS" LAST_API OK; fi
      echo "  GET /loans/1001 -> $res"; syslog "API TEST GET /loans/1001 $res" ;;
    explain)
      echo "  PLAN_TABLE (simulated) for package ZCEEPKG, QUERYNO 1:"
      echo "    SELECT * FROM LOANS WHERE LOAN_ID = ?"
      if [ "$acc" = I ]; then echo "    TNAME=LOANS  ACCESSTYPE=I  ACCESSNAME=LOANIX1  MATCHCOLS=1  PREFETCH=-   (index lookup)"
      else echo "    TNAME=LOANS  ACCESSTYPE=R  ACCESSNAME=-        MATCHCOLS=0  PREFETCH=S   (table space scan)"; fi ;;
    catalog)
      echo "  SYSIBM.SYSTABLES / SYSINDEXES (simulated) for LOANS:"
      if [ "$st" = CURRENT ]; then echo "    CARDF=1,250,000  NPAGES=41,700   LOANIX1 FULLKEYCARDF=1,250,000   STATSTIME=$(date '+%Y-%m-%d')"
      else echo "    CARDF=-1  NPAGES=-1   LOANIX1 FULLKEYCARDF=-1   STATSTIME=0001-01-01   (no statistics since last LOAD REPLACE)"; fi ;;
    runstats)
      kv_set "$DS" STATS CURRENT; syslog "DSNU(sim) RUNSTATS TABLESPACE LOANDB.LOANTS TABLE(ALL) INDEX(ALL) - complete"
      echo "  RUNSTATS LOANDB.LOANTS complete. (Existing packages still use their old access path until REBIND.)" ;;
    rebind)
      if [ "$st" = CURRENT ]; then kv_set "$DS" ACCESS I; else kv_set "$DS" ACCESS R; fi
      syslog "DSNT254I(sim) REBIND PACKAGE(ZCEECOLL.ZCEEPKG) successful"
      echo "  REBIND PACKAGE(ZCEECOLL.ZCEEPKG) done. Check: db2 explain" ;;
    *) echo "db2 display thread|locks | cancel TOKEN | api | explain | catalog | runstats | rebind" ;;
  esac
}

# =============================================================================
#  MODULE D - HLASM (simulated run of LOANCALC + dump; real run on Z Xplore)
# =============================================================================
asm_packed_hex(){  # approximate PACK result of a 7-char zoned field
  local f="$1" i c h=""
  for ((i=0;i<6;i++)); do c=${f:i:1}; case "$c" in [0-9]) h+=$c;; " ") h+=0;; *) h+=F;; esac; done
  c=${f:6:1}; case "$c" in [0-9]) h+="${c}F";; " ") h+="04";; *) h+="?C";; esac
  echo "$h"
}

asm_run(){
  local i=0 line id amt total=0 badn="" badline=""
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}; [ -z "$line" ] && continue; i=$((i+1))
    amt="${line:8:7}"; while [ ${#amt} -lt 7 ]; do amt+=" "; done
    if [[ ! "$amt" =~ ^[0-9]{7}$ ]]; then badn=$i; badline=$line; break; fi
    total=$(( total + 10#$amt ))
  done < "$ADATA"
  if [ -n "$badn" ]; then
    local bamt="${badline:8:7}"; while [ ${#bamt} -lt 7 ]; do bamt+=" "; done
    local pt; pt=$(printf '%011d' "$total")C
    cat > "$ADUMP" <<EOF
 SYSUDUMP (SIMULATED)   JOB LNTOTAL   STEP GO   PROGRAM LOANCALC   $(now)

 COMPLETION CODE  SYSTEM = 0C7   REASON = 00000007

 PSW AT ENTRY TO ABEND   078D0000 00007040   ILC 6   INTC 0007

 LOAD MODULE  LOANCALC   ENTRY POINT 00007000   LENGTH 00000180   AMODE 24

 REGS AT ENTRY TO ABEND
   R0  00000000   R1  000070F8   R2  000070A0   R3  00000000
   R4  00000000   R5  00000000   R6  00000000   R7  00000000
   R8  00000000   R9  00000000   R10 00000000   R11 00000000
   R12 00007006   R13 000070A0   R14 00007034   R15 00000000

 STORAGE (selected fields - offsets are from the LOANCALC listing)
   INREC   +0000  '${badline:0:8}${bamt}'   (record $badn read by the last GET)
   PAMT    $(asm_packed_hex "$bamt")
   PTOTAL  $pt
   PCOUNT  $(printf '%05d' $((badn-1)))C
EOF
    printf 'RC=S0C7\nANSWER_OK=%s\n' "$(kv_get "$AS" ANSWER_OK)" > "$AS"
    syslog "IEA995I(sim) SYMPTOM DUMP OUTPUT  SYSTEM COMPLETION CODE=0C7  JOB LNTOTAL  PSW 078D0000 00007040 ILC 6 INTC 07"
    echo "  IEA995I SYMPTOM DUMP OUTPUT - SYSTEM COMPLETION CODE=0C7"
    echo "  PSW AT TIME OF ERROR 078D0000 00007040  ILC 6  INTC 07"
    echo "  Dump written to: $ADUMP"
    return 1
  fi
  printf 'RC=0\nANSWER_OK=%s\nTOTAL=%s\n' "$(kv_get "$AS" ANSWER_OK)" "$total" > "$AS"
  syslog "LNTOTAL ENDED RC=0000"
  printf '  LNTOTAL RC=0000   TOTAL LOANS %011d   (%d records)\n' "$total" "$i"
}

cmd_asm(){
  need_lab
  case "${1:-}" in
    run)     asm_run ;;
    dump)    [ -f "$ADUMP" ] && cat "$ADUMP" || echo "  no dump (run: asm run)" ;;
    listing) cat "$D7/asm/LISTING.txt" ;;
    source)  cat "$D7/asm/LOANCALC.asm" ;;
    data)    cat -A "$ADATA" 2>/dev/null | sed 's/\$$/|/' || cat "$ADATA"; echo "  (| marks end of record - spaces before it are real blanks)"; echo "  edit: $ADATA" ;;
    answer)
      local off="${2:-}" rec="${3:-}"; off=$(echo "$off" | tr 'a-f' 'A-F' | sed 's/^0X//; s/^0*//')
      if [ "$off" = 3A ] && [ "$(echo "$rec" | tr 'a-z' 'A-Z')" = LN000003 ]; then
        kv_set "$AS" ANSWER_OK 1; echo "  ${G}Correct.${N} Offset 00003A = AP PTOTAL,PAMT. Record LN000003 has a left-justified amount; the trailing blank became sign nibble X'4', which is not a valid packed sign."
      else echo "  Not quite. Hint: failing instruction = PSW address - ILC - load point; the record is in INREC."; return 1; fi ;;
    *) echo "asm run | dump | listing | source | data | answer OFFSET RECORD-ID" ;;
  esac
}

# =============================================================================
#  DRILLS 12-15
# =============================================================================
inject_12(){
  grep -v 'ZCEE.RING.2026' "$KEYR" > "$KEYR.tmp" && mv "$KEYR.tmp" "$KEYR"
  syslog "RACF(sim) CHG0042311: RACDCERT DELRING(ZCEE.RING.2026) ID(ZCEESRV) - expired ring removed by certificate team"
  sa_set ZCEESRV DOWN 0
  sa_automate BAQ0099E ZCEESRV >/dev/null
}
inject_13(){
  grep -v 'VIPABACKUP' "$TCFG/SYSB.profile" > "$TCFG/SYSB.tmp" && mv "$TCFG/SYSB.tmp" "$TCFG/SYSB.profile"
  cp "$TCFG/SYSB.profile" "$TACT/SYSB.active"
  syslog "EZZ0060I(sim) CHG0041980 SYSB TCPIP profile clean-up applied (OBEYFILE)"
  kv_set "$PS" SYSA FAILED; kv_set "$PS" REPLY IXC402D; kv_set "$PS" RETAINED 37
  syslog "IXC402D(sim) SYSA LAST OPERATIVE AT 02:47:11. REPLY DOWN AFTER SYSTEM RESET, OR INTERVAL=SSSSS TO SET A REPROMPT TIME."
  syslog "DXR(sim) IRLB: 37 retained locks held for failed member IRLA"
}
inject_14(){
  echo "311 LNBATCH BATCHID LNPLAN X  LOANDB.LOANTS 42" >> "$DT"
  kv_set "$DS" STATS STALE; kv_set "$DS" ACCESS R
  syslog "DSNU(sim) LOAD REPLACE LOANDB.LOANTS by LNBATCH01 complete - no inline statistics"
  syslog "DSNT254I(sim) AUTOREBIND PACKAGE(ZCEECOLL.ZCEEPKG) after LOAD"
}
inject_15(){
  awk 'NR==3{print "LN00000312345  "; next} {print}' "$ADATA" > "$ADATA.tmp" && mv "$ADATA.tmp" "$ADATA"
  asm_run >/dev/null
}

ticket(){
  case "$1" in
    12) cat <<'EOF'
 INC0047712  sev2   03:14
 Mobile banking team: every /loans API call fails with "connection refused" since ~03:10.
 Pager: "ZCEESRV in PROBLEM after 2 automated restarts".
 Your job: restore the z/OS Connect server and leave automation in a clean state.
 Tools: sa list | sa log | sa pages | racf keyrings | edit day7/live/config/zcee/server.xml
EOF
;;
    13) cat <<'EOF'
 INC0047730  sev1   02:52
 SYSA check-stopped at 02:47. Hardware team CONFIRMS a SYSTEM RESET of the SYSA LPAR was done at 02:50.
 Loans API (https://10.1.1.100:9443) is failing for all clients even though SYSB is up.
 Your job: get SYSB carrying all API traffic with no IMS data errors.
 Tools: plex d xcf | d r | d vipa | d locks | plex reply | plex obey | plex route
        edit day7/live/config/tcpip/SYSB.profile
EOF
;;
    14) cat <<'EOF'
 INC0047745  sev3   09:05
 Loans API developer: GET /loans/{id} sometimes returns HTTP 500 with SQLCODE -911.
 When it does work it takes over 2 seconds (SLA is 200 ms). Nothing in the API changed.
 Your job: fix both problems and tell the developer what happened.
 Tools: db2 api | display thread | display locks | cancel | explain | catalog | runstats | rebind
EOF
;;
    15) cat <<'EOF'
 INC0047760  sev3   01:40
 Nightly job LNTOTAL (program LOANCALC) abended S0C7.
 Batch ops need the failing instruction offset and the bad record before they rerun.
 Your job: find both, report them with "asm answer", fix the data, rerun to RC=0.
 Tools: asm dump | asm listing | asm data | asm answer | asm run  (edit day7/live/asm/LOANS.data)
EOF
;;
  esac
}

hint(){
  case "$1-$2" in
    12-1) echo "Start with 'sa list' and 'sa log'. Automation restarted ZCEESRV twice - why did both restarts fail the same way?" ;;
    12-2) echo "Automation can't fix a configuration problem. Read the BAQ7004E message, then compare 'racf keyrings' with the keyStore line in server.xml." ;;
    12-3) echo "Point server.xml at the ring that still exists (ZCEE.RING.2027), then 'sa reset ZCEESRV' to clear PROBLEM and 'sa start ZCEESRV'." ;;
    13-1) echo "'plex d r' - something is waiting for an operator. The ticket says the LPAR was SYSTEM RESET, so it is safe to answer." ;;
    13-2) echo "After partitioning, 'plex d vipa'. Which stack is supposed to back up 10.1.1.100? Compare SYSA.profile and SYSB.profile, and check the syslog for a recent change." ;;
    13-3) echo "Add 'VIPABACKUP 100 10.1.1.100' inside SYSB's VIPADYNAMIC block, 'plex obey SYSB', then 'plex route 20'." ;;
    14-1) echo "-911 with reason 00C9008E is a lock timeout. 'db2 display locks' - who holds an X lock on LOANTS, and for how long?" ;;
    14-2) echo "'db2 cancel <token>' for the batch thread (and tell the batch team to COMMIT more often). Then retry 'db2 api' - is it fast now? If not, 'db2 explain'." ;;
    14-3) echo "ACCESSTYPE=R is a table space scan. 'db2 catalog' shows stats are missing after the LOAD. Run 'db2 runstats', THEN 'db2 rebind', then 'db2 api'." ;;
    15-1) echo "Open 'asm dump'. Failing instruction address = PSW address - ILC (6). Subtract the load point (entry point) to get the offset." ;;
    15-2) echo "Look that offset up in 'asm listing'. Which two fields does the instruction use? Then look at INREC and PAMT in the dump." ;;
    15-3) echo "00007040 - 6 - 00007000 = 00003A = AP PTOTAL,PAMT. The amount in LN000003 is left-justified, so the last byte is a blank -> sign X'4'. Make it 0012345, 'asm answer 3A LN000003', 'asm run'." ;;
    *) echo "No more hints." ;;
  esac
}

since_mark(){ local m; m=$(kv_get "$DR" MARK); m=${m:-0}; tail -n +"$((m+1))" "$SYSLOG"; }

check_12(){ local rc=0 ring
  ring=$(grep -o 'safkeyring://[^"]*' "$ZXML" | head -1 | sed 's#safkeyring://##')
  awk -v r="$ring" '$1==r{f=1} END{exit !f}' "$KEYR" && pass "server.xml points at an existing key ring ($ring)" || { bad "server.xml key ring $ring does not exist"; rc=1; }
  [ "$(sa_get ZCEESRV)" = UP ] && pass "ZCEESRV is UP" || { bad "ZCEESRV is $(sa_get ZCEESRV)"; rc=1; }
  [ -z "$(awk '$2!="UP"' "$SA_ST")" ] && pass "all automated resources UP" || { bad "some resources not UP (sa list)"; rc=1; }
  since_mark | grep -q "INGREQ RESET ZCEESRV" && pass "PROBLEM status cleared with INGREQ RESET (automation re-armed)" || { bad "automation not re-armed: use 'sa reset ZCEESRV'"; rc=1; }
  [ "$(sa_restarts ZCEESRV)" = 0 ] && pass "restart counter is 0" || { bad "restart counter not 0"; rc=1; }
  return $rc; }
check_13(){ local rc=0
  [ "$(kv_get "$PS" SYSA)" = PARTITIONED ] && pass "SYSA partitioned out of the sysplex" || { bad "SYSA is $(kv_get "$PS" SYSA) - not partitioned"; rc=1; }
  [ "$(kv_get "$PS" RETAINED)" = 0 ] && pass "no retained IMS locks" || { bad "$(kv_get "$PS" RETAINED) retained locks still held"; rc=1; }
  grep -Eq '^[[:space:]]*VIPABACKUP[[:space:]]+[0-9]+[[:space:]]+10\.1\.1\.100' "$TACT/SYSB.active" && pass "SYSB active profile backs up 10.1.1.100" || { bad "SYSB has no active VIPABACKUP for 10.1.1.100"; rc=1; }
  [ "$(vipa_owner)" = SYSB ] && pass "VIPA 10.1.1.100 owned by SYSB" || { bad "VIPA owner is $(vipa_owner)"; rc=1; }
  [ "$(kv_get "$PS" LAST_ROUTE)" = 100 ] && pass "last route test 100% successful" || { bad "run 'plex route 20' after fixing (needs 100%)"; rc=1; }
  return $rc; }
check_14(){ local rc=0
  [ -z "$(db2_xholder)" ] && pass "no batch thread holding X lock on LOANTS" || { bad "thread $(db2_xholder) still holds an X lock"; rc=1; }
  [ "$(kv_get "$DS" STATS)" = CURRENT ] && pass "catalog statistics current" || { bad "statistics stale"; rc=1; }
  [ "$(kv_get "$DS" ACCESS)" = I ] && pass "access path uses index LOANIX1" || { bad "access path still table space scan"; rc=1; }
  [ "$(kv_get "$DS" LAST_API)" = OK ] && pass "last API test within SLA" || { bad "run 'db2 api' after fixing (needs HTTP 200 within SLA)"; rc=1; }
  return $rc; }
check_15(){ local rc=0
  [ "$(kv_get "$AS" ANSWER_OK)" = 1 ] && pass "failing instruction and bad record identified" || { bad "not answered yet: asm answer OFFSET RECORD-ID"; rc=1; }
  [ "$(kv_get "$AS" RC)" = 0 ] && pass "LNTOTAL rerun ended RC=0" || { bad "last run RC=$(kv_get "$AS" RC) - fix data then 'asm run'"; rc=1; }
  [ "$(kv_get "$AS" TOTAL)" = 518105 ] && pass "total is correct (518105)" || { bad "total wrong or missing - amount must be 0012345"; rc=1; }
  return $rc; }

solve_12(){ sed -i 's/ZCEE.RING.2026/ZCEE.RING.2027/' "$ZXML"; cmd_sa reset ZCEESRV; cmd_sa start ZCEESRV; }
solve_13(){ cmd_plex reply IXC402D DOWN; sed -i 's/^VIPADYNAMIC$/VIPADYNAMIC\n  VIPABACKUP 100 10.1.1.100/' "$TCFG/SYSB.profile"; cmd_plex obey SYSB; cmd_plex route 20; }
solve_14(){ cmd_db2 cancel 311; cmd_db2 runstats; cmd_db2 rebind; cmd_db2 api; }
solve_15(){ sed -i '3s/.*/LN0000030012345/' "$ADATA"; cmd_asm answer 3A LN000003; asm_run; }

drill_title(){ case $1 in 12) echo "System Automation - z/OS Connect restart loop";; 13) echo "Parallel Sysplex - LPAR failure and VIPA takeover";;
                         14) echo "Db2 - lock timeout and bad access path";; 15) echo "Assembler - S0C7 dump analysis";; esac; }

cmd_drill(){
  need_lab
  local act="${1:-}" n="${2:-}"
  if [ "$act" = random ]; then n=$(( RANDOM % 4 + 12 )); act=start; fi
  [ -z "$n" ] && [ "$act" != "" ] && n=$(kv_get "$DR" ACTIVE)
  case "$act" in
    start)
      case "$n" in 12) init_sa; inject_12;; 13) init_plex; inject_13;; 14) init_db2; inject_14;; 15) init_asm; inject_15;; *) die "drills: 12 13 14 15";; esac
      : > "$DR"; kv_set "$DR" ACTIVE "$n"; kv_set "$DR" START "$(date +%s)"; kv_set "$DR" HINTS 0; kv_set "$DR" MARK "$(wc -l < "$SYSLOG" | tr -d ' ')"
      hdr "DRILL $n - $(drill_title "$n")   (30-minute target, hints: drill hint)"; ticket "$n"
      echo; echo " When you think it's fixed: bash $SCRIPT_NAME drill check" ;;
    hint)
      [ -n "$n" ] || die "no active drill"; local h; h=$(( $(kv_get "$DR" HINTS) + 1 )); kv_set "$DR" HINTS "$h"
      echo "  Hint $h: $(hint "$n" "$h")" ;;
    check)
      [ -n "$n" ] || die "no active drill (drill start N)"
      hdr "DRILL $n CHECK"
      if "check_$n"; then
        local st mins h; st=$(kv_get "$DR" START); h=$(kv_get "$DR" HINTS)
        mins=$(awk -v s="$st" -v e="$(date +%s)" 'BEGIN{printf "%.1f",(e-s)/60}')
        echo; echo "  ${G}${B}RESOLVED${N} in $mins min with $h hint(s)."
        if [ "$SELFTEST" != 1 ]; then
          mkdir -p "$D7/evidence" "$D7/incidents"
          printf 'Drill %s - %s\nResolved: %s\nTime to resolve: %s min (target 30)\nHints used: %s\nEnvironment: simulated on PC (see day7/README.md)\n' \
            "$n" "$(drill_title "$n")" "$(now)" "$mins" "$h" > "$D7/evidence/drill$n.txt"
          if [ ! -f "$D7/incidents/drill$n.md" ]; then
            printf '# Drill %s - %s\n\nSymptom: <fill in>\n\nRoot cause: <fill in>\n\nFix: <fill in>\n\nPrevention: <fill in>\n\nExplain it in 3 minutes: <fill in>\n' "$n" "$(drill_title "$n")" > "$D7/incidents/drill$n.md"
          fi
          echo "  Evidence: day7/evidence/drill$n.txt"
          echo "  Now write the incident note: day7/incidents/drill$n.md (the checklist needs every <fill in> replaced)"
        fi
        kv_set "$DR" ACTIVE ""
      else echo; echo "  Not resolved yet. Keep going, or: drill hint"; return 1; fi ;;
    reset) init_state all; echo "  Lab reset to healthy baseline." ;;
    *) echo "drill start 12|13|14|15 | drill random | drill hint | drill check | drill reset" ;;
  esac
}

# =============================================================================
#  STATUS / WATCH (Omegamon-style)
# =============================================================================
cmd_status(){
  need_lab
  hdr "DAY 7 STATUS  $(now)"
  local down prob; down=$(awk '$2=="DOWN"' "$SA_ST" | wc -l | tr -d ' '); prob=$(awk '$2=="PROBLEM"{printf "%s ",$1}' "$SA_ST")
  printf '  %-18s %s\n' "Automation" "$(awk '$2=="UP"' "$SA_ST" | wc -l | tr -d ' ') UP, $down DOWN${prob:+, ${R}PROBLEM: $prob${N}}"
  printf '  %-18s %s\n' "Sysplex PLEXP1" "SYSA $(kv_get "$PS" SYSA)  SYSB $(kv_get "$PS" SYSB)  VIPA owner $(vipa_owner)  retained locks $(kv_get "$PS" RETAINED)${N}"
  printf '  %-18s %s\n' "Db2 DB2P" "X-lock holder: $(h=$(db2_xholder); echo "${h:-none}")  access path $(kv_get "$DS" ACCESS) (I=index R=scan)  stats $(kv_get "$DS" STATS)"
  printf '  %-18s %s\n' "Batch LNTOTAL" "last RC=$(r=$(kv_get "$AS" RC); echo "${r:-not run}")"
  printf '  %-18s %s\n' "Pages" "$(wc -l < "$PAGES" | tr -d ' ')"
  local a; a=$(kv_get "$DR" ACTIVE); printf '  %-18s %s\n' "Active drill" "${a:-none}"
  echo; echo "  Recent syslog:"; tail -n 5 "$SYSLOG" | sed 's/^/    /'
}
cmd_watch(){ while :; do clear; cmd_status; echo; echo "  (refreshes every 5s - Ctrl+C to stop)"; sleep 5; done; }

# =============================================================================
#  REQUIREMENTS CHECKLIST
# =============================================================================
drill_done(){ [ -f "$D7/evidence/drill$1.txt" ] && [ -f "$D7/incidents/drill$1.md" ] && ! grep -q '<fill in>' "$D7/incidents/drill$1.md"; }
cmd_check(){
  need_lab
  local fails=0 prior=0
  git -C "$SCRIPT_DIR" rev-parse >/dev/null 2>&1 && [ -n "$(git -C "$SCRIPT_DIR" tag -l v1.1)" ] && prior=1
  item(){ # status text
    case "$1" in P) pass "$2";; W) warn "$2";; *) bad "$2"; fails=$((fails+1));; esac; }
  prior_item(){ if [ $prior = 1 ]; then item P "$1  [Days 1-6, v1.1]"; else item W "$1  [Days 1-6 - v1.1 tag not found in this repo]"; fi; }
  drill_item(){ if drill_done "$1"; then item P "$2  [drill $1 + incident note]"
                elif [ -f "$D7/evidence/drill$1.txt" ]; then item F "$2  [drill $1 passed - finish day7/incidents/drill$1.md]"
                else item F "$2  [run: drill start $1]"; fi; }

  hdr "REQUIREMENTS CHECKLIST - IMS & z/OS Connect Systems Programmer"
  echo " Key accountabilities"
  prior_item "Maintain IMS and z/OS Connect infrastructure on z/OS"
  drill_item 12 "Maintain IMS/z/OS Connect infrastructure - automated recovery"
  [ -f "$SA_POL" ] && item P "Support IMS and z/OS Connect related products (IRLM, Db2, CICS, MQ, TCP/IP in SA policy)" || item F "SA policy missing"
  drill_item 14 "Support engineers and application developers (API -911 + slow SQL)"
  prior_item "Support IMS/z/OS Connect business analysts (API design, Days 1-3)"
  if drill_done 12 && drill_done 13 && drill_done 14 && drill_done 15; then item P "7/24 on-call: 4 sev1-sev3 incidents resolved and written up"
  else item F "7/24 on-call: finish all four Day 7 drills with incident notes"; fi
  echo " Education & experience"
  prior_item "Fundamental understanding of IBM mainframe and z/OS"
  drill_item 13 "z/OS components and architecture - Parallel Sysplex, XCF, coupling facility"
  prior_item "Performance analysis (SMF/WLM model, Day 6)"
  drill_item 14 "Performance analysis - Db2 access path (EXPLAIN/RUNSTATS/REBIND)"
  prior_item "SMP/E and Omegamon (Days 4-5)"
  drill_item 12 "System Automation (policy, dependencies, message automation, restart limits)"
  drill_item 15 "Assembler (dump reading: PSW, ILC, offsets, packed decimal)"
  prior_item "COBOL (Day 2)"
  drill_item 13 "Sysplex (IMS data sharing, shared queues, partitioning)"
  prior_item "z/OS performance (Day 6)"
  drill_item 14 "Db2"
  prior_item "CICS and MQ (Day 3)"
  drill_item 13 "TCP/IP (Sysplex Distributor, dynamic VIPA takeover)"
  local notes; notes=$(ls "$D7"/incidents/drill*.md 2>/dev/null | wc -l | tr -d ' ')
  [ "$notes" -ge 4 ] && ! grep -l '<fill in>' "$D7"/incidents/drill*.md >/dev/null 2>&1 && item P "Written communication: 4 incident write-ups" || item F "Written communication: complete 4 incident write-ups in day7/incidents/"
  echo " Real z/OS evidence (optional but strongly recommended)"
  [ -s "$D7/evidence/zxplore-asm.txt" ] && item P "LOANCALC assembled and run on real z/OS (Z Xplore)" || item W "Run LOANCALC on Z Xplore, save output to day7/evidence/zxplore-asm.txt (see day7/zxplore/README.md)"
  [ -s "$D7/evidence/zxplore-db2.txt" ] && item P "Db2 catalog queries run on real z/OS (Z Xplore)" || item W "Run DB2PRACT.sql on Z Xplore, save output to day7/evidence/zxplore-db2.txt"
  echo
  if [ $fails -eq 0 ]; then echo "  ${G}${B}ALL REQUIRED ITEMS PASS${N}"; else echo "  $fails item(s) still to do."; fi
  return $(( fails > 0 ))
}

# =============================================================================
#  SELF-TEST (used by CI and by build)
# =============================================================================
cmd_selftest(){
  need_lab
  local n rc=0
  hdr "SELF-TEST"
  for n in 12 13 14 15; do
    SELFTEST=1 cmd_drill start "$n" >/dev/null 2>&1
    if "check_$n" >/dev/null 2>&1; then bad "drill $n: passes before the fix (fault not injected)"; rc=1; continue; fi
    "solve_$n" >/dev/null 2>&1
    if "check_$n" >/dev/null 2>&1; then pass "drill $n: fault injected, detected, reference fix resolves it"
    else bad "drill $n: reference fix did not resolve it"; "check_$n"; rc=1; fi
  done
  init_state all
  [ $rc -eq 0 ] && echo "  ${G}self-test passed${N}" || echo "  ${R}self-test FAILED${N}"
  return $rc
}

# =============================================================================
#  CONTENT WRITER (committed files)
# =============================================================================
write_files(){
  mkdir -p "$D7"/{sa,asm,zxplore,evidence,incidents} ".github/workflows"

  cat > "$D7/sa/policy.txt" <<'EOF'
# System Automation policy (simulated SA z/OS) - PLEXP1 / SYSA
# RESOURCE  TYPE     DEPENDS_ON (start after / stop before)
IRLM        IRLM     -
TCPIP       TCPIP    -
DB2P        DB2      IRLM
IMSP        IMS      IRLM
IMSMPP1     IMSRGN   IMSP
IMSMPP2     IMSRGN   IMSP
MQP1        MQ       TCPIP
CICSP1      CICS     DB2P,MQP1,IMSP
ZCEESRV     ZCEE     TCPIP,IMSP,DB2P,CICSP1
EOF
  cat > "$D7/sa/autotable.txt" <<'EOF'
# Automation table (simulated) - message ID -> resource -> action
# MSGID      RESOURCE   ACTION
BAQ0099E     ZCEESRV    RESTART
DFS554A      IMSMPP*    RESTART
CSQX599E     MQP1       RESTART
DFHSI1572    CICSP1     RESTART
EOF
  cat > "$D7/sa/settings.txt" <<'EOF'
RESTART_LIMIT=2
EOF

  cat > "$D7/asm/LOANCALC.asm" <<'EOF'
*---------------------------------------------------------------------*
* LOANCALC - total the loan amounts in a sequential file              *
*   INDD : FB 80  cols 1-8 loan id, cols 9-15 amount (zoned decimal)  *
*   OUTDD: FB 80  one line "TOTAL LOANS nnnnnnnnnnn"                   *
* A left-justified amount (trailing blank) gives an invalid packed    *
* sign and the AP instruction abends S0C7 - that is the drill.        *
*---------------------------------------------------------------------*
LOANCALC CSECT
LOANCALC AMODE 24
LOANCALC RMODE 24
         YREGS
         STM   R14,R12,12(R13)    save caller's registers
         BALR  R12,0              establish base register
         USING *,R12
         ST    R13,SAVE+4         chain save areas
         LA    R2,SAVE
         ST    R2,8(,R13)
         LR    R13,R2
         OPEN  (INDCB,(INPUT),OUTDCB,(OUTPUT))
LOOP     GET   INDCB,INREC        read next record (EOF -> EOF)
         PACK  PAMT,INAMT         zoned -> packed
         AP    PTOTAL,PAMT        add to running total  <- S0C7 here
         AP    PCOUNT,=P'1'
         B     LOOP
EOF      MVC   OUTREC,BLANKS
         MVC   OUTLBL,=CL12'TOTAL LOANS '
         UNPK  OUTTOT,PTOTAL      packed -> zoned
         OI    OUTTOT+L'OUTTOT-1,X'F0'  make last digit printable
         PUT   OUTDCB,OUTREC
         CLOSE (INDCB,,OUTDCB)
         L     R13,SAVE+4
         LM    R14,R12,12(R13)
         SR    R15,R15            RC=0
         BR    R14
*---------------------------------------------------------------------*
INDCB    DCB   DSORG=PS,MACRF=GM,DDNAME=INDD,EODAD=EOF,RECFM=FB,LRECL=80
OUTDCB   DCB   DSORG=PS,MACRF=PM,DDNAME=OUTDD,RECFM=FB,LRECL=80
SAVE     DS    18F
INREC    DS    0CL80
INID     DS    CL8
INAMT    DS    CL7
         DS    CL65
PAMT     DS    PL4
PTOTAL   DC    PL6'0'
PCOUNT   DC    PL3'0'
OUTREC   DS    0CL80
OUTLBL   DS    CL12
OUTTOT   DS    CL11
         DS    CL57
BLANKS   DC    CL80' '
         LTORG
         END   LOANCALC
EOF

  cat > "$D7/asm/LISTING.txt" <<'EOF'
 LOANCALC - SIMPLIFIED ASSEMBLY LISTING (for the simulated dump drill)
 Offsets are illustrative; macro expansions (OPEN/GET/PUT/CLOSE) are collapsed.
 When you assemble on Z Xplore, compare with the real listing - offsets will differ.

   LOC     SOURCE STATEMENT
 000000    STM   R14,R12,12(R13)
 000004    BALR  R12,0
 000006    USING *,R12
 000006    ST    R13,SAVE+4
 00000A    LA    R2,SAVE
 00000E    ST    R2,8(,R13)
 000012    LR    R13,R2
 000014    OPEN  (INDCB,(INPUT),OUTDCB,(OUTPUT))     (expansion 000014-000027)
 000028    LOOP  GET INDCB,INREC                     (expansion 000028-000033)
 000034    PACK  PAMT,INAMT                          6 bytes
 00003A    AP    PTOTAL,PAMT                         6 bytes
 000040    AP    PCOUNT,=P'1'                        6 bytes
 000046    B     LOOP
 00004A    EOF   MVC OUTREC,BLANKS
   ...
 Data area: INREC (80)  INID CL8  INAMT CL7  PAMT PL4  PTOTAL PL6  PCOUNT PL3

 Reading a program check:
   PSW instruction address = address of the NEXT instruction
   ILC (instruction length code) = length of the failing instruction in bytes
   failing instruction address = PSW address - ILC
   offset in module            = failing address - load point (entry point)
   Packed decimal: each byte = 2 digits, last nibble = sign (C/F = +, D = -)
   S0C7 (data exception) = a packed field has an invalid digit or sign
EOF

  cat > "$D7/zxplore/LOANCALC.jcl" <<EOF
//LOANCALC JOB (ACCT),'DAY7 ASM',CLASS=A,MSGCLASS=X,NOTIFY=&SYSUID
//* Assemble, link and run LOANCALC.  If ASMACLG is not found, use the
//* assemble/link/go JCL from your Z Xplore ASM challenge and keep the
//* C.SYSIN / G.INDD / G.OUTDD / G.SYSUDUMP lines below.
//ASM      EXEC ASMACLG
//C.SYSIN  DD DSN=${ZX_HLQ}.DAY7.SOURCE(LOANCALC),DISP=SHR
//G.INDD   DD DSN=${ZX_HLQ}.DAY7.DATA(LOANSBAD),DISP=SHR
//G.OUTDD  DD SYSOUT=*
//G.SYSUDUMP DD SYSOUT=*
EOF
  cat > "$D7/zxplore/LOANSGD.txt" <<'EOF'
LN0000010125000
LN0000020087550
LN0000030012345
LN0000040250000
LN0000050043210
EOF
  cat > "$D7/zxplore/LOANSBAD.txt" <<'EOF'
LN0000010125000
LN0000020087550
LN00000312345
LN0000040250000
LN0000050043210
EOF
  cat > "$D7/zxplore/DB2PRACT.sql" <<'EOF'
-- Db2 for z/OS practice queries (read-only catalog queries).
-- Run with the SQL JCL / Zowe Db2 tooling from your Z Xplore Db2 challenge.
-- 1. Your tables and their statistics (CARDF = -1 means never RUNSTATSed)
SELECT CREATOR, NAME, CARDF, NPAGESF, STATSTIME
  FROM SYSIBM.SYSTABLES
 WHERE CREATOR = USER AND TYPE = 'T'
 FETCH FIRST 20 ROWS ONLY;
-- 2. Indexes and how selective they are
SELECT TBNAME, NAME, FULLKEYCARDF, CLUSTERRATIOF, STATSTIME
  FROM SYSIBM.SYSINDEXES
 WHERE TBCREATOR = USER
 FETCH FIRST 20 ROWS ONLY;
-- 3. Packages: when they were bound and whether they are valid/operative
SELECT COLLID, NAME, BINDTIME, VALID, OPERATIVE
  FROM SYSIBM.SYSPACKAGE
 FETCH FIRST 10 ROWS ONLY;
-- 4. Table spaces in a database
SELECT DBNAME, NAME, NTABLES, LOCKRULE
  FROM SYSIBM.SYSTABLESPACE
 FETCH FIRST 10 ROWS ONLY;
EOF
  cat > "$D7/zxplore/README.md" <<EOF
# Day 7 on real z/OS (IBM Z Xplore)

These two parts run on a real mainframe, so they are real z/OS experience, not simulation.
Your Z Xplore user ID is assumed to be **${ZX_HLQ}** (set \`ZX_USER=...\` before building to change it).

## Assembler - LOANCALC (real S0C7)
1. In VS Code (Zowe Explorer), create two PDS data sets, both FB 80:
   \`${ZX_HLQ}.DAY7.SOURCE\` and \`${ZX_HLQ}.DAY7.DATA\`.
2. Upload \`day7/asm/LOANCALC.asm\` as member **LOANCALC** in DAY7.SOURCE.
3. Upload \`LOANSBAD.txt\` as member **LOANSBAD** and \`LOANSGD.txt\` as **LOANSGD** in DAY7.DATA.
4. Submit \`LOANCALC.jcl\`. The GO step should abend **S0C7**.
5. In the job output, find the PSW, ILC and the failing offset; compare with the real
   assembly listing (SYSPRINT of the C step). Note how it differs from the simplified one.
6. Change G.INDD to member LOANSGD, resubmit, expect RC=0 and \`TOTAL LOANS 00000518105\`.
7. Paste the key lines (abend, PSW, offset you worked out, RC=0 total) into
   \`day7/evidence/zxplore-asm.txt\`.

If \`ASMACLG\` is not found, take the assemble/bind/run JCL from your Z Xplore ASM challenge
and keep the SYSIN / INDD / OUTDD / SYSUDUMP DD statements from \`LOANCALC.jcl\`.

## Db2 - catalog queries
1. Open your Z Xplore Db2 challenge and use its SQL execution method.
2. Run the queries in \`DB2PRACT.sql\` (all read-only).
3. Paste results into \`day7/evidence/zxplore-db2.txt\`, with one line on what CARDF,
   STATSTIME, VALID and OPERATIVE tell a systems programmer.

If your Z Xplore account doesn't have a Db2 or ASM challenge, skip that part - the checklist
marks these as WARN, not FAIL.
EOF

  cat > "$D7/README.md" <<EOF
# Day 7 - System Automation, Parallel Sysplex, Db2 and Assembler (v1.2)

Day 7 closes the remaining gaps in the posting's skills list:
System Automation, Sysplex, Db2 and Assembler.
Everything runs from one script: \`bash $SCRIPT_NAME <command>\`.
Tip: \`alias d7='bash $SCRIPT_NAME'\` and then \`d7 status\`.

## What is real and what is simulated
| Module | Where it runs |
|---|---|
| A. System Automation | Simulated on PC (SA z/OS isn't available on Z Xplore) |
| B. Parallel Sysplex | Simulated on PC (a 2-system sysplex needs real hardware) |
| C. Db2 | Simulated drill on PC + real read-only catalog queries on Z Xplore |
| D. Assembler | Real HLASM program on Z Xplore + simulated dump drill on PC |

Message IDs marked \`(sim)\` are modelled on real z/OS messages but simplified.

## Modules
**A. System Automation** - \`sa list | start | stop | reset | log | policy | table | pages\`
Resources start in dependency order and stop in reverse order (\`day7/sa/policy.txt\`).
Messages are trapped by the automation table and trigger restarts up to a restart limit,
after which the resource goes to PROBLEM and on-call is paged.

**B. Parallel Sysplex** - \`plex d xcf | cf | vipa | r | locks\`, \`plex reply\`, \`plex obey\`, \`plex route\`, \`plex ipl\`
Two systems (SYSA, SYSB), two coupling facilities, IMS data sharing (IRLM lock structure,
OSAM/VSAM cache, shared message queues), and z/OS Connect behind Sysplex Distributor
on dynamic VIPA 10.1.1.100.

**C. Db2** - \`db2 display thread | locks\`, \`cancel\`, \`api\`, \`explain\`, \`catalog\`, \`runstats\`, \`rebind\`

**D. Assembler** - \`asm run | dump | listing | source | data | answer\`
\`day7/asm/LOANCALC.asm\` is a real HLASM program - see \`day7/zxplore/README.md\`.

## Drills (30-minute target, one hint at a time)
| Drill | Incident |
|---|---|
| 12 | z/OS Connect server in a restart loop after a certificate change |
| 13 | SYSA fails; sysplex partitioning and VIPA takeover to SYSB |
| 14 | API gets SQLCODE -911, then slow SQL after a LOAD without RUNSTATS |
| 15 | Batch job abends S0C7; read the dump, find the instruction and record |

\`\`\`
bash $SCRIPT_NAME drill start 12     # or: drill random
bash $SCRIPT_NAME drill hint
bash $SCRIPT_NAME drill check        # writes evidence + incident note template
bash $SCRIPT_NAME watch              # Omegamon-style status window (second terminal)
bash $SCRIPT_NAME check              # requirements checklist (PASS/WARN/FAIL)
\`\`\`
After each drill, fill in \`day7/incidents/drillNN.md\` and practise explaining it aloud in under 3 minutes.

## Requirements covered
See \`day7/REQUIREMENTS-DAY7.md\` and run \`bash $SCRIPT_NAME check\`.
EOF

  cat > "$D7/REQUIREMENTS-DAY7.md" <<'EOF'
# Day 7 requirements map

| Posting requirement | Day 7 coverage | Evidence |
|---|---|---|
| Maintain IMS and z/OS Connect infrastructure | Drill 12: automated recovery and restart-loop diagnosis | evidence/drill12.txt, incidents/drill12.md |
| Support IMS and z/OS Connect related products | SA policy over IRLM, Db2, IMS, MQ, CICS, TCP/IP, z/OS Connect | sa/policy.txt |
| Support engineers and application developers | Drill 14: developer's API failing with -911, then slow | evidence/drill14.txt |
| 7/24 on-call support | Drills 12-15 written as sev1-sev3 tickets with pages | evidence/, incidents/ |
| z/OS components and architecture | Drill 13: XCF, coupling facility structures, partitioning | evidence/drill13.txt |
| Performance analysis (asset) | Drill 14: EXPLAIN, RUNSTATS, REBIND, SLA | evidence/drill14.txt |
| System Automation | Module A + drill 12 | evidence/drill12.txt |
| Assembler (asset) | Module D: real HLASM on Z Xplore + drill 15 dump reading | evidence/drill15.txt, evidence/zxplore-asm.txt |
| Sysplex (asset) | Module B + drill 13 | evidence/drill13.txt |
| Db2 (asset) | Module C + drill 14 + real catalog queries | evidence/drill14.txt, evidence/zxplore-db2.txt |
| TCP/IP (asset) | Sysplex Distributor and dynamic VIPA takeover | evidence/drill13.txt |
| Written communication | Four incident write-ups | incidents/ |

Items already covered by Days 1-6 (z/OS fundamentals, IMS, COBOL, z/OS Connect, CICS, MQ,
SMP/E, Omegamon, z/OS performance) are listed in the main REQUIREMENTS.md.
EOF

  cat > ".github/workflows/day7-selftest.yml" <<EOF
name: day7-selftest
on: [push, pull_request]
jobs:
  selftest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Day 7 self-test (all drills inject, detect and resolve)
        run: bash $SCRIPT_NAME selftest
EOF
  touch .gitignore
  grep -qx 'day7/live/' .gitignore || echo 'day7/live/' >> .gitignore
}

# =============================================================================
#  BUILD (self-executing entry point)
# =============================================================================
cmd_build(){
  command -v git >/dev/null || die "git is not installed"
  local repo name ans
  if git rev-parse --show-toplevel >/dev/null 2>&1; then
    repo=$(git rev-parse --show-toplevel); name=$(basename "$repo")
    if [[ "$name" != zconnect-ims-lab* ]] && [ -t 0 ]; then
      read -r -p "You're in repo '$name', not zconnect-ims-lab. Add Day 7 here anyway? [y/N] " ans
      [[ "$ans" =~ ^[Yy] ]] || die "cd into your zconnect-ims-lab folder and run again."
    fi
  elif [ -d ./zconnect-ims-lab/.git ]; then repo="$(cd zconnect-ims-lab && pwd)"
  else
    repo="$(pwd)/zconnect-ims-lab-day7"
    echo "No zconnect-ims-lab repo found here - creating a standalone repo: $repo"
    mkdir -p "$repo"; git -C "$repo" init -q
    git -C "$repo" symbolic-ref HEAD refs/heads/main
  fi
  if [ "$repo/$SCRIPT_NAME" != "$SCRIPT_PATH" ]; then cp "$SCRIPT_PATH" "$repo/$SCRIPT_NAME"; fi
  cd "$repo" && exec bash "./$SCRIPT_NAME" build-here
}

cmd_build_here(){
  hdr "BUILDING DAY 7 (v$VERSION) in $SCRIPT_DIR"
  cd "$SCRIPT_DIR" || exit 1
  git config user.name >/dev/null || die "set git identity first: git config --global user.name \"Your Name\" && git config --global user.email you@example.com"
  if ! git rev-parse HEAD >/dev/null 2>&1; then
    printf '# z/OS Connect & IMS Systems Programmer Lab\n\nDay 7: see day7/README.md\n' > README.md
    git add README.md && git commit -q -m "Initial commit"
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    die "You have uncommitted changes. Commit or stash them, then run again."
  fi
  local base; base=$(git rev-parse --abbrev-ref HEAD)
  if git show-ref --verify --quiet "refs/heads/$BRANCH"; then git checkout -q "$BRANCH"
  else git checkout -q -b "$BRANCH"; fi
  echo "  branch: $BRANCH (from $base)"

  write_files
  init_state all
  echo "  files written: day7/, .github/workflows/day7-selftest.yml"
  cmd_selftest || die "self-test failed - nothing committed. Send me a screenshot of the output."

  git add "$SCRIPT_NAME" day7 .github/workflows/day7-selftest.yml .gitignore
  if git diff --cached --quiet; then echo "  nothing new to commit"
  else
    git commit -q -m "Day 7: System Automation, Parallel Sysplex, Db2 and HLASM modules (v1.2)

- System Automation policy, dependency-ordered start/stop, message automation with restart limit
- 2-way sysplex model: XCF, CF structures, IMS data sharing, Sysplex Distributor + dynamic VIPA
- Db2 threads/locks, -911 diagnosis, EXPLAIN, RUNSTATS, REBIND
- HLASM LOANCALC program for Z Xplore + S0C7 dump-reading drill
- Drills 12-15, requirements checklist, CI self-test"
    echo "  committed on $BRANCH"
  fi

  if git remote get-url origin >/dev/null 2>&1; then
    git push -q -u origin "$BRANCH" && echo "  pushed $BRANCH to origin"
    if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
      if gh pr view "$BRANCH" >/dev/null 2>&1; then echo "  pull request already open: $(gh pr view "$BRANCH" --json url -q .url)"
      else gh pr create --base "$base" --head "$BRANCH" --title "Day 7: System Automation, Sysplex, Db2, Assembler (v1.2)" \
             --body "Adds Day 7 modules, drills 12-15, a requirements checklist and a CI self-test. See day7/README.md." && echo "  pull request opened"; fi
    else echo "  gh not logged in - open the pull request on GitHub for branch $BRANCH"; fi
  else echo "  no 'origin' remote - add one to push: git remote add origin https://github.com/jamierowe15/zconnect-ims-lab.git"; fi

  hdr "DONE"
  cat <<EOF
  Next steps:
    1. bash $SCRIPT_NAME status
    2. bash $SCRIPT_NAME drill start 12        (then 13, 14, 15)
    3. Write day7/incidents/drillNN.md after each drill
    4. Real z/OS parts: day7/zxplore/README.md
    5. bash $SCRIPT_NAME check                  (until everything passes)
    6. Commit evidence, merge the PR, then: bash $SCRIPT_NAME release
EOF
}

cmd_release(){
  command -v gh >/dev/null && gh auth status >/dev/null 2>&1 || die "needs GitHub CLI logged in (gh auth login)"
  local base; base=$(git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | sed 's#origin/##'); base=${base:-main}
  git checkout -q "$base" && git pull -q || die "could not update $base"
  [ -d day7 ] || die "Day 7 is not merged into $base yet - merge the PR first"
  cmd_selftest || die "self-test failed"
  git rev-parse v1.2 >/dev/null 2>&1 && die "tag v1.2 already exists"
  git tag -a v1.2 -m "v1.2 - Day 7: System Automation, Sysplex, Db2, Assembler" && git push -q origin v1.2
  gh release create v1.2 --title "v1.2 - Day 7" --notes "System Automation, Parallel Sysplex, Db2 and HLASM modules; drills 12-15; requirements checklist." && echo "  released v1.2"
}

cmd_help(){
  cat <<EOF
${B}zconnect-ims-day7.sh v$VERSION${N}
  build                   add Day 7 to your repo (default on first run)
  status | watch          dashboard / auto-refreshing dashboard
  drill start 12|13|14|15 | drill random | drill hint | drill check | drill reset
  check                   requirements checklist
  selftest                prove every drill injects, detects and resolves
  release                 tag v1.2 + GitHub release (after the PR is merged)
  sa    list | start R | stop R | reset R | log [n] | policy | table | pages
  racf  keyrings
  plex  d xcf|cf|vipa|r|locks | reply ID DOWN | obey SYSx | route [n] | ipl SYSA
  db2   display thread|locks | cancel TOKEN | api | explain | catalog | runstats | rebind
  asm   run | dump | listing | source | data | answer OFFSET RECORD-ID
EOF
}

# =============================================================================
#  DISPATCH
# =============================================================================
main(){
  local c="${1:-}"; [ $# -gt 0 ] && shift
  case "$c" in
    "")         if [ -f "$SA_POL" ]; then cmd_status; echo; echo "  help: bash $SCRIPT_NAME help"; else cmd_build; fi ;;
    build)      cmd_build ;;
    build-here) cmd_build_here ;;
    status)     cmd_status ;;
    watch)      need_lab; cmd_watch ;;
    sa)         cmd_sa "$@" ;;
    racf)       cmd_racf "$@" ;;
    plex)       cmd_plex "$@" ;;
    db2)        cmd_db2 "$@" ;;
    asm)        cmd_asm "$@" ;;
    drill)      cmd_drill "$@" ;;
    check)      cmd_check ;;
    selftest)   cmd_selftest ;;
    reset)      need_lab; init_state all; echo "  Lab reset to healthy baseline." ;;
    release)    cmd_release ;;
    help|-h|--help) cmd_help ;;
    *) echo "unknown command: $c"; cmd_help; exit 1 ;;
  esac
}
main "$@"
