"""Content Factory: draft creation, recovery and publication history, no workers."""
from pathlib import Path
from contextlib import closing
from datetime import datetime
import hashlib, json, sqlite3, unicodedata, uuid
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

DATA = Path(__file__).resolve().parents[2] / "data"
router = APIRouter(prefix="/factory-v4")


def conn(name, create=False):
    c = sqlite3.connect((DATA / name).as_uri()+("?mode=rwc" if create else "?mode=ro"),uri=True,timeout=6)
    c.row_factory = sqlite3.Row
    return c


def stamp():
    return datetime.now().astimezone().isoformat(timespec="microseconds")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",",":"))


def fail(msg):
    raise HTTPException(409, msg)


class Tag(BaseModel):
    material_id: int = Field(gt=0)
    kind: Literal["text","account","location"]="text"
    text: str = Field(default="",max_length=2000)
    target: str = Field(default="",max_length=250)
    x: float = Field(ge=.03,le=.97)
    y: float = Field(ge=.03,le=.97)


class Copy(BaseModel):
    platform: Literal["xhs","douyin",""]=""
    material_ids: list[int] = Field(default_factory=list,max_length=9)
    title: str = Field(default="",max_length=3000)
    topic: str = Field(default="",max_length=5000)
    style: str = Field(default="",max_length=2000)
    body: str = Field(default="",max_length=30000)
    comment: str = Field(default="",max_length=5000)
    hashtags: list[str] = Field(default_factory=list,max_length=120)
    image_tags: list[Tag] = Field(default_factory=list,max_length=36)


class Manual(Copy):
    client_token: str = Field(min_length=8,max_length=80,pattern="^[a-zA-Z0-9_-]+$")


def data_for(obj):
    return obj.model_dump() if hasattr(obj,"model_dump") else obj.dict()


def media(ids):
    if not ids:
        return {}
    if len(set(ids))!=len(ids) or any(x<=0 or x>2**63-1 for x in ids):
        fail("素材编号无效或重复")
    with closing(conn("app.db")) as c:
        return {r["id"]:r for r in c.execute("select id,kind,path from materials where id in ("+",".join("?"*len(ids))+")",ids)}


@router.post("/manual")
def manual(d:Manual):
    from studio_v9 import validate_copy
    validate_copy(d.platform,d.title,d.body,d.hashtags)
    if d.platform=="douyin" and d.comment.strip():fail("抖音不支持首评，请清空后保存")
    if not d.platform or not (d.title.strip() or d.body.strip() or d.topic.strip()):
        fail("请选择平台，并填写主题、标题或正文")
    if len(d.title)>160 or len(d.body)>5000 or len(d.comment)>500 or len(d.topic)>1000 or len(d.style)>200:
        fail("请检查长度上限（标题 160、正文 5000、首评 500、主题 1000、风格 200）")
    if len(d.hashtags)>12 or any(len(t)>40 for t in d.hashtags):
        fail("话题最多 12 个，每个最多 40 字")
    refs=media(d.material_ids)
    import cleanup_api
    if len(refs)!=len(d.material_ids) or any(str(k) in cleanup_api.hidden("media") for k in refs):
        fail("请移除缺失或已清理的素材")
    tags=[]
    for t in d.image_tags:
        if d.platform!="xhs" or t.material_id not in refs or refs[t.material_id]["kind"]!="image":
            fail("标记与平台或图片不匹配")
        if not t.text.strip() or len(t.text)>40 or len(t.target)>120 or sum(v["material_id"]==t.material_id for v in tags)>=4:
            fail("请检查标记文字和数量，每张图最多四个标记")
        tags.append(data_for(t))
    payload=data_for(d)
    token="manual-"+hashlib.sha256(encode(payload).encode()).hexdigest()
    now=stamp()
    with closing(conn("content_pack_ext.db",True)) as c, c:
        c.execute("begin immediate")
        old=c.execute("select package_id from publish_packages where client_token=?",(token,)).fetchone()
        if old:
            return {"package_id":old[0],"duplicate":True}
        pid=uuid.uuid4().hex
        c.execute("""insert into publish_packages(package_id,client_token,platform,topic,style,material_ids_json,title,body,hashtags_json,comment,image_tags_json,generation_status,model,confirmed,created_at,updated_at)
        values(?,?,?,?,?,?,?,?,?,?,?,'done','manual',0,?,?)""",
        (pid,token,d.platform,d.topic.strip() or d.title.strip() or "手动创作",d.style,encode(d.material_ids),d.title.strip(),d.body.strip(),encode(d.hashtags),d.comment.strip(),encode(tags),now,now))
        c.execute("insert into publish_package_events(package_id,action,detail,created_at) values(?,?,?,?)",(pid,"manual","手动建稿，未确认、未发布",now))
    return {"package_id":pid,"duplicate":False}


class Recovery(BaseModel):
    key: str = Field(pattern="^[a-zA-Z0-9_-]{8,80}$")
    rev: int = Field(gt=0,lt=2**53)
    step: int = Field(ge=1,le=6)
    manual: bool
    skip: bool
    draft: Copy


class Removal(BaseModel):
    key: str = Field(pattern="^[a-zA-Z0-9_-]{8,80}$")
    rev: int = Field(gt=0,lt=2**53)


def recovery_db():
    c=conn("factory_recovery.db",True)
    c.execute("create table if not exists recovery(id text primary key, rev integer, saved text, payload text)")
    return c


@router.get("/recovery")
def recover():
    if not (DATA/"factory_recovery.db").is_file():
        return {"items":[]}
    with closing(recovery_db()) as c:
        return {"items":[dict(json.loads(row["payload"]),saved=row["saved"]) for row in c.execute(
            "select payload,saved from recovery where payload<>'' order by saved desc limit 30")]}


@router.post("/recovery")
def remember(body:Recovery):
    now=stamp()
    payload=encode(data_for(body))
    if len(payload)>75000:
        fail("稿件太长，暂存失败")
    with closing(recovery_db()) as c, c:
        c.execute("begin immediate")
        old=c.execute("select rev,payload from recovery where id=?",(body.key,)).fetchone()
        if old and (not old["payload"] or old["rev"]>body.rev or old["rev"]==body.rev and old["payload"]!=payload):
            fail("已保留更新的暂存记录")
        c.execute("insert or replace into recovery values(?,?,?,?)",(body.key,body.rev,now,payload))
        c.execute("update recovery set payload='' where id in (select id from recovery where payload<>'' order by saved desc limit -1 offset 30)")
    return {"saved":now}


@router.post("/forget")
def forget(body:Removal):
    with closing(recovery_db()) as c,c:
        c.execute("begin immediate")
        row=c.execute("select rev from recovery where id=?",(body.key,)).fetchone()
        if row and row["rev"]>body.rev:
            fail("暂存记录已更新，请刷新列表")
        c.execute("insert or replace into recovery values(?,?,?,'')",(body.key,body.rev,stamp()))
    return {"ok":True}


def normalized(s):
    return " ".join(unicodedata.normalize("NFKC",str(s or "")).casefold().split())


def file_digest(snapshot):
    ids=snapshot.get("material_ids") or []
    if len(ids)!=1:
        return ""
    row=media(ids).get(ids[0])
    if not row or row["kind"]!="image":
        return ""
    f=Path(row["path"] or "").resolve()
    if f.parent==(DATA/"materials").resolve() and f.is_file() and f.stat().st_size<=8*1024*1024:
        return hashlib.sha256(f.read_bytes()).hexdigest()
    return ""

class Inspection(BaseModel):
    version_id: str = Field(default="",max_length=80)
    device_id: int = Field(default=0,ge=0,le=1000000)
    draft: Copy | None = None


def matches(c,snapshot,device_id):
    platform=snapshot.get("platform")
    body=normalized(snapshot.get("body"))
    title=normalized(snapshot.get("title"))
    ids=snapshot.get("material_ids") or []
    digest=snapshot.get("media_sha256")
    records=[]
    if not platform:
        return {"matches":[],"blocked":False}
    for row in c.execute("""select job_id,platform,device_id,state,created_at,snapshot_json,publish_attempted from publish_jobs
      where mode='live' and state not in ('prepared','simulated') and
      (publish_attempted=1 or state in ('unknown','verified','publishing','verifying'))
      order by created_at desc"""):
        old=json.loads(row["snapshot_json"] or "{}")
        other=old.get("media_sha256")
        same_img=bool(digest==other) if digest and other else bool(ids and ids==old.get("material_ids"))
        same_text=bool(body and body==normalized(old.get("body")))
        if not (same_img or same_text):
            continue
        same_title=title==normalized(old.get("title"))
        exact=bool(same_img and same_title and same_text)
        blocked=bool(exact and row["platform"]==platform and row["device_id"]==device_id)
        records.append(dict(job=row["job_id"],date=row["created_at"],platform=row["platform"],device=row["device_id"],
                            state=row["state"],image=same_img,text=same_text,exact=exact,block=blocked))
    records.sort(key=lambda r:(r["block"],r["exact"]),reverse=True)
    return {"blocked":any(r["block"] for r in records),"matches":records[:8],"total":len(records)}


def guard(c,snapshot,device_id):
    if matches(c,snapshot,device_id)["blocked"]:
        fail("同平台、同设备已有相同图片、标题和正文的发布或待核记录，请先核对回执")


@router.post("/check")
def inspect(body:Inspection):
    if body.version_id:
        with closing(conn("content_auto_ext.db")) as db:
            row=db.execute("select snapshot_json from package_versions where version_id=?",(body.version_id,)).fetchone()
        if not row:
            fail("确认版本不存在，请刷新")
        snapshot=json.loads(row[0])
    elif body.draft:
        snapshot=data_for(body.draft)
        snapshot["media_sha256"]=file_digest(snapshot)
    else:
        fail("请选择稿件")
    with closing(conn("publish_ext.db")) as c:
        return matches(c,snapshot,body.device_id)
