import os
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(os.environ.get("VAULT_DB", "/vault/vault.sqlite"))

def connection():
    con=sqlite3.connect(DB.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)
    con.row_factory=sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    return con

def sources():
    with closing(connection()) as con:
        return [dict(r) for r in con.execute(
            "SELECT url,enabled,last_scan,last_live,last_post_id,CASE WHEN error IS NULL OR error='' THEN 0 ELSE 1 END AS scan_error "
            "FROM sources WHERE platform='twitter' ORDER BY id")]

def posts(handle,limit=20):
    handle=handle.strip().lstrip("@").lower()
    if not re.fullmatch(r"[a-z0-9_]{1,15}",handle):
        raise ValueError("Invalid X handle")
    if not isinstance(limit,int) or isinstance(limit,bool) or not 1<=limit<=100:
        raise ValueError("limit must be 1 to 100")
    urls=[f"https://x.com/{handle}",f"https://twitter.com/{handle}"]
    with closing(connection()) as con:
        return [dict(r) for r in con.execute(
            "SELECT p.post_id,p.author,p.text,p.posted,p.url,p.saved FROM posts p "
            "JOIN sources s ON s.id=p.source_id WHERE s.platform='twitter' "
            "AND lower(s.url) IN (?,?) AND lower(p.author)=? "
            "ORDER BY length(p.post_id) DESC,p.post_id DESC LIMIT ?",(*urls,handle,limit))]

def enabled():
    # Fail closed: no DB, missing tables or malformed setting disables MCP.
    try:
        with closing(connection()) as con:
            row=con.execute("SELECT value FROM settings WHERE key='runtime:MCP_ENABLED'").fetchone()
            return json.loads(row[0]) is True if row else os.getenv('MCP_ENABLED','false').lower()=='true'
    except (sqlite3.Error,ValueError,OSError):
        return False

def all_sources():
    with closing(connection()) as con:
        return [dict(r) for r in con.execute(
          "SELECT s.id,s.channel_id,s.platform,s.enabled,s.last_scan,s.last_live,"
          "CASE WHEN s.error IS NULL OR s.error='' THEN 0 ELSE 1 END AS scan_error,"
          "c.name AS channel_name FROM sources s JOIN channels c ON s.channel_id=c.id ORDER BY s.id LIMIT 1000")]

def recent_jobs(limit=20):
    if not isinstance(limit,int) or isinstance(limit,bool) or not 1<=limit<=100:
        raise ValueError("limit must be 1 to 100")
    with closing(connection()) as con:
        return [dict(r) for r in con.execute(
          "SELECT j.id,j.channel_id,j.title,j.kind,j.status,j.created,j.updated,s.platform "
          "FROM jobs j LEFT JOIN sources s ON j.source_id=s.id ORDER BY j.id DESC LIMIT ?",(limit,))]
