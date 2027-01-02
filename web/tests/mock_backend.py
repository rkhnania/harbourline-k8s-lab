"""Mock Plimsoll Core + Insight for UI testing. Mirrors the real response
shapes, the 409 bodies, and Flask's RFC 1123 datetime serialisation."""
import json, sys, copy
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "reports"))
from suggestions import suggest  # noqa: E402 - Insight's own rules
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "assist"))
import engine, lookups, providers  # noqa: E401,E402 - the Assistant itself, with its demo provider

NOW = datetime.now(timezone.utc)
ts = lambda mins: format_datetime(NOW - timedelta(minutes=mins), usegmt=True)

SKUS = [
 {"sku":"HL-PAL-0001","description":"Pallet wrap, 500mm clear","uom":"ROLL","hazard_class":None,"dg_class":None},
 {"sku":"HL-CRT-0002","description":"Carton, double wall 600x400x400","uom":"EA","hazard_class":None,"dg_class":None},
 {"sku":"HL-BAT-0003","description":"Lithium-ion cell pack 18650","uom":"EA","hazard_class":"UN3480","dg_class":"9"},
 {"sku":"HL-FLU-0004","description":"Hydraulic fluid ISO 46, 20L","uom":"DRUM","hazard_class":"UN1268","dg_class":"3"},
 {"sku":"HL-STR-0005","description":"Strapping, polyester 16mm","uom":"ROLL","hazard_class":None,"dg_class":None}]
LOCS = [{"code":c,"zone":z,"capacity":cap,"dg_class":None} for c,z,cap in [
 ("RECV-01","RECV",2000),("RECV-02","RECV",2000),("A-01-01","BULK",800),("A-01-02","BULK",800),
 ("A-02-01","BULK",800),("B-01-01","PICK",200),("B-01-02","PICK",200),("B-02-01","PICK",200),("DISP-01","DISP",5000)]]
# The layout import (migration 005, 11 Dec 2026): every rack bay and floor lane
# in the approved layout is a location, as in Core - except slots today's codes
# already hold, and the hold areas (QC, returns, quarantine) that wait for stock
# status. Migration 006 added the two dangerous goods bays. Same rules as the migrations, read from the same layout file.
def _layout_locs():
    import json, os
    L = json.load(open(os.path.join(sys.argv[1] if len(sys.argv) > 1 else ".", "data", "layout.json")))
    cap = {t["code"]: int(t["capacity_units"]) for t in L["types"]}
    zone = {"PALLET_RACK": "BULK", "FLOOR_BULK": "BULK", "PICK_SHELF": "PICK", "DOCK_LANE": "RECV", "DESPATCH_LANE": "DISP", "DG_BAY": "BULK"}
    kept = {e["slot_it_occupies"] for e in L["existing"]}
    out = []
    for r in L["racks"]:
        for b in range(1, int(r["bays"]) + 1):
            for l in range(1, int(r["levels"]) + 1):
                c = f"WH01-{r['aisle']}-{r['rack']}-B{b:02d}-L{l:02d}"
                if c not in kept: out.append({"code": c, "zone": zone[r["location_type"]], "capacity": cap[r["location_type"]], "dg_class": None})
    for f in L["floor"]:
        if f["code"] not in kept and f["location_type"] in zone: out.append({"code": f["code"], "zone": zone[f["location_type"]], "capacity": cap[f["location_type"]], "dg_class": f["dg_class"] or None})
    return out
LOCS += _layout_locs()
ZONE = {l["code"]:l["zone"] for l in LOCS}
S = {}
SEEDED=[dict(x) for x in SKUS]
def reset():
    S["corrections"]=[]; S["not_manager"] = False; SKUS[:]=[dict(x) for x in SEEDED]
    S["stock"] = {("HL-PAL-0001","A-01-01"):240,("HL-PAL-0001","B-01-01"):36,("HL-CRT-0002","A-01-02"):600,
                  ("HL-CRT-0002","B-01-02"):120,("HL-BAT-0003","WH01-DG-01"):90,("HL-STR-0005","B-02-01"):48}
    S["moves"] = []
    for i,((sku,loc),q) in enumerate(S["stock"].items()):
        S["moves"].append(dict(id=i+1,occurred_at=ts(20*1440),sku=sku,from_location=None,to_location=loc,qty=q,reason="ADJUST",actor="seed/opening-balance"))
    # Two weeks of trade that nets to zero at every location, so the warehouse
    # stays IN-BALANCE while /reports/daily has a real shape to draw:
    # receipt -> putaway on the in-day, pick -> dispatch on the out-day.
    for sku,bulk,q,din,dout,who in [("HL-CRT-0002","A-01-02",200,12,5,"deck/gun-3/mlee"),
                                    ("HL-PAL-0001","A-01-01",150,9,2,"user/ramsin"),
                                    ("HL-BAT-0003","WH01-DG-01",60,7,3,"deck/gun-7/jmartin")]:
        for mins,frm,to,why in [(din*1440+120,None,"RECV-01","RECEIPT"),(din*1440+60,"RECV-01",bulk,"PUTAWAY"),
                                (dout*1440+90,bulk,"DISP-01","PICK"),(dout*1440+30,"DISP-01",None,"DISPATCH")]:
            S["moves"].append(dict(id=0,occurred_at=ts(mins),sku=sku,from_location=frm,to_location=to,qty=q,reason=why,actor=who))
    S["moves"].sort(key=lambda m: parsedate_to_datetime(m["occurred_at"]))
    for i,m in enumerate(S["moves"]): m["id"]=i+1
    S["receipts"] = {"RCV-5001":{"id":"RCV-5001","carrier":"Harbourline Freight","status":"EXPECTED","arrived_at":None,
        "lines":[{"line_no":1,"sku":"HL-CRT-0002","qty_expected":300,"qty_received":0},{"line_no":2,"sku":"HL-STR-0005","qty_expected":60,"qty_received":0}]},
        "RCV-5002":{"id":"RCV-5002","carrier":"Coastal Haulage","status":"EXPECTED","arrived_at":None,
        "lines":[{"line_no":1,"sku":"HL-BAT-0003","qty_expected":40,"qty_received":0}]}}
    S["orders"] = {"ORD-7001":{"id":"ORD-7001","customer":"Austral Distribution","status":"NEW","created_at":ts(95),
        "lines":[{"line_no":1,"sku":"HL-PAL-0001","qty":48,"qty_picked":0},{"line_no":2,"sku":"HL-CRT-0002","qty":80,"qty_picked":0}]},
        "ORD-6990":{"id":"ORD-6990","customer":"Prestons Retail Group","status":"DISPATCHED","created_at":ts(1500),
        "lines":[{"line_no":1,"sku":"HL-STR-0005","qty":12,"qty_picked":12}]}}
    S["shipments"] = {"SHP-1001":"in-transit","SHP-2002":"delayed","SHP-3003":"customs-hold","SHP-6990":"in-transit"}
reset()
def mv(sku,frm,to,q,reason,actor):
    S["moves"].append(dict(id=len(S["moves"])+1,occurred_at=ts(0),sku=sku,from_location=frm,to_location=to,qty=q,reason=reason,actor=actor))
def add(sku,loc,q): S["stock"][(sku,loc)] = S["stock"].get((sku,loc),0)+q
CAP = {l["code"]:l["capacity"] for l in LOCS}
# New order, New delivery (30 Dec): Core's own checks (api/plimsoll/documents.py), its answers, and its keys.
def _documents():
    import importlib.util
    f=pathlib.Path(__file__).resolve().parents[2]/"api"/"plimsoll"/"documents.py"; spec=importlib.util.spec_from_file_location("core_documents",f); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
UNS=[{"un":"UN1268","dg_class":"3","name":"Petroleum products","bays":["WH01-DG-02"]},{"un":"UN3480","dg_class":"9","name":"Lithium ion batteries","bays":["WH01-DG-01"]}]
DOCS=_documents(); KEYS={}
class _Skus:
    def execute(s,sql,args): s.rows=[{"sku":x["sku"]} for x in SKUS if x["sku"] in args[0]]
    def fetchall(s): return s.rows
def create(p,b,key,actor):
    if key and key in KEYS: return KEYS[key]
    order=p.endswith("orders"); box,who,when,pre,col=(S["orders"],"customer","due_on","ORD-","qty") if order else (S["receipts"],"carrier","expected_on","RCV-","qty_expected")
    try: name,day,lines=DOCS.name(b,who,f"The {who}'s name"),DOCS.day(b,when),DOCS.lines(b,_Skus())
    except DOCS.Refused as no: return no.body,400
    i=pre+str(max(int(x[4:]) for x in box)+1); rows=[{"line_no":n,"sku":sku,"qty":q} for n,(sku,q) in enumerate(lines,1)]
    doc={"id":i,who:name,"status":"NEW" if order else "EXPECTED",when:day and day.isoformat(),"created_by":actor,**({"created_at":ts(0)} if order else {"arrived_at":None}),
         "lines":[{"line_no":r["line_no"],"sku":r["sku"],col:r["qty"],("qty_picked" if order else "qty_received"):0} for r in rows]}
    if order: S["orders"]={i:doc,**box}
    else: box[i]=doc
    KEYS[key]=({"id":i,who:name,when:doc[when],"created_by":actor,"lines":rows},201); return KEYS[key]
def correct(c,actor):
    k=(c["sku"],c["location"]); was=S["stock"].get(k,0); add(*k,c["diff"]); less=c["diff"]<0
    mv(c["sku"],c["location"] if less else None,None if less else c["location"],abs(c["diff"]),"ADJUST",actor); S["moves"][-1].update(correction=c["reason"],reported_by=c["reported_by"])
    c.update(status="APPROVED",decided_by=actor,decided_at=ts(0),was=was,now=was+c["diff"]); return c
def full(loc,q):
    """Core's location_capacity refusal (migration 003), body and all - or None."""
    held=sum(v for (_,l),v in S["stock"].items() if l==loc)
    if held+q<=CAP[loc]: return None
    return {"error":"location full","constraint":"location_capacity","location":loc,"capacity":CAP[loc],
            "held":held,"free":max(CAP[loc]-held,0),"requested":q}
def dangerous(sku,loc):
    """Core's dangerous_goods refusal (migration 006), body and all - or None."""
    k=next(x for x in SKUS if x["sku"]==sku); L=next(x for x in LOCS if x["code"]==loc); un,cls,bay=k["hazard_class"],k["dg_class"],L["dg_class"]
    if L["zone"] in ("RECV","DISP") or (not un and not bay) or (un and cls and cls==bay): return None
    why=f"{loc} takes class {bay} dangerous goods only" if not un else f"{sku} is class {cls} dangerous goods; {loc} is an ordinary bay" if not bay else f"{sku} is class {cls}; {loc} takes class {bay} only"
    return {"error":why,"constraint":"dangerous_goods","location":loc,"sku":sku,"un":un,"sku_class":cls,"bay_class":bay,
            "accepts":[x["code"] for x in LOCS if cls and x["dg_class"]==cls]}
def stock_lines(sku=None,loc=None):
    out=[{"sku":k[0],"location":k[1],"zone":ZONE[k[1]],"qty":v} for k,v in sorted(S["stock"].items()) if (not sku or k[0]==sku) and (not loc or k[1]==loc)]
    return {"lines":out,"on_hand":sum(x["qty"] for x in out)}
def recon():
    led={}
    for m in S["moves"]:
        if m["to_location"]: led[(m["sku"],m["to_location"])]=led.get((m["sku"],m["to_location"]),0)+m["qty"]
        if m["from_location"]: led[(m["sku"],m["from_location"])]=led.get((m["sku"],m["from_location"]),0)-m["qty"]
    keys=set(led)|set(S["stock"]); d=[]
    for k in sorted(keys):
        b,l=S["stock"].get(k,0),led.get(k,0)
        if b!=l: d.append({"sku":k[0],"location":k[1],"balance":b,"ledger":l,"difference":b-l})
    return {"host":"harbourline-reports-7d9c-x2k4p","balanced":not d,"verdict":"OUT-OF-BALANCE" if d else "IN-BALANCE","discrepancy_count":len(d),"discrepancies":d}

# The production Content-Security-Policy, read from web/nginx.conf rather than
# copied, with the Keycloak origin the sign-in tests use. Any violation the
# cluster would block is a console error here, and a console error fails a test.
import os, re
_conf = open(os.path.join(sys.argv[1], "nginx.conf"), encoding="utf-8").read()
CSP = re.search(r'add_header Content-Security-Policy "([^"]+)"', _conf).group(1).replace("$kc_origin", "http://kc.test")

# The Assistant: the real lookups, checks and answers, reading this mock over
# HTTP as it reads Core and Insight in the cluster. Only storage is stood in for.
CHAT = {"off": False, "fail": None, "slow": 0, "asked": [], "talks": {}}
def assist_ask(b, port):
    import time
    from zoneinfo import ZoneInfo
    CHAT["asked"].append(b)
    time.sleep(CHAT["slow"])
    if CHAT["fail"]: return CHAT["fail"]
    key=b.get("conversation") or f"c{len(CHAT['talks'])+1}"; talk=CHAT["talks"].setdefault(key,[])
    done=next((t for t in talk if t["id"]==b["id"]),None)
    if not done:
        r=lookups.Reader("mock",f"http://127.0.0.1:{port}/api",f"http://127.0.0.1:{port}")
        a=engine.ask(b["question"],[],providers.DemoProvider(),r,{"operator"} if S["not_manager"] else {"operator","supervisor","manager"},ZoneInfo("Australia/Sydney"))
        done={"id":b["id"],"question":b["question"],"outcome":a.outcome,"text":CHAT.get("say") or a.text,"tables":a.tables,"sources":a.sources,"read_at":r.now.isoformat(),"follow_ups":[]}; talk.append(done)
    return {"conversation":key,**done},200

class H(SimpleHTTPRequestHandler):
    def __init__(s,*a,**k): super().__init__(*a,directory=sys.argv[1],**k)
    def end_headers(s):
        s.send_header("Content-Security-Policy", CSP); super().end_headers()
    def log_message(s,*a): pass
    def j(s,obj,code=200):
        b=json.dumps(obj).encode(); s.send_response(code); s.send_header("Content-Type","application/json"); s.send_header("Content-Length",str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        u=urlparse(s.path); p=u.path; q={k:v[0] for k,v in parse_qs(u.query).items()}
        if p=="/__reset":
            reset(); CHAT.update(off=False,fail=None,slow=0,asked=[],talks={},say=None); return s.j({"ok":True})
        if p=="/__assist": CHAT.update({k:json.loads(v) for k,v in q.items()}); return s.j({"asked":CHAT["asked"]})
        if p.startswith("/assist/") and CHAT["off"]: return s.j(None,502)
        if p=="/assist/status": return s.j({"available":True,"demo":True,"model":"demo","max_question":500,"prompts":["What is running low?","What is still to pick?","Where is there room?"]})
        if p=="/assist/conversations": return s.j([{"id":k,"title":t[0]["question"],"updated_at":t[-1]["read_at"]} for k,t in reversed(CHAT["talks"].items())])
        if p.startswith("/assist/conversations/"): t=CHAT["talks"].get(p.split("/")[3]); return s.j(t) if t else s.j({"error":"no such conversation"},404)
        # Insight's answer to somebody below manager: no per-person figures.
        if p=="/__not_manager": S["not_manager"]=True; return s.j({"ok":True})
        if p=="/__corrupt": add("HL-BAT-0003","WH01-DG-01",7); return s.j({"ok":True})
        # Stock that overfilled a face before the rule existed - booked in the
        # ledger too, so the warehouse stays IN-BALANCE.
        # A second SKU put on a pick face (what happened to B-02-01 on 5 Dec).
        if p=="/__mix": add("HL-STR-0005","B-01-02",10); mv("HL-STR-0005",None,"B-01-02",10,"ADJUST","seed/legacy"); return s.j({"ok":True})
        # Real pick faces have layout codes like WH01-B04-R02-B07-L03, not
        # B-01-01 - the v3 cards overlapped on them (17 Dec). Two of those.
        if p=="/__realistic":
            longs=[l["code"] for l in LOCS if l["zone"]=="PICK" and l["code"].startswith("WH01-")][:2]
            for c,sku,n in zip(longs,["HL-CRT-0002","HL-STR-0005"],[0,60]):
                if n: add(sku,c,n); mv(sku,None,c,n,"ADJUST","seed/layout")
                else: add(sku,c,1); mv(sku,None,c,1,"ADJUST","seed/layout"); add(sku,c,-1); mv(sku,c,None,1,"ADJUST","seed/layout")
            return s.j({"ok":True,"faces":longs})
        # Cells put in ordinary bulk before migration 006 (the live lab, 23 Dec).
        if p=="/__misplace": add("HL-BAT-0003","WH01-DG-01",-90); add("HL-BAT-0003","A-02-01",90); mv("HL-BAT-0003","WH01-DG-01","A-02-01",90,"PUTAWAY","seed/legacy"); return s.j({"ok":True})
        if p=="/__overfill": add("HL-PAL-0001","B-01-01",224); mv("HL-PAL-0001",None,"B-01-01",224,"ADJUST","seed/legacy"); return s.j({"ok":True})
        if p=="/api/health": return s.j({"status":"ok","host":"harbourline-api-6b984cd588-m5b6q","env":"kubernetes"})
        if p=="/api/stock": return s.j(stock_lines(q.get("sku"),q.get("location")))
        if p=="/api/skus": return s.j(SKUS)
        if p=="/api/locations": return s.j(LOCS)
        if p=="/api/movements":
            # Same filters as Core: sku, location (either end), reason, since/until (date = that day).
            def day(v,end=False):
                d=datetime.fromisoformat(v) if len(v)>10 else datetime.fromisoformat(v+"T00:00:00")+timedelta(days=1 if end else 0)
                return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            out=[m for m in reversed(S["moves"]) if (not q.get("sku") or m["sku"]==q["sku"])
                 and (not q.get("location") or q["location"] in (m["from_location"],m["to_location"]))
                 and (not q.get("reason") or m["reason"]==q["reason"])
                 and (not q.get("since") or parsedate_to_datetime(m["occurred_at"])>=day(q["since"]))
                 and (not q.get("until") or parsedate_to_datetime(m["occurred_at"])<day(q["until"],True))]
            off=int(q.get("offset",0)); return s.j(out[off:off+int(q.get("limit",50))])
        if p=="/api/un-numbers": return s.j(UNS)
        if p=="/api/corrections": return s.j(sorted(S["corrections"][::-1],key=lambda c:c["status"]!="WAITING"))
        if p=="/__corrections":
            S["corrections"]=[dict(id="COR-1",sku="HL-STR-0005",location="B-02-01",said=50,counted=48,diff=-2,was=50,now=48,reason="DAMAGED",note="Wet from the roof leak",reported_by="user/sam",reported_at=ts(1500),status="APPROVED",needs_second=False,decided_by="user/ramsin",decided_at=ts(1460),decide_why=None),
              dict(id="COR-2",sku="HL-CRT-0002",location="A-01-02",said=600,counted=540,diff=-60,reason="MISSING",note=None,reported_by="portal/Ramsin",reported_at=ts(42),status="WAITING",needs_second=True,decided_by=None,decided_at=None,decide_why=None),
              dict(id="COR-3",sku="HL-PAL-0001",location="A-01-01",said=240,counted=228,diff=-12,reason="DAMAGED",note="Forklift hit the stack",reported_by="user/sam",reported_at=ts(9),status="WAITING",needs_second=False,decided_by=None,decided_at=None,decide_why=None)]; return s.j({"ok":True})
        if p=="/api/receipts": return s.j([{"id":r["id"],"carrier":r["carrier"],"status":r["status"],"arrived_at":r["arrived_at"],"expected_on":r.get("expected_on"),
             "expected":sum(l["qty_expected"] for l in r["lines"]),"received":sum(l["qty_received"] for l in r["lines"])} for r in S["receipts"].values()])
        if p.startswith("/api/receipts/"): r=S["receipts"].get(p.split("/")[3]); return s.j(r) if r else s.j({"error":"no such receipt"},404)
        if p=="/api/orders": return s.j([{"id":o["id"],"customer":o["customer"],"status":o["status"],"created_at":o["created_at"],"due_on":o.get("due_on"),
             "ordered":sum(l["qty"] for l in o["lines"]),"picked":sum(l["qty_picked"] for l in o["lines"])} for o in S["orders"].values()])
        if p.startswith("/api/orders/"): o=S["orders"].get(p.split("/")[3]); return s.j(o) if o else s.j({"error":"no such order"},404)
        if p=="/api/shipments": return s.j({k:{"origin":"-","destination":"-","status":v} for k,v in S["shipments"].items()})
        if p=="/reports/reconciliation": return s.j(recon())
        if p=="/reports/stock":
            by={}; bz={}
            for (sku,loc),v in S["stock"].items(): by.setdefault(sku,{"qty":0,"locations":0}); by[sku]["qty"]+=v; by[sku]["locations"]+=1; bz[ZONE[loc]]=bz.get(ZONE[loc],0)+v
            return s.j({"by_sku":by,"by_zone":bz,"on_hand":sum(S["stock"].values())})
        if p=="/reports/throughput":
            br={}; ba={}
            for m in S["moves"]:
                br.setdefault(m["reason"],{"movements":0,"units":0}); br[m["reason"]]["movements"]+=1; br[m["reason"]]["units"]+=m["qty"]
                ba.setdefault(m["actor"],{"movements":0,"units":0}); ba[m["actor"]]["movements"]+=1; ba[m["actor"]]["units"]+=m["qty"]
            if S.get("not_manager"): return s.j({"by_reason":br,"by_actor_role":"manager"})
            return s.j({"by_reason":br,"by_actor":dict(sorted(ba.items(),key=lambda x:-x[1]["units"]))})
        # Insight's real rules, not a copy of them (reports/suggestions.py).
        if p=="/reports/suggestions":
            return s.j({"suggestions":suggest(stock=stock_lines(None,None)["lines"],skus=SKUS,locations=LOCS,
                orders=[{"id":o["id"],"customer":o["customer"],"status":o["status"],"due_on":o.get("due_on"),"ordered":sum(l["qty"] for l in o["lines"]),"picked":sum(l["qty_picked"] for l in o["lines"])} for o in S["orders"].values()],
                receipts=[{"id":r["id"],"carrier":r["carrier"],"expected_on":r.get("expected_on"),"expected":sum(l["qty_expected"] for l in r["lines"]),"received":sum(l["qty_received"] for l in r["lines"])} for r in S["receipts"].values()])})
        if p=="/reports/daily":
            n=int(q.get("days","14")) if q.get("days","14").isdigit() else 0
            if not 1<=n<=90: return s.j({"error":"days must be a whole number from 1 to 90"},400)
            today=NOW.date(); first=today-timedelta(days=n-1); rows=[]; on=0
            per={}
            for m in S["moves"]:
                if q.get("sku") and m["sku"]!=q["sku"]: continue
                d=parsedate_to_datetime(m["occurred_at"]).date(); delta=(m["qty"] if m["to_location"] else 0)-(m["qty"] if m["from_location"] else 0)
                if d<first: on+=delta; continue
                r=per.setdefault(d,{"received":0,"put_away":0,"picked":0,"dispatched":0,"adjusted":0,"movements":0,"net":0})
                r[{"RECEIPT":"received","PUTAWAY":"put_away","PICK":"picked","DISPATCH":"dispatched","ADJUST":"adjusted"}[m["reason"]]]+=m["qty"]
                r["movements"]+=1; r["net"]+=delta
            for i in range(n):
                d=first+timedelta(days=i); r=per.get(d,{"received":0,"put_away":0,"picked":0,"dispatched":0,"adjusted":0,"movements":0,"net":0})
                on+=r["net"]; rows.append({"date":d.isoformat(),**{k:v for k,v in r.items() if k!="net"},"on_hand":on})
            return s.j({"host":"harbourline-reports-7d9c-x2k4p","tz":"Australia/Sydney","days":rows})
        if p=="/reports/open-orders": return s.j({"open_orders":[],"count":0})
        if p=="/reports/summary": return s.j({"total":3,"by_status":{}})
        return super().do_GET()
    def do_DELETE(s):
        k=urlparse(s.path).path.split("/")[-1]; return s.j({"deleted":True}) if CHAT["talks"].pop(k,None) else s.j({"error":"no such conversation"},404)
    def do_POST(s):
        n=int(s.headers.get("Content-Length",0)); b=json.loads(s.rfile.read(n) or b"{}"); p=urlparse(s.path).path; actor=b.get("actor","x")
        if p=="/assist/ask": return s.j(*assist_ask(b,s.server.server_port))
        if p.endswith("/cancel"):
            o=S[p.split("/")[2]][p.split("/")[3]]; n=sum(l.get("qty_picked",l.get("qty_received",0)) for l in o["lines"])
            if n or o["status"]=="CANCELLED": return s.j({"error":"this order has been picked from, so it can't be cancelled" if n else "this order is already cancelled"},409)
            o.update(status="CANCELLED",cancelled_at=ts(0),cancelled_by=actor,cancel_why=b.get("why")); return s.j(o)
        if p=="/api/corrections":
            have=S["stock"].get((b["sku"],b["location"]),0); diff=b["counted"]-b["said"]; lim=next(x for x in SKUS if x["sku"]==b["sku"]).get("second_from",50)
            if have!=b["said"]: return s.j({"error":"stock has moved since you opened this; count again","available":have},409)
            if any(c["status"]=="WAITING" and (c["sku"],c["location"])==(b["sku"],b["location"]) for c in S["corrections"]): return s.j({"error":"a correction for this product in this bay is already waiting"},409)
            big=sum(abs(c["diff"]) for c in S["corrections"] if c["sku"]==b["sku"] and c["status"]=="APPROVED" and parsedate_to_datetime(c["decided_at"]).astimezone().date()==datetime.now().date())+abs(diff)>=lim
            c=dict(id=f"COR-{len(S['corrections'])+1}",sku=b["sku"],location=b["location"],said=b["said"],counted=b["counted"],diff=diff,reason=b["reason"],note=b.get("note"),reported_by=actor,reported_at=ts(0),status="WAITING",needs_second=big,decided_by=None,decided_at=None,decide_why=None,was=None,now=None)
            S["corrections"].append(c); return s.j(correct(c,actor) if b.get("approve") and not big else c,201)
        if p.startswith("/api/corrections/"):
            c=next(x for x in S["corrections"] if x["id"]==p.split("/")[3])
            if c["status"]!="WAITING": return s.j({"error":"someone has already approved or refused this one"},409)
            if p.endswith("/refuse"): c.update(status="REFUSED",decided_by=actor,decided_at=ts(0),decide_why=b.get("why")); return s.j(c,201)
            if c["needs_second"] and c["reported_by"]==actor: return s.j({"error":"this is a big correction, so a second supervisor has to approve it"},409)
            return s.j(correct(c,actor),201)
        if p.startswith("/api/skus"):
            c=b.get("sku") or p.split("/")[-1]; new=p=="/api/skus"
            if new and any(x["sku"]==c for x in SKUS): return s.j({"error":"that code is already in use","sku":c},409)
            row=next((x for x in SKUS if x["sku"]==c),None) or {"sku":c}; row.update(second_from=b.get("second_from") or 50,description=b["description"],uom=b["uom"],hazard_class=b["hazard_class"],dg_class=next((u["dg_class"] for u in UNS if u["un"]==b["hazard_class"]),None))
            if row not in SKUS: SKUS.append(row); SKUS.sort(key=lambda x:x["sku"])
            return s.j(row,201)
        if p in("/api/orders","/api/receipts"): return s.j(*create(p,b,s.headers.get("Idempotency-Key"),actor))
        if p.endswith("/receive"):
            r=S["receipts"].get(p.split("/")[3]); l=next((x for x in r["lines"] if x["line_no"]==b["line_no"]),None)
            if l["qty_received"]+b["qty"]>l["qty_expected"]: return s.j({"error":"rejected by database constraint","constraint":"no_silent_over_receipt"},409)
            if full("RECV-01",b["qty"]): return s.j(full("RECV-01",b["qty"]),409)
            l["qty_received"]+=b["qty"]; add(l["sku"],"RECV-01",b["qty"]); mv(l["sku"],None,"RECV-01",b["qty"],"RECEIPT",actor)
            if r["status"]=="EXPECTED": r["status"]="ARRIVED"; r["arrived_at"]=ts(0)
            return s.j({"received":b["qty"],"sku":l["sku"],"into":"RECV-01","actor":actor},201)
        if p=="/api/putaway":
            k=(b["sku"],b["from"])
            if b["to"] not in ZONE: return s.j({"error":"unknown sku or location","constraint":"stock_location_fkey"},400)
            if S["stock"].get(k,0)<b["qty"]: return s.j({"error":"insufficient stock at source","sku":b["sku"],"location":b["from"],"requested":b["qty"]},409)
            if dangerous(b["sku"],b["to"]): return s.j(dangerous(b["sku"],b["to"]),409)
            if full(b["to"],b["qty"]): return s.j(full(b["to"],b["qty"]),409)
            S["stock"][k]-=b["qty"]; add(b["sku"],b["to"],b["qty"]); mv(b["sku"],b["from"],b["to"],b["qty"],"PUTAWAY",actor)
            return s.j({"moved":b["qty"],"sku":b["sku"],"from":b["from"],"to":b["to"],"actor":actor},201)
        if p.endswith("/pick"):
            o=S["orders"][p.split("/")[3]]; l=next(x for x in o["lines"] if x["line_no"]==b["line_no"]); ik=s.headers.get("Idempotency-Key")
            if ik and ik in KEYS: return s.j(*KEYS[ik])
            if o["status"]=="CANCELLED": return s.j({"error":"this order was cancelled"},409)
            out=l["qty"]-l["qty_picked"]; q=b.get("qty",out)
            if q>out: return s.j({"error":"exceeds outstanding quantity","outstanding":out},409)
            src=sorted([(loc,v) for (sk,loc),v in S["stock"].items() if sk==l["sku"] and v>0 and ZONE[loc] in("PICK","BULK") and b.get("from") in (None,loc)],key=lambda x:(ZONE[x[0]]!="PICK",x[1]))
            if sum(v for _,v in src)<q: return s.j({"error":"that bay does not hold enough of it" if b.get("from") else "insufficient stock for sku","sku":l["sku"],"requested":q,"available":sum(v for _,v in src)},409)
            rem=q; alloc=[]
            for loc,v in src:
                if not rem: break
                t=min(rem,v); S["stock"][(l["sku"],loc)]-=t; mv(l["sku"],loc,"DISP-01",t,"PICK",actor); alloc.append({"location":loc,"zone":ZONE[loc],"qty":t}); rem-=t
            add(l["sku"],"DISP-01",q); l["qty_picked"]+=q
            o["status"]="PICKED" if all(x["qty_picked"]>=x["qty"] for x in o["lines"]) else "PICKING"
            KEYS[ik]=({"picked":q,"sku":l["sku"],"to":"DISP-01","allocation":alloc,"order_status":o["status"],"actor":actor},201); return s.j(*KEYS[ik])
        if p.endswith("/dispatch"):
            o=S["orders"][p.split("/")[3]]
            if o["status"]!="PICKED": return s.j({"error":"order is not fully picked","status":o["status"]},409)
            for l in o["lines"]: S["stock"][(l["sku"],"DISP-01")]-=l["qty_picked"]; mv(l["sku"],"DISP-01",None,l["qty_picked"],"DISPATCH",actor)
            o["status"]="DISPATCHED"; sid="SHP-"+o["id"].split("-")[-1]; S["shipments"][sid]="in-transit"
            return s.j({"dispatched":o["id"],"shipment":sid,"carrier":b.get("carrier","Harbourline Freight"),"actor":actor},201)
        return s.j({"error":"not found"},404)
if __name__ == "__main__":
    # usage: mock_backend.py <web dir to serve> <port>
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2])), H).serve_forever()
