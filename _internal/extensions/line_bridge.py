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
def receipts(t):
    with closing(sqlite3.connect((a.HOME/'data/content_auto_ext.db').as_uri()+'?mode=ro',uri=True)) as c:
        c.row_factory=sqlite3.Row
        rows=[dict(x) for x in c.execute('select r.run_id,r.device_id,r.state,r.mode,r.run_at,r.prepare_only,r.error,r.job_id,r.version_id,r.platform from content_runs r join package_versions v on r.version_id=v.version_id where v.package_id=? order by r.rowid desc limit 10',(t['package']['id'],))]

    for r in rows:
        r['note']=r['error']
        if r['state']=='unknown':
            from line_delivery26 import supplementary
            follow=supplementary(r,a.HOME/'data')
            if follow:r.update(supplement=follow,note=follow['note'])
        if r['state']=='verified':
            from line_delivery26 import receipt
            import publish_api
            try:
                job=publish_api.get_job(r['job_id'])
                if not job or not receipt(r,job,a.HOME/'data'):raise ValueError()
                r['verification_id']=job['verification_id']
                r['note']='私密详情双帧及存档凭证通过 · 证据 '+str(job['verification_id'])
            except Exception:r.update(state='unknown',note='发布证据缺失或不匹配，禁止自动重发')
    return rows

def check_request(snap,devices,prepare):
    if not snap.get('package_id'):return
    with b.db() as c:
        r=c.execute("select info from tasks where json_extract(info,'$.package.id')=?",(snap['package_id'],)).fetchone()
        if r:
            t=json.loads(r[0])
            if devices!=[t['device']] or ('prep' if prepare else 'private')!=t['mode']:fail('请按交接时选择的手机和方式执行，不能自动切换')
