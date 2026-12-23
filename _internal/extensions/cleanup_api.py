"""Shared, reversible visibility for Content Factory lists. Source DBs are read-only."""
import json, sqlite3, hashlib
from contextlib import closing
from datetime import datetime
from itertools import islice
from pathlib import Path
from fastapi import HTTPException
from pydantic import BaseModel

DATA = Path(__file__).resolve().parents[2] / "data"

def store():
    return DATA / "factory_bin.db"

def query(file, sql):
    with closing(sqlite3.connect((DATA/file).as_uri()+"?mode=ro",uri=True,timeout=3)) as c:
        c.row_factory=sqlite3.Row
        return [dict(r) for r in c.execute(sql)]

def hidden(kind):
    if not store().exists():
        return set()
    with closing(sqlite3.connect(store().as_uri()+"?mode=ro",uri=True)) as c:
        if not c.execute("select 1 from sqlite_master where name='bin'").fetchone():
            return set()
        return {r[0] for r in c.execute("select item from bin where kind=?",(kind,))}

def visible(rows,kind,key,limit=None):
    skip=hidden(kind)
    return list(islice((r for r in rows if str(r[key]) not in skip),limit))

def refs(obj):
    if isinstance(obj,list):
        for value in obj:
            yield from refs(value)
    elif isinstance(obj,dict):
        for k,v in obj.items():
            if k.endswith("material_id") or k=="material_ids":
                for mid in v if isinstance(v,list) else [v]:
                    if mid:
                        yield int(mid)
            else:
                yield from refs(v)

def scan(trash):
    import materials_api
    rows=[]
    def add(kind,key,title,info,stamp,lock="",fingerprint=""):
        key=str(key)
        name=kind+":"+key
        token=hashlib.sha256(json.dumps([name,title,info,stamp,lock,fingerprint,trash.get(name)],ensure_ascii=False).encode()).hexdigest()
        rows.append(dict(key=name,title=title,info=info,date=stamp,lock=lock,token=token,removed=trash.get(name,"")))

    used={}
    def protect(ids,reason):
        for mid in ids:
            used.setdefault(int(mid),reason)
    for table in ("campaigns","content_drafts","hid_mm1_receipts"):
        protect([r["material_id"] for r in query("app.db","select material_id from "+table+" where material_id is not null")],"已有任务或草稿引用")
    for r in query("app.db","select payload from commands where status not in ('done','cancelled','failed')"):
        protect(refs(json.loads(r["payload"] or "{}")),"指令执行中")
    auto="content_auto_ext.db"
    versions=set()
    for v in query(auto,"select package_id,snapshot_json from package_versions"):
        versions.add(v["package_id"])
        protect(refs(json.loads(v["snapshot_json"])),"确认版本引用")
    for p in query("content_pack_ext.db","select * from publish_packages order by updated_at desc"):
        pid=p["package_id"]
        state=p["generation_status"]
        lock="已有确认版本" if p["confirmed"] or pid in versions else "" if state in ("done","failed") else "生成中或结果待核对"
        protect(json.loads(p["material_ids_json"]),"稿件引用（含回收站）")
        add("pack",pid,p["title"] or p["topic"] or pid,("小红书" if p["platform"]=="xhs" else "抖音")+(" · 生成失败" if state=="failed" else " · 稿件"),p["updated_at"],lock,str(p))
    for job in query("production_ext.db","select * from production_jobs order by created_at desc"):
        state=job["status"]
        lock="" if state in ("done","failed","cancelled") else "制作中或待核对"
        if lock:
            protect(refs(json.loads(job["payload_json"])),"正在制作")
        names={"motion":"动态合成","motion_photo":"实况图","image":"图片生成","video":"视频生成"}
        add("job",job["job_id"],names.get(job["kind"],job["kind"])+" · "+job["job_id"][:10],{"done":"制作完成","failed":"制作失败","cancelled":"已取消"}.get(state,state),job["created_at"],lock)
    linked={r["job_id"] for r in query(auto,"select job_id from content_runs where job_id<>''")}
    for j in query("publish_ext.db","select job_id,platform,device_id,mode,state,snapshot_json,created_at from publish_jobs order by created_at desc"):
        if j["snapshot_json"]:
            protect(refs(json.loads(j["snapshot_json"])),"发布快照引用")
        if j["mode"]=="dry_run" and j["state"]=="simulated":
            add("sim",j["job_id"],("小红书" if j["platform"]=="xhs" else "抖音")+" · "+str(j["device_id"])+" 号机","试运行完成 · "+j["job_id"][:10],j["created_at"],"关联流水线回执" if j["job_id"] in linked else "")
    for m in materials_api.read_materials():
        if m["group"] not in ("social","pending"):
            continue
        mid=m["id"]
        add("media",mid,"#"+str(mid)+"  "+m["title"],("抖红" if m["group"]=="social" else "待整理")+" · "+m["kind"],m["created_at"],used.get(mid,""),m["group_source"])
    return rows

class Change(BaseModel):
    action: str
    items: dict[str,str]

def bin_state(c):
    return {kind+":"+item:stamp for kind,item,stamp in c.execute("select kind,item,stamp from bin")}

def inventory():
    trash={}
    if store().exists():
        with closing(sqlite3.connect(store())) as c:
            if c.execute("select 1 from sqlite_master where name='bin'").fetchone():
                trash=bin_state(c)
    return {"items":scan(trash)}

def change(body: Change):
    if body.action not in ("remove","restore") or not 1<=len(body.items)<=200:
        raise HTTPException(400,"每批请选择 1 至 200 条")
    remove=body.action=="remove"
    with closing(sqlite3.connect(store(),timeout=4)) as c, c:
        c.execute("create table if not exists bin(kind text,item text,stamp text,primary key(kind,item))")
        c.execute("begin immediate")
        rows={r["key"]:r for r in scan(bin_state(c))}
        for key,token in body.items.items():
            r=rows.get(key)
            if not r or r["token"]!=token or bool(r["removed"])==remove:
                raise HTTPException(409,"列表已变化，请刷新后重选")
            if remove and r["lock"]:
                raise HTTPException(409,"已保护，无法清理："+r["lock"])
        for key in body.items:
            kind,item=key.split(":",1)
            if remove:
                c.execute("insert into bin values(?,?,?)",(kind,item,datetime.now().isoformat()))
            else:
                c.execute("delete from bin where kind=? and item=?",(kind,item))
    return {"ok":True,"count":len(body.items)}
