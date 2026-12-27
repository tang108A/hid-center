"""F7. Read the F6 index in place. Materialize only an explicitly chosen input."""
import json, sqlite3, uuid, shutil, re
from contextlib import closing
from pathlib import Path
from typing import Literal
from fastapi import APIRouter
import cleanup_api, materials_api as media, story_api as story
from story_api import fail, pack, digest
import studio_v9 as plus
router=APIRouter(prefix='/factory-v6/bridge')
MIMES={**media.ALLOWED,'.mp4':'video/mp4'}
def usable(x):
    return (x['group'] in (2,4) and x['kind'] in ('image','video')
        and Path(x['rel']).suffix.lower() in MIMES and (x['kind']=='video' or x['size']<=media.MAX_FILE))

@router.get('/catalog')
def catalog():
    data=story.library()
    return dict(groups=data['groups'],duplicates=data['duplicates'],exists=data['exists'],
        items=[dict(id=x['id'],name=Path(x['rel']).name,group=x['group'],kind=x['kind'],
                    select=usable(x) and data['studio']['clips'].get(x['sha'],{}).get('usage') not in ('停用','辅助'),copies=x['copies'],scene=x['tags'].get('scene',''),
                    rights=x['tags'].get('rights','待核对')) for x in data['items']],
        samples=[dict(id=x['id'],name=x['edit']['title'],locked=bool(x['frozen']),still=x['still'],
                    line=x['plan']['line'],legacy=x.get('legacy'),test=x.get('test'),w2=x.get('imported','')) for x in data['samples']])

def origin(c,kind,key):
    if kind=='asset':
        a=story.asset(c,key)
        if plus.get(c,'clip').get(a['sha'],{}).get('usage') in ('停用','辅助'):fail('该素材不可选作主体')
        if not usable(a):fail('仅可选用原素材目录的常规图片或 MP4，图片需在 8 MB 内')
        f=story.path_for(a['rel'])
        return f,a['sha'],a['kind'],f.stem,[a],None
    if not re.fullmatch('[0-9a-f]{32}',key):fail('无效的样品编号')
    row=c.execute('select info,frozen,metrics from samples where id=?',(key,)).fetchone()
    if not row or not row[1]:fail('请先在样品库人工核对并锁定这份样品')
    z=story.sample(row)
    plus.allowed(c,z)
    base=story.WORK/'samples'/key
    f=base/z['output']
    if z['id']!=key or f.parent!=base or f.resolve()!=f or not f.is_file() or digest(f)!=z['sha']:
        fail('样品文件已变化或不存在，请重新核对')
    sources=list(z['sources'].values())
    if not sources or not z['edit']['title'].strip() or not z['edit']['body'].strip():fail('样品缺少来源、标题或正文')
    for old in sources:
        if story.asset(c,old['id'])['sha']!=old['sha']:fail('样品原素材发生变化')
    return f,z['sha'],'image' if z['still'] else 'video',z['edit']['title'],sources,z

def new_package(c,z,mid,token):
    pid=uuid.uuid4().hex
    edit=z['edit'];stamp=story.now()
    tags=[]
    if z['still'] and z['tag']:
        tags.append(dict(material_id=mid,kind='text',text=z['tag'],target='',x=edit['x'],y=edit['y']))
    c.execute("""insert into packs.publish_packages(package_id,client_token,platform,topic,material_ids_json,
        title,body,hashtags_json,comment,image_tags_json,generation_status,model,confirmed,created_at,updated_at)
        values(?,?,?,?,?,?,?,?,'',?,'done','manual',0,?,?)""",
        (pid,token,'xhs' if z['still'] else 'douyin',edit['title'],pack([mid]),edit['title'],
         edit['body'],pack(z['idea']['hashtags']),pack(tags),stamp,stamp))
    c.execute("insert into packs.publish_package_events(package_id,action,detail,created_at) values(?,?,?,?)",
        (pid,'manual','故事工坊锁定样品 '+z['id']+' 转入待确认稿，未发布',stamp))
    return pid

@router.post('/take/{kind}/{key}')
def take(kind:Literal['sample','asset'],key:str):
    with story.exclusive(),story.db() as index:
        f,sha,typ,title,sources,z=origin(index,kind,key)
        suffix=f.suffix.lower()
        if suffix not in MIMES or not MIMES[suffix].startswith(typ+'/') or (typ=='image' and f.stat().st_size>media.MAX_FILE):
            fail('不支持的文件格式或大小')
        media.init_storage()
        token='f7-sample-'+key
        dest=None
        refs={x['id']:x['sha'] for x in sources}
        groups={int(x['id']):x['group'] for x in media.read_materials()}
        with closing(sqlite3.connect(media.APP_DB.as_uri()+'?mode=rw',uri=True,timeout=6)) as c:
            c.execute('attach database ? as mg',(str(media.EXT_DB),))
            c.execute('attach database ? as packs',(str(media.DATA/'content_pack_ext.db'),))
            c.execute('begin immediate')
            try:
                c.execute('create table if not exists mg.f7_sources(mid integer primary key, sha text unique, refs text not null)')
                row=c.execute('select mid,refs from mg.f7_sources where sha=?',(sha,)).fetchone()
                if row:
                    mid=row[0];refs.update(json.loads(row[1]))
                    stored=c.execute('select path from materials where id=?',(mid,)).fetchone()
                    if not stored or not stored[0] or not valid_file(stored[0],sha):
                        fail('已选入的素材丢失或被改动，请先检查素材库')
                else:
                    mid=None
                    for n,path in c.execute('select id,path from materials where kind=? and path is not null',(typ,)):
                        if groups.get(n)=='social' and path and valid_file(path,sha,f.stat().st_size):
                            mid=n;break
                if mid is not None:
                    if str(mid) in cleanup_api.hidden('media') or groups.get(mid)!='social':
                        fail('此素材已移走，请先从回收站恢复或检查抖红分组')
                else:
                    media.MEDIA_DIR.mkdir(exist_ok=True)
                    target=media.MEDIA_DIR/('f7_'+uuid.uuid4().hex+suffix)
                    with f.open('rb') as inp,target.open('xb') as op:
                        dest=target
                        shutil.copyfileobj(inp,op)
                    if digest(target)!=sha:fail('复制校验未通过，请重新扫描')
                    stamp=media.now_text()
                    mid=c.execute('insert into materials(title,kind,content,path,mime,created_at) values(?,?,?,?,?,?)',
                        (title[:120],typ,'effect=F7',str(target),MIMES[suffix],stamp)).lastrowid
                    c.execute("insert into mg.material_groups values(?,'social',?)",(mid,stamp))
                if not c.execute('insert into mg.f7_sources values(?,?,?) on conflict(mid) do update set refs=excluded.refs where sha=excluded.sha',
                          (mid,sha,pack(refs))).rowcount:fail('来源指纹冲突，请核对素材')
                pid=None;duplicate=mid is not None and dest is None
                if z:
                    prior=c.execute('select package_id from packs.publish_packages where client_token=?',(token,)).fetchone()
                    duplicate=bool(prior)
                    pid=prior[0] if prior else new_package(c,z,mid,token)
                    if pid in cleanup_api.hidden('pack'):fail('此备稿在回收站中，请先恢复')
                c.commit()
            except Exception:
                c.rollback()
                if dest is not None:dest.unlink(missing_ok=True)
                raise
        return dict(ok=True,material_id=mid,package_id=pid,duplicate=duplicate)

def valid_file(path,sha,size=None):
    f=Path(path)
    return (f.resolve()==f and f.parent==media.MEDIA_DIR and f.is_file()
            and (size is None or f.stat().st_size==size) and digest(f)==sha)

def links():
    with closing(sqlite3.connect(media.EXT_DB.as_uri()+'?mode=ro',uri=True)) as c:
        if not c.execute("select 1 from sqlite_master where name='f7_sources'").fetchone():return {}
        return {m:(s,json.loads(r)) for m,s,r in c.execute("select mid,sha,refs from f7_sources")}

def rights(c,refs,verify=False):
    if not refs:return '缺少来源记录'
    for key,sha in refs.items():
        row=c.execute('select info from tags where sha=?',(sha,)).fetchone()
        tag=json.loads(row[0]) if row else {}
        if tag.get('rights')!='已核对' or not tag.get('scope') or not tag.get('proof'):
            return '原素材仅限内部使用' if tag.get('rights')=='仅内部' else '原素材授权待核对'
        if verify and story.asset(c,key)['sha']!=sha:fail('原素材已更改，请重新核对')
    return ''

def describe(items):
    info=links()
    if info:
        with story.db() as c:
            for item in items:
                if item['id'] in info:
                    item['source_gate']=rights(c,info[item['id']][1])
                    bound,ok=plus.bound(c,info[item['id']][0])
                    if bound and not ok:item['source_gate']='关联人物资料或图片待核实'
    return items

def check_devices(ids):
    with closing(media.app_ro()) as c:
        enabled={n for n, in c.execute('select id from devices where enabled=1')}
    if not ids or not set(ids)<=enabled:fail('请选择中控内已启用的手机')

def ready_for_phone(device_id,platform):
    with closing(media.app_ro()) as c:
        row=c.execute("""select 1 from devices where id=? and enabled=1 and control_mode='manual'
          and input_mode='hid' and julianday('now')-julianday(phone_last_seen) between -.0001 and 70./86400
          and julianday('now')-julianday(esp_last_seen) between -.0001 and 70./86400""",(device_id,)).fetchone()
        if not row:fail('请检查设备人工接管、HID 通道、手机和控制板在线状态')
        gate=c.execute("select value from settings where key='platform_gate'").fetchone()
        try:active=json.loads(gate[0]).get('active_platform') if gate else ''
        except (TypeError,ValueError,AttributeError):active=''
        if active!=platform:fail('平台总闸与确认版本不一致')

def validate(snapshot,live=False):
    if len(snapshot.get('material_ids') or [])==1:
        mid=snapshot['material_ids'][0]
        with closing(media.app_ro()) as c:
            raw=c.execute('select path,content from materials where id=?',(mid,)).fetchone()
        if raw and str(raw[1]).startswith('line17-'):
            import line_bridge
            if (str(mid) in cleanup_api.hidden('media') or snapshot.get('package_id') in cleanup_api.hidden('pack')
                or mid not in {x['id'] for x in media.read_materials() if x['group']=='social'} or not line_bridge.check(mid,raw[0],snapshot,live)):fail('成片或交接记录已变动，请重新核实')
            return
    plus.validate_version(snapshot,live)
    ids=snapshot.get('material_ids') or []
    if not 1<=len(ids)<=9 or len(set(ids))!=len(ids):fail('请检查确认稿中的素材数量或重复项')
    if snapshot.get('package_id') in cleanup_api.hidden('pack'):fail('稿件已清理')
    info=links();removed=cleanup_api.hidden('media')
    visible={x['id'] for x in media.read_materials() if x['group']=='social'}
    with closing(media.app_ro()) as c:
        for mid in ids:
            if str(mid) in removed or mid not in visible:fail('素材已清理或移出抖红分组')
            row=c.execute('select path,content from materials where id=?',(mid,)).fetchone()
            if not row or not row[0] or Path(row[0]).resolve().parent!=media.MEDIA_DIR or not Path(row[0]).is_file():
                fail('素材文件不可用，请重新选图')
            if mid in info:
                sha,refs=info[mid]
                if not valid_file(row[0],sha):fail('工坊素材指纹已变化')
                if live:
                    with story.db() as index:
                        reason=rights(index,refs,True)
                        if reason:fail(reason+'，请在故事工坊素材台账核对所有来源')
            elif row[1]=='effect=F7' or Path(row[0]).name.startswith('f7_'):fail('缺少工坊来源记录，请重新核对')
            if snapshot.get('media_sha256') and not valid_file(row[0],snapshot['media_sha256']):
                fail('图片与确认稿不一致，请重新确认')
