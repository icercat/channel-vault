import http.client
import importlib.util
import os
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

class AuthTests(unittest.TestCase):
    def test_identity_boundary(self):
        spec=importlib.util.spec_from_file_location("vault_auth",Path(__file__).parent/"auth"/"auth.py")
        auth=importlib.util.module_from_spec(spec)
        with patch.dict(os.environ,{"WEB_PASSWORD":"fixture-password","TAILSCALE_OWNER_LOGIN":"owner@example.test"}):
            spec.loader.exec_module(auth)
        server=auth.ThreadingHTTPServer(("127.0.0.1",0),auth.H)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def check(headers=None,duplicates=False):
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
            try:
                if duplicates:
                    conn.putrequest("GET","/check")
                    conn.putheader("Tailscale-User-Login","owner@example.test")
                    conn.putheader("Tailscale-User-Login","other@example.test")
                    conn.endheaders()
                else:conn.request("GET","/check",headers=headers or {})
                res=conn.getresponse();res.read()
                return res.status, bool(res.getheader("X-Upstream-Auth"))
            finally:conn.close()
        try:
            self.assertEqual(check(),(403,False))
            self.assertEqual(check({"Tailscale-User-Login":"other@example.test"}),(403,False))
            self.assertEqual(check(duplicates=True),(403,False))
            self.assertEqual(check({"Tailscale-User-Login":"owner@example.test"}),(200,True))
            auth.TS_OWNER=""
            self.assertEqual(check({"Tailscale-User-Login":"owner@example.test"}),(401,False))
        finally:server.shutdown();server.server_close();thread.join()

if __name__=="__main__":
    unittest.main()
