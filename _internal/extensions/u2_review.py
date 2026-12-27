import queue_guard
import sqlite3,time,threading,logging
from contextlib import contextmanager
from fastapi import Request,HTTPException

def install(app,auth,path):
    @contextmanager
    def db():
        c=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=4)
        c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()
    def sweep():
        with db() as cx:
            if cx.execute("select 1 from hid_u3_repeats p where not exists(select 1 from hid_u3_dialogue d where d.inbox_id=p.inbox_id) limit 1").fetchone():
                cx.execute('BEGIN IMMEDIATE')
                queue_guard.archive_replay(cx)
                cx.commit()
            if cx.execute("select 1 from assignments where status='scheduled' and inbox_id is not null and attempt>=2 and julianday(next_run_at)<julianday('now','-10 minutes') limit 1").fetchone():
                cx.execute('BEGIN IMMEDIATE')
                queue_guard.release_stale(cx)
                cx.commit()
            if not cx.execute("select 1 from inbox_items where status='queued' and julianday(created_at)<julianday('now','-10 minutes') limit 1").fetchone():return
            cx.execute('BEGIN IMMEDIATE')
            # Leave an active conversation alone. Never requeue or send historical text.
            ids=[r[0] for r in cx.execute("""select i.id from inbox_items i
                where i.status='queued' and i.kind in ('text','note','image')
                and julianday(i.created_at)<julianday('now','-10 minutes')
                and not exists(select 1 from assignments a where a.inbox_id=i.id or
                  (a.device_id=i.device_id and a.status in ('running','scheduled','pending')))
                and not exists(select 1 from commands c where c.device_id=i.device_id and c.status in ('queued','delivered'))
                and not exists(select 1 from chat_groups g join campaigns p on p.id=g.campaign_id
                    where g.device_id=i.device_id and p.status='active' and g.status in ('running','pending')) limit 50""")]
            for ident in ids:
                cx.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,'排队超过十分钟且无关联作业，转人工核对','queued')",(ident,))
                cx.execute("update inbox_items set status='manual' where id=? and status='queued'",(ident,))
    def background():
        while True:
            time.sleep(60)
            try:sweep()
            except sqlite3.Error:logging.exception("review sweep failed")
    @app.on_event("startup")
    def boot_review():
        with db() as cx:
            cx.execute("update hid_u2_verify set state='review',reason='扩展重启，需重新核验',finished=CURRENT_TIMESTAMP where state='watching'")
        threading.Thread(target=background,daemon=True).start()

    @app.get("/api/admin/u2/review")
    def listing(request:Request,offset:int=0,closed:bool=False,repeated:bool=False,oldest:bool=False):
        auth(request)
        rule="""where i.status in ('manual','failed') AND (coalesce(r.decision,'')<>'')=?"""
        order='i.id asc' if oldest else '(r.reason is not null and r.reason<>\'人工处理\') desc, i.id desc'
        if not closed:rule+=" AND (p.inbox_id is not null)="+str(int(repeated))
        with db() as cx:
            base=" from inbox_items i left join hid_u2_review r on i.id=r.inbox_id left join hid_u3_repeats p on p.inbox_id=i.id "+rule
            total=cx.execute('select count(*)'+base,(closed,)).fetchone()[0]
            items=[dict(row) for row in cx.execute("""select i.id,i.device_id,i.contact,substr(i.text,1,220) text,i.kind,i.status,i.created_at,
                coalesce(p.reason || ' · 对应首条 #' || p.first_id,r.reason) reason,r.decision,r.reviewed,p.first_id """+base+" order by "+order+" limit 15 offset ?",(closed,max(0,offset)))]
            done=[x[0] for x in cx.execute("select inbox_id from hid_u2_review where decision<>''")]
            repeats=[r[0] for r in cx.execute("select p.inbox_id from hid_u3_repeats p join inbox_items i on i.id=p.inbox_id left join hid_u2_review r on r.inbox_id=p.inbox_id where i.status in ('manual','failed') and coalesce(r.decision,'')=''")]
            n=cx.execute("select count(*) from hid_u2_turns").fetchone()[0]
            skipped=cx.execute("select count(*) from hid_u2_no_friend").fetchone()[0]
        return {'items':items,'total':total,'done':done,'duplicates':n,'repeats':repeats,'skipped':skipped}
    @app.post('/api/admin/u2/review/{ident}')
    def decide(ident:int,body:dict,request:Request):
        auth(request)
        action=body.get('action')
        if action not in ('separate','replied','ignored','undo','swap','delete'):raise HTTPException(400,'操作无效')
        with db() as cx:
            cx.execute('BEGIN IMMEDIATE')
            row=cx.execute("select * from inbox_items where id=? and status in ('manual','failed')",(ident,)).fetchone()
            if not row:raise HTTPException(409,'当前状态不支持人工核对，请刷新')
            if action=='delete':
                if body.get('confirm')!='删除本机私信记录' or row['contact']!=body.get('contact') or row['text']!=body.get('text'):
                    raise HTTPException(409,'请重新核对当前私信并确认删除')
                if cx.execute('select 1 from assignments where inbox_id=?',(ident,)).fetchone():
                    raise HTTPException(409,'此私信已关联接待作业，保留执行依据，不能单独删除')
                if cx.execute('select 1 from hid_u3_repeats where first_id=? and inbox_id<>?',(ident,ident)).fetchone():
                    raise HTTPException(409,'此私信是重复组首条，请先单独处理组内后续记录')
                # 只删除本机中控记录；绝不下发手机指令，也不触碰真实微信聊天。
                cx.execute('delete from hid_u3_dialogue where inbox_id=?',(ident,))
                cx.execute('delete from hid_u3_repeats where inbox_id=?',(ident,))
                cx.execute('delete from hid_u2_review where inbox_id=?',(ident,))
                cx.execute('delete from inbox_items where id=?',(ident,))
                logging.info('local inbox record deleted by manual review: id=%s device=%s',ident,row['device_id'])
                return {'ok':True,'deleted':ident,'scope':'local_inbox_only'}
            cx.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,'人工处理',?)",(ident,row['status']))
            info=cx.execute('select * from hid_u2_review where inbox_id=?',(ident,)).fetchone()
            if action=='separate':
                if not cx.execute('delete from hid_u3_repeats where inbox_id=?',(ident,)).rowcount:raise HTTPException(409,'不在重复分组')
                queue_guard.restore_replay(cx,ident)
                cx.execute("update hid_u2_review set reason='已从重复组移出，待人工核对' where inbox_id=?",(ident,))
                return {'ok':True}
            if info['decision'] and action!='undo':raise HTTPException(409,'已处理，请先撤销记录')
            if action=='swap':
                if cx.execute("select 1 from hid_u3_repeats where inbox_id=?",(ident,)).fetchone():raise HTTPException(409,'请先解除重复标记')
                if row['kind']!='text' or not row['contact'] or not row['text'] or len(row['text'])>120 or info['prior_contact'] is not None or row['contact']!=body.get('contact') or row['text']!=body.get('text'):
                    raise HTTPException(409,'请重新核对原文，此记录不可直接对调')
                if cx.execute("select 1 from assignments where inbox_id=?",(ident,)).fetchone():raise HTTPException(409,'信息已关联作业，不能变更归属')
                cx.execute("""update hid_u2_review set prior_contact=?,prior_text=?,reason='已人工更正姓名与正文' where inbox_id=?""",(row['contact'],row['text'],ident))
                cx.execute("update inbox_items set contact=text,text=contact where id=?",(ident,))
                matches=cx.execute("""select id from dialogue where role='in' and device_id=? and account_key=? and (coalesce(contact,'')='' or contact=?) and text=?
                 and abs(julianday(created_at)-julianday(?))*86400<0.075""",(row['device_id'],row['account_key'],row['contact'],row['text'],row['created_at'])).fetchall()
                if len(matches)==1:cx.execute('update dialogue set contact=?,text=? where id=?',(row['text'],row['contact'],matches[0][0]))
            else:
                cx.execute("update hid_u2_review set decision=?,reviewed=CURRENT_TIMESTAMP where inbox_id=?",('' if action=='undo' else action,ident))
        return {'ok':True}
    return sweep
