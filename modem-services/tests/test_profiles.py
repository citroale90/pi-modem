"""Profile selection and service boundaries. No containers or hardware required."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import stack
from doctor import problems

TABLE = stack.profile_table((ROOT/"docker-compose.yml").read_text())


class Profiles(unittest.TestCase):
    def selected(self,*args):
        return stack.roles_for(TABLE,stack.selection(TABLE,args))

    def test_all_roles_individually_selectable(self):
        self.assertEqual(len(TABLE),20)
        self.assertEqual(set(self.selected("full")),set(TABLE))
        for service, labels in TABLE.items():
            with self.subTest(service=service):
                self.assertIn(service,self.selected(labels[0]))
                others=[row[0] for name,row in TABLE.items() if name!=service]
                # Services depended on by another role remain selected.
                if service not in ("postgresql","netbird","crowdsec"):
                    self.assertNotIn(service,self.selected(*others))

    def test_minimal_and_dependencies(self):
        self.assertEqual(set(self.selected("demo")),{"modem-ui"})
        self.assertEqual(set(self.selected("termix")),{"termix"})
        self.assertEqual(set(self.selected("autoheal")),{"autoheal"})
        self.assertEqual(set(self.selected("netbird-dashboard")),{"netbird","netbird-dashboard"})
        self.assertEqual(set(self.selected("authentik-worker")),{"worker","postgresql"})
        self.assertEqual(set(self.selected("voice","sms")),{"caddy","modem-ui","telephone-service","sms-service"})
        self.assertNotIn("autoheal",self.selected("modem","self-healing"))
        self.assertNotIn("sms-service",self.selected("modem","management","terminal"))

    def test_selection_and_migration(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{},clear=True):
            path = Path(d)/".env"
            with patch.object(stack,"ENV",path):
                path.write_text("PDM_PROFILES=modem,sms\n")
                self.assertEqual(set(self.selected()),{"modem-ui","sms-service"})
                path.write_text("PDM_PROFILES=full\nCOMPOSE_PROFILES=termix\n")
                self.assertEqual(set(self.selected()),{"termix"})
                for value in ("unknown","demo,modem","*","voice,,sms","voice, sms",
                              "termix\nCOMPOSE_PROFILES=full","$(echo full)"):
                    path.write_text("COMPOSE_PROFILES="+value+"\n")
                    with self.assertRaises(SystemExit):
                        self.selected()

    def test_credential_checks(self):
        stack.validate({"modem-ui":{},"termix":{}})
        with self.assertRaisesRegex(SystemExit,"PDM_OIDC_CLIENT"):
            stack.validate({"netbird-dashboard":{"environment":{}}})
        with self.assertRaisesRegex(SystemExit,"PDM_PG_PASSWORD"):
            stack.validate({"postgresql":{"environment":{"POSTGRES_PASSWORD":""}}})
        self.assertEqual(list(problems({"autoheal":{}})),[])

    def test_privileges(self):
        def features(*labels):
            return stack.capabilities(labels,self.selected(*labels))
        self.assertFalse(features("demo"))
        self.assertNotIn("management",features("modem","sms"))
        self.assertIn("qmi",features("sms"))
        self.assertNotIn("qmi",features("voice"))
        self.assertNotIn("apk",features("full"))
        self.assertIn("management",features("recovery"))
        self.assertIn("management",features("full"))

    def test_plan_never_stops_and_apply_only_stops_excluded(self):
        cli=Mock(engine="docker")
        model={"name":"example","services":{"termix":{}}}
        with patch.object(stack,"tracked",return_value={
                "termix":("a","running"),"vaultwarden":("b","running"),
                "sms-service":("c","exited")}),patch.object(stack.sp,"run") as run:
            stack.reconcile(cli,model,TABLE,False)
            cli.call.assert_not_called()
            run.assert_not_called()
            stack.reconcile(cli,model,TABLE,True)
            run.assert_called_once_with(["docker","stop","b"],check=True)


if __name__=="__main__":
    unittest.main()
