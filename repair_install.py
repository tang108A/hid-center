"""Single-host installer. Dry rehearsal uses SQLite backups. No phone or HTTP writes."""
import sqlite3,hashlib,sys,json,shutil
from pathlib import Path
home=Path(__file__).resolve().parent
sys.path.insert(0,str(home/'_internal/extensions'))
import queue_guard

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def migrate(data,root,old):
    uri=lambda x:(data/x).resolve().as_uri()+'?mode=rw'
    db=sqlite3.connect(uri('app.db'),uri=True,timeout=12)
    db.execute("attach database ? as prod",(uri('production_ext.db'),))
    db.execute("begin immediate")
    try:
        if db.execute("select json_extract(value,'$.active_platform') from settings where key='platform_gate'").fetchone()!=('paused',):raise RuntimeError('必须先暂停平台')
        db.execute("""create table if not exists hid_u3_paths(tbl text,ref integer,prior text,updated text,digest text,primary key(tbl,ref))""")
        updated={}
        for tbl,col in [('materials','path'),('uploads','path'),('prod.production_jobs','output_path')]:
            n=0
            for ref,raw in db.execute(f"select rowid,{col} from {tbl} where length({col})>0").fetchall():
                f=Path(raw)
                if not f.is_absolute() or not f.is_relative_to(old):continue
                target=root/f.relative_to(old)
                if not f.resolve().is_relative_to((old/'data').resolve()) or not target.resolve().is_relative_to((root/'data').resolve()):raise ValueError('目录无效')
                if not (target.is_file() and f.is_file() and digest(target)==digest(f)):raise ValueError(f'{tbl}#{ref} 校验失败')
                db.execute("insert or replace into hid_u3_paths values(?,?,?,?,?)",(tbl,ref,raw,str(target),digest(target)))
                assert db.execute(f"update {tbl} set {col}=? where rowid=? and {col}=?",(str(target),ref,raw)).rowcount==1
                n+=1
            updated[tbl]=n
        queue_guard.install(db)
        queue_guard.group_history(db)
        updated['archived']=queue_guard.archive_replay(db)
        updated['released']=queue_guard.release_stale(db)
        updated['repeat']=db.execute("select count(*) from hid_u3_repeats").fetchone()[0]
        updated['pending']=db.execute("""select count(*) from inbox_items i left join hid_u2_review r on r.inbox_id=i.id
            where i.status in ('manual','failed') and coalesce(r.decision,'')='' and not exists(select 1 from hid_u3_repeats where inbox_id=i.id)""").fetchone()[0]
        for field in ('main','prod'):
            if db.execute(f'pragma {field}.integrity_check').fetchone()[0]!='ok':raise ValueError(field)
        db.commit()
        return updated
    finally:db.close()
