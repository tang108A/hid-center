"""Only manually accepted outputs may become pending packages. Never dispatches."""
from pathlib import Path
import json,sqlite3,uuid,re
from contextlib import closing
import line_assets as b,story_api as a
from story_api import pack,fail
def deliver(t):
    from line_api import result
    import materials_api as media
    p=result(t);photo=t['platform']=='xhs';pid=uuid.uuid4().hex
    if not p.is_relative_to(b.OUT/'成片'):fail('内部样片请先重新质检与渲染')
    if photo and p.stat().st_size>8*1024*1024:fail('图片超过 8 MB')
    if photo and not t['result']['meta'].get('native_clean'):fail('旧版图片已绘制标记，需先重新渲染干净底图')
    from line_delivery26 import fingerprint
    if fingerprint(p,'image' if photo else 'video','xhs' if photo else 'douyin')['media_sha256']!=t['result']['sha']:fail('成品校验变化')
    token='line17-'+t['id']
    with closing(sqlite3.connect(media.APP_DB.as_uri()+'?mode=rw',uri=True,timeout=5)) as c:
        c.execute('attach database ? as mg',(str(media.EXT_DB),))
        c.execute('attach database ? as packs',(str(media.DATA/'content_pack_ext.db'),))
        c.execute('begin immediate')
        old=c.execute('select package_id,material_ids_json from packs.publish_packages where client_token=?',(token,)).fetchone()
        if old:return dict(id=old[0],mid=json.loads(old[1])[0])
        stamp=media.now_text();z=t['copy']
        mid=c.execute('insert into materials(title,kind,content,path,mime,created_at) values(?,?,?,?,?,?)',(z['title'],'image' if photo else 'video',token,str(p),'image/jpeg' if photo else 'video/mp4',stamp)).lastrowid
        c.execute("insert into mg.material_groups values(?,'social',?)",(mid,stamp))
        tags=[dict(material_id=mid,text=x,kind='text',target='',x=t['coords'][j][0],y=t['coords'][j][1]) for j,x in enumerate(t['tags'])]
        c.execute("""insert into packs.publish_packages(package_id,client_token,platform,topic,material_ids_json,title,body,hashtags_json,comment,image_tags_json,generation_status,model,confirmed,created_at,updated_at)
          values(?,?,?,?,?,?,?,?,'',?,'done','manual',0,?,?)""",(pid,token,'xhs' if photo else 'douyin',t['board'],pack([mid]),z['title'],z['body'],pack(t.get('hashtags',[])),pack(tags),stamp,stamp))
        c.execute('insert into packs.publish_package_events(package_id,action,detail,created_at) values(?,?,?,?)',(pid,'manual','流水线成片引用，尚未确认 '+t['id'],stamp))
        c.commit()
    return dict(id=pid,mid=mid)
def check(mid,path,snap=None,live=False):
    import line_api as api
    p=Path(path)
    if not p.is_relative_to(b.OUT/'成片') or not b.safe(p) or not re.fullmatch(r'[a-f0-9]{32}\.(?:mp4|jpg)',p.name):return False
    with b.db() as c:
        r=c.execute("select info from tasks where json_extract(info,'$.package.mid')=?",(int(mid),)).fetchone()
        if not r:return False
        t=json.loads(r[0])
        if t['state']!='待确认稿' or api.result(t)!=p or t['result']['internal']:return False
        if snap is not None:
            if t['package']['id']!=snap.get('package_id') or snap.get('material_ids')!=[mid]:fail('流水线成片须使用原交接稿，不能混用')
            if t['copy']['title']!=snap.get('title') or t['copy']['body']!=snap.get('body') or snap.get('comment') or (snap.get('hashtags') or [])!=t.get('hashtags',[]):fail('内容已经变化，请回到流水线另存并复审')
            if snap.get('platform')!=('xhs' if t['platform']=='xhs' else 'douyin'):fail('平台变化，需重新审片')
            if t['platform']=='xhs' and (snap.get('media_sha256')!=t['result']['sha'] or [(x['text'],float(x['x']),float(x['y'])) for x in snap.get('image_tags',[])]!=[(text,*t['coords'][i]) for i,text in enumerate(t['tags'])]):fail('图片或标记已改变')
            if snap.get('media_sha256')!=t['result']['sha']:fail('成品指纹已变化')
            if live and t['platform']=='xhs' and not t['result']['meta'].get('native_clean'):fail('旧图需重新渲染，避免重复标记')
            if live and t['mode']=='dry':fail('本稿仅支持本机试运行')
            api.review(c,t,True)
    return True
def bound_job(r,t,data):
    """Require the actual dispatch, frozen version, target and output to agree."""
    with closing(sqlite3.connect((data/'publish_ext.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute("select * from publish_jobs where job_id=?",(r['job_id'],)).fetchone()
    if not row:return None
    job=dict(row)
    snap=json.loads(job['snapshot_json'])
    if (not r['author'] or r['visibility']!='private' or r['mode']!='live' or r['prepare_only'] or
        job['mode']!='live' or job['publish_attempted']!=1 or snap.get('prepare_only') is not False or
        any(job[k]!=r[k] for k in ('device_id','version_id','platform','author','visibility')) or
        job['client_token']!='content-auto-'+r['run_id'] or
        r['platform']!={'dy':'douyin','xhs':'xhs'}.get(t['platform']) or
        snap['media_sha256']!=t['result']['sha'] or snap['title']!=t['copy']['title']):
        return None
    return job

def receipts(t):
    from line_delivery26 import receipt,supplementary
    data=a.HOME/'data'
    with closing(sqlite3.connect((data/'content_auto_ext.db').as_uri()+'?mode=ro',uri=True)) as c:
        c.row_factory=sqlite3.Row
        rows=[dict(x) for x in c.execute('select r.run_id,r.device_id,r.state,r.mode,r.run_at,r.prepare_only,r.error,r.job_id,r.version_id,r.platform,r.author,r.visibility from content_runs r join package_versions v on r.version_id=v.version_id where v.package_id=? order by r.rowid desc limit 10',(t['package']['id'],))]
    for r in rows:
        r['note']=r['error']
        if r['state'] not in ('unknown','verified'):continue
        try:
            job=bound_job(r,t,data)
            if not job:raise ValueError('unbound')
            if r['state']=='unknown':
                follow=supplementary(r,data)
                if follow:r.update(supplement=follow,note=follow['note'])
            elif receipt(r,job,data):
                r.update(verification_id=job['verification_id'],note='私密作品已核验 · 凭证 #'+str(job['verification_id']))
            else:raise ValueError('unverified')
        except (sqlite3.Error,KeyError,OSError,ValueError,TypeError,AttributeError):
            r.update(state='unknown',note='回执与本稿不匹配或凭证缺失，禁止重发')
    for r in rows:r.pop('author',None)
    return rows

def reconcile(t,dispatch,rows):
    """The journal describes progress. The current receipt alone can prove the outcome."""
    if not dispatch or dispatch.get('active') or dispatch.get('mode')!='private':return dispatch
    out=dict(dispatch)
    row=next((x for x in rows if x['run_id']==out.get('run')),None)
    if row:
        proof=(row.get('supplement') or {}).get('verification_id') or row.get('verification_id')
        if (proof and out.get('package')==t['package']['id'] and out.get('version')==row['version_id']
                and out.get('id')==t['id'] and out.get('sha')==t['result']['sha']
                and out.get('platform')==row['platform'] and out.get('job')==row['job_id']):
            out.update(phase='verified',attempted=True,proof=proof,error='',message=row['note'])
            return out
    if out.get('proof') or out.get('phase')=='verified':
        out.update(phase='stopped',proof=None,attempted=True,error='原回执不可核实，禁止重发',message='结果待核对')
    return out

def check_request(snap,devices,prepare):
    if not snap.get('package_id'):return
    with b.db() as c:
        r=c.execute("select info from tasks where json_extract(info,'$.package.id')=?",(snap['package_id'],)).fetchone()
        if r:
            t=json.loads(r[0])
            if devices!=[t['device']] or ('prep' if prepare else 'private')!=t['mode']:fail('请按交接时选择的手机和方式执行，不能自动切换')
