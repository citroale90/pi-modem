"""Offline checks. No sockets, real .env files, or devices."""
import importlib.util
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
CAT = ROOT / "config"


def module(rel):
    spec = importlib.util.spec_from_file_location("subject", ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Modules(unittest.TestCase):
    def stack(self, *args):
        return sp.check_output([ROOT / "stack","catalog",*args], text=True,
                               env=dict(os.environ,PDM_PROFILES="demo")).splitlines()

    def test_init_preserves_local_config(self):
        with TemporaryDirectory() as d:
            base=Path(d)
            script=base/"stack"
            script.write_bytes((ROOT/"stack").read_bytes())
            example=base/".env.example"
            example.write_bytes((ROOT/".env.example").read_bytes())
            env=base/".env"
            sp.check_output(["sh",script,"init"])
            self.assertEqual(env.read_bytes(), example.read_bytes())
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            env.write_text("PDM_PROFILES=modem\n")
            sp.check_output(["sh",script,"init"])
            self.assertEqual(env.read_text(),"PDM_PROFILES=modem\n")

    def test_doctor_demo(self):
        doctor = module("tools/doctor.py")
        env = dict(PDM_PROFILES="", PDM_HOST="localhost", PDM_PREFIX="+39")
        ui = dict(environment=env,volumes=[])
        self.assertEqual(list(doctor.problems({"modem-ui":ui})),[])
        ui["volumes"].append(dict(type="bind",source="/",target="/host"))
        self.assertTrue(list(doctor.problems({"modem-ui":ui})))
        ui["volumes"].clear()
        env["PDM_HOST"]="https://example.org"
        self.assertTrue(list(doctor.problems({"modem-ui":ui})))

    def test_selection(self):
        self.assertEqual(len(self.stack("demo")),1)
        self.assertEqual(len(self.stack("full")),20)
        self.assertEqual(self.stack("apk"),self.stack("voice","sms"))
        self.assertEqual(len(self.stack("recovery","management","recovery")),3)

    def test_substitution(self):
        ui = module("services/modem-ui/service_catalog.py")
        with TemporaryDirectory() as d:
            base=Path(d)
            script=base / "catalog.awk"
            script.write_bytes((CAT/"catalog.awk").read_bytes())
            registry=base / "services.env"
            registry.write_text(
                "SVC_APP=app-v2|view,diag,heal|healthy|app|App locale|apps\n"
                "SVC_DB=store|view,external|running|db||data\n"
                "SVC_OFF=unused|view|off|unused||apps\n")
            checks=base / "checks.conf"
            checks.write_text("app|container_running|app||app,db\n")
            with unittest.mock.patch.dict(os.environ, PDM_MODULES="app"):
                table=ui.load(base)
                self.assertEqual(set(table),{"app","db"})
                self.assertEqual(table["app"]["container"],"app-v2")
                self.assertNotIn("restart",table["db"]["flags"])
                result=sp.check_output(["awk","-v","checks=1","-f",script,registry,checks],text=True)
            self.assertEqual(result,"app|container_healthy|app-v2||app-v2\ndb|container_running|store||\n")

    def test_invalid(self):
        for bad in ["SVC_APP=$(exit)|view|running|app||apps",
                    "SVC_APP=app|action|healthy|app||apps",
                    "SVC_MODEM_UI=app|view,action|running|app||apps",
                    "SVC_APP=app|view|unknown|app||apps",
                    "SVC_APP=app|view|running|app||apps\nSVC_TWO=app|view|off|other||apps"]:
            with self.subTest(bad=bad):
                r=sp.run(["awk","-f",CAT/"catalog.awk","-"],input=bad+"\n",text=True,
                         capture_output=True,env=dict(os.environ,PDM_MODULES=""))
                self.assertNotEqual(r.returncode,0)

    def test_router(self):
        router=module("services/eth-server/router.py")
        with self.assertRaises(ValueError):
            router.plan("eth0","eth0","192.0.2.1/24","1.1.1.1")
        rules,cmd=router.plan("lan1","wan1","192.0.2.1/24","1.1.1.1")
        self.assertIn("--interface=lan1",cmd)
        self.assertTrue(all("-F" not in rule and "-A" in rule for rule in rules))


if __name__ == "__main__":
    unittest.main()
