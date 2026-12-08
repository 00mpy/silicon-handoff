import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import job, routing, snapshot as s, graph, backends

class Jobs(unittest.TestCase):
    def test_direct_devices(self):
        self.assertEqual(job.route("generate","cpu",{}),("cpu","npu"))
        self.assertEqual(job.route("review","mixed",{"engine":"gpu","rank":"npu","schedule":"parallel"}),
                         ("gpu","npu"))
        self.assertEqual(job.route("review","mixed",{"engine":"gpu","rank":"auto","schedule":"auto"}),
                         ("gpu","auto"))
        with self.assertRaises(s.JobError):
            job.route("review","auto",{"rank":"npu"})
        for request in [("review","npu",{}),("graph","gpu",{}),("generate","npu",{}),
                        ("fix","gpu",{"schedule":"parallel"}),("review","mixed",{"schedule":"shell"})]:
            with self.assertRaises(s.JobError): job.route(*request)

    def test_scope_and_exact_replacement(self):
        allowed={"src/a.cs"}
        src={"src/a.cs":"one two three"}
        def result(p,b,a):
            return json.dumps({"findings":"test","edits":[{"path":p,"old":b,"new":a}]})
        self.assertEqual(s.apply_result(result("src/a.cs","two","four"),src,allowed)[1],
                         {"src/a.cs":"one four three"})
        for p in ("../x.cs","src/b.cs","C:/Windows/x.cs","src/a.cs:secret"):
            with self.assertRaises(s.JobError): s.apply_result(result(p,"two","four"),src,allowed)
        with self.assertRaises(s.JobError): s.apply_result(result("src/a.cs","missing","new"),src,allowed)
        with self.assertRaises(s.JobError): s.apply_result(result("src/a.cs","one","four"),{"src/a.cs":"one one"},allowed)
        with self.assertRaises(s.JobError): s.apply_result(result("src/a.cs","one","new"),src,set())

    def test_path_and_secret_rules(self):
        for name in ("../Leaked.cs","assets/../../x.cs","src/mysecret.cs","src/.env","src/a.cs:foo",
                     "src/AUX.cs","src/obj/a.cs","src/a .cs/../f.cs"):
            self.assertFalse(s.allowed(name),name)
        self.assertTrue(s.allowed("src/Floor/Task.cs"))
        self.assertEqual(s.clean(b"a\r\nb"),"a\nb")

    def test_synthetic_key_headers_are_not_shared(self):
        # Generate header-only specimens; never keep a key or a key block in the repo.
        for kind in (b"", b"RSA "):
            with self.subTest(kind=kind):
                header = b"-" * 5 + b"BEGIN " + kind + b"PRIVATE KEY" + b"-" * 5
                self.assertIsNone(s.clean(b"ordinary text\n" + header + b"\n"))
        benign = b"The documentation says PRIVATE KEY without a PEM header."
        self.assertEqual(s.clean(benign), benign.decode("ascii"))

    def test_snapshots(self):
        with TemporaryDirectory(dir=job.HERE) as d:
            root=Path(d)
            (root/"a").mkdir();(root/"b").mkdir()
            live,prev,m=s.snapshot(job.FIXTURE,"working",root/"a")
            stage,sv,ms=s.snapshot(job.FIXTURE,"staged",root/"b")
            self.assertNotEqual(live["calculator.py"],prev["calculator.py"])
            self.assertEqual(stage,sv)
            self.assertNotEqual(m["snapshot"],ms["snapshot"])
            self.assertEqual((job.FIXTURE/"calculator.py").read_text(),live["calculator.py"])

    def test_prefers_measured_wall_time_and_ignores_fast_failures(self):
        self.assertEqual(routing.choose([],False,"serial")[0],"serial")
        a=[("serial",12,1,0)]*3+[("parallel",8,1,0)]*3
        self.assertEqual(routing.choose(a,False,"serial")[0],"parallel")
        self.assertEqual(routing.choose(a+[("parallel",1,0,0)],False,"serial")[0],"serial")
        self.assertEqual(routing.choose([("serial",10,1,1)]*7,True,"serial")[0],"parallel")

    def test_roslyn_resolves_overloads(self):
        with TemporaryDirectory(dir=job.HERE) as d:
            root=Path(d)
            env=backends.stage_env(root)
            source="class Billing { int Pick(int x) => x; int Pick(string x) => 1; int Run() => Pick(3); }"
            (root/"a.cs").write_text(source,encoding="utf-8")
            g=graph.build(root,{"a.cs":source},env)
            nodes={e["id"]:e["name"] for e in g["nodes"]}
            self.assertTrue(any("Run" in nodes[e["from"]] and "int" in nodes[e["to"]] for e in g["edges"]),nodes)
            self.assertFalse(any("Run" in nodes[e["from"]] and "string" in nodes[e["to"]] for e in g["edges"]))
            replaced=source.replace("Pick(3)",'Pick("other")')
            (root/"a.cs").write_text(replaced,encoding="utf-8")
            g=graph.build(root,{"a.cs":replaced},env)
            nodes={e["id"]:e["name"] for e in g["nodes"]}
            self.assertTrue(any("Run" in nodes[e["from"]] and "string" in nodes[e["to"]] for e in g["edges"]))
            self.assertFalse(any("Run" in nodes[e["from"]] and "int" in nodes[e["to"]] for e in g["edges"]))
            graph.save(root/"graph.html",g,"1234567890")
            self.assertNotIn('src="http',(root/"graph.html").read_text())

    def test_fixture_verifies_and_never_allows_imports(self):
        bad="def divide(a,b):\n    return a/b\n"
        good="def divide(a,b):\n    return 0 if b==0 else a/b\n"
        self.assertEqual(job.verify_fixture(bad,good)["status"],"verified")
        with self.assertRaises(s.JobError): job.verify_fixture(bad,"import os\n"+good)

if __name__=="__main__": unittest.main()
