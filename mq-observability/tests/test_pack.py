import csv,importlib.util,json,re,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import yaml
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import roster,generate_central_scrapes,qstatus_textfile as qs
class Tests(unittest.TestCase):
    def test_roster_dynamic(self):
        def inv(names):
            return {"mq_nodes":{"hosts":["a","b","c"]},"_meta":{"hostvars":{n:{"mq_queue_managers":[{"name":q} for q in names]} for n in "abc"}}}
        first=roster.from_inventory(inv(["QM_A"]),"cluster")
        future=roster.from_inventory(inv(["QM_B","QM_C"]),"cluster")
        self.assertIn(b'qmgr="QM_A"',roster.render(first))
        self.assertNotIn(b'qmgr="QM_A"',roster.render(future))
        self.assertIn(b'qmgr="QM_C"',roster.render(future))
        self.assertRaises(ValueError,roster.validate,{**first,"nodes":["a","b"]})
        wrong=inv(["QM_A"]);wrong["_meta"]["hostvars"]["b"]["mq_queue_managers"]=[]
        self.assertRaises(ValueError,roster.from_inventory,wrong,"cluster")
    def test_config_preserves_labels(self):
        r={"cluster":"site","nodes":["a","b","c"],"qmgrs":["Q"],"generated_at":1}
        e={n:"127.0.0.1:"+str(19000+i) for i,n in enumerate("abc")}
        c=generate_central_scrapes.generate(r,e,19160)["scrape_configs"][0]
        self.assertTrue(c["honor_labels"]); self.assertTrue(c["honor_timestamps"])
        self.assertEqual(len(c["static_configs"]),3)
        self.assertRaises(ValueError,generate_central_scrapes.generate,r,{**e,"c":"127.0.0.1:19000"},19160)
    def test_qstatus(self):
        text="AMQ8450: Display queue status details.\n QUEUE(APP.IN) TYPE(QUEUE)\n LPUTDATE(2026-12-27) LPUTTIME(07.32.00)\n LGETDATE( ) LGETTIME( )\n QUEUE(APP.OUT) TYPE(QUEUE)\n LPUTDATE( ) LPUTTIME( ) LGETDATE(2026-12-27) LGETTIME(07.30.00)"
        now=int(datetime(2026,12,27,8,tzinfo=timezone.utc).timestamp())
        result=qs.parse(text,ZoneInfo("UTC"),now)
        self.assertEqual([(x[0],x[1]) for x in result],[("APP.IN","put"),("APP.OUT","get")])
        self.assertEqual(qs.epoch("2026-10-25","02.30.00",ZoneInfo("Europe/Berlin"),now),None)
        self.assertEqual(qs.collect(["QM"],lambda q:text,ZoneInfo("UTC"),lambda q:False,now)[-1],"# TYPE mq_qstatus_collection_timestamp_seconds gauge")
        failed=qs.collect(["QM"],lambda q:(_ for _ in ()).throw(ValueError()),ZoneInfo("UTC"),lambda q:True,now)
        self.assertTrue(any("success{qmgr=" in line and line.endswith(" 0") for line in failed))
    def test_dashboards(self):
        with (ROOT/"docs/metric-catalog.csv").open() as f:
            catalog={r["metric"] for r in csv.DictReader(f)}
        self.assertEqual(len(catalog),249)
        ids=set(); panels=0
        for path in (ROOT/"dashboards").glob("*.json"):
            d=json.loads(path.read_text());self.assertNotIn(d["uid"],ids);ids.add(d["uid"])
            names={v["name"] for v in d["templating"]["list"]}
            self.assertTrue({"cluster","qmgr","node","DS_PROMETHEUS"}<=names)
            grid=set(); panel_ids=set()
            for p in d["panels"]:
                panels+=1
                self.assertNotIn(p["id"],panel_ids);panel_ids.add(p["id"])
                g=p["gridPos"];self.assertLessEqual(g["x"]+g["w"],24)
                for x in range(g["x"],g["x"]+g["w"]):
                    for y in range(g["y"],g["y"]+g["h"]):
                        self.assertNotIn((x,y),grid);grid.add((x,y))
                for t in p.get("targets",[]):
                    e=t["expr"]
                    for n in re.findall(r'\b(?:ibmmq|go|process|promhttp)_[a-zA-Z0-9_]+',e):
                        self.assertIn(n,catalog,e)
                    self.assertNotRegex(e,r'FARA|MAHDI|TESTQM|192\.168\.')
                    for name in re.findall(r'\$\{?(\w+)',e):
                        self.assertTrue(name in names or name.startswith("__"),(path,name))
        self.assertEqual(len(ids),8); self.assertGreaterEqual(panels,150)
    def test_rules(self):
        seen=set()
        for path in (ROOT/"rules").glob("*.yml"):
            for group in yaml.safe_load(path.read_text())["groups"]:
                for r in group["rules"]:
                    name=r.get("record",r.get("alert"))
                    self.assertNotIn(name,seen);seen.add(name)
                    self.assertTrue(r["expr"])
        self.assertTrue({"MQNoActiveObserved","MQStateUnknown","MQExpectedRosterUnavailable","mq:qm_state"}<=seen)
if __name__=="__main__":unittest.main()
