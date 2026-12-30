import json
import os
import pathlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from starlette.testclient import TestClient
import server
import store

class MCPTests(unittest.TestCase):
    def test_toggle_and_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"vault.sqlite"
            with sqlite3.connect(db) as con:
                con.executescript("""
                CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
                CREATE TABLE channels(id INTEGER PRIMARY KEY,name TEXT);
                CREATE TABLE sources(id INTEGER PRIMARY KEY,channel_id INTEGER,platform TEXT,url TEXT,enabled INTEGER,last_scan REAL,last_live REAL,last_post_id TEXT,error TEXT);
                CREATE TABLE posts(source_id INTEGER,post_id TEXT,author TEXT,text TEXT,posted TEXT,url TEXT,saved REAL);
                CREATE TABLE jobs(id INTEGER PRIMARY KEY,channel_id INTEGER,title TEXT,kind TEXT,status TEXT,created REAL,updated REAL,source_id INTEGER);
                INSERT INTO channels VALUES(1,'Fixture');
                INSERT INTO sources VALUES(1,1,'twitter','https://x.com/example',1,0,0,'10',NULL);
                INSERT INTO posts VALUES(1,'10','example','fixture post','2026-12-30','https://x.com/example/status/10',1);
                """)
            with patch.object(store,"DB",db),patch.dict(os.environ,{"MCP_ENABLED":"false"}),TestClient(server.app,base_url="http://127.0.0.1:8081") as client:
                headers={"Accept":"application/json, text/event-stream"}
                def rpc(method,params):
                    return client.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,"method":method,"params":params})
                init={"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"fixture","version":"1"}}
                self.assertEqual(rpc("initialize",init).status_code,403)
                with sqlite3.connect(db) as con:
                    con.execute("INSERT INTO settings VALUES('runtime:MCP_ENABLED','true')")
                res=rpc("initialize",init)
                self.assertEqual(res.status_code,200,res.text)
                headers["MCP-Protocol-Version"]=res.json()["result"]["protocolVersion"]
                tools=rpc("tools/list",{}).json()["result"]["tools"]
                names={t["name"] for t in tools}
                expected={"list_x_sources","read_x_posts"}
                if not server.X_ONLY:expected|={"list_sources","list_recent_jobs"}
                self.assertEqual(names,expected)
                result=rpc("tools/call",{"name":"read_x_posts","arguments":{"handle":"example","limit":20}})
                self.assertIn("fixture post",result.text)
                self.assertNotIn("cookie",result.text.lower())
                with sqlite3.connect(db) as con:
                    con.execute("UPDATE settings SET value='false'")
                self.assertEqual(rpc("tools/list",{}).status_code,403)
                with sqlite3.connect(db) as con:
                    con.execute("UPDATE settings SET value='broken json'")
                self.assertEqual(rpc("tools/list",{}).status_code,403)
                with patch.object(store,"DB",Path(tmp)/"missing.sqlite"):
                    self.assertEqual(rpc("tools/list",{}).status_code,403)

if __name__=="__main__":
    unittest.main()
