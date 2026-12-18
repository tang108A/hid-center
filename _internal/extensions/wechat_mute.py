# -*- coding: utf-8 -*-
"""F18 contact-level WeChat mute guard.

The legacy phone APK does not report WeChat's notification-mute flag. Operators
therefore synchronize that fact explicitly in the contact table. Once recorded,
the database gates new inbox work and any not-yet-completed private assignment.
No message or phone-side chat is deleted and no automatic reply is generated.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from fastapi import HTTPException, Request

VERSION = "20261218-U3.5-F18"


def stamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def migrate(path) -> None:
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        columns = {row[1] for row in db.execute("pragma table_info(contact_states)")}
        additions = {
            "muted": "integer not null default 0",
            "muted_at": "text not null default ''",
            "muted_source": "text not null default ''",
            "muted_note": "text not null default ''",
        }
        for name, declaration in additions.items():
            if name not in columns:
                db.execute("alter table contact_states add column %s %s" % (name, declaration))
        db.executescript("""
        create table if not exists hid_f18_mute_events(
          id integer primary key autoincrement,
          contact_id integer not null,
          muted integer not null,
          source text not null,
          note text not null default '',
          cancelled_assignments integer not null default 0,
          cancelled_commands integer not null default 0,
          created_at text not null
        );
        create index if not exists ix_f18_mute_contact
          on contact_states(device_id,account_key,contact,muted);

        create trigger if not exists hid_f18_mute_inbox
        after insert on inbox_items
        when exists(
          select 1 from contact_states s
          where s.device_id=new.device_id and s.account_key is new.account_key
            and s.contact=trim(new.contact) and s.muted=1
        )
        begin
          insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
            values(new.id,'联系人已开启免打扰，禁止主动回复',new.status);
          update inbox_items set status='manual' where id=new.id;
        end;

        create trigger if not exists hid_f18_mute_assignment
        after insert on assignments
        when new.inbox_id is not null and exists(
          select 1 from inbox_items i join contact_states s
            on s.device_id=i.device_id and s.account_key is i.account_key
           and s.contact=trim(i.contact)
          where i.id=new.inbox_id and s.muted=1
        )
        begin
          insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
            select new.inbox_id,'联系人已开启免打扰，禁止主动回复',i.status
              from inbox_items i where i.id=new.inbox_id;
          update inbox_items set status='manual' where id=new.inbox_id;
          update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
            where assignment_id=new.id and status in ('queued','delivered');
          update assignments set status='cancelled',last_error='联系人已开启免打扰，禁止主动回复'
            where id=new.id;
        end;

        create trigger if not exists hid_f18_mute_command
        after insert on commands
        when new.assignment_id is not null and exists(
          select 1 from assignments a join inbox_items i on i.id=a.inbox_id
            join contact_states s on s.device_id=i.device_id
           and s.account_key is i.account_key and s.contact=trim(i.contact)
          where a.id=new.assignment_id and s.muted=1
        )
        begin
          update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
            where id=new.id and status in ('queued','delivered');
          update assignments set status='cancelled',last_error='联系人已开启免打扰，禁止主动回复'
            where id=new.assignment_id and status not in ('success','cancelled');
          update inbox_items set status='manual'
            where id=(select inbox_id from assignments where id=new.assignment_id);
        end;

        create trigger if not exists hid_f18_mute_changed
        after update of muted on contact_states
        when new.muted=1 and old.muted<>1
        begin
          update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
            where status in ('queued','delivered') and assignment_id in(
              select a.id from assignments a join inbox_items i on i.id=a.inbox_id
              where i.device_id=new.device_id and i.account_key is new.account_key
                and trim(i.contact)=new.contact
            );
          update assignments set status='cancelled',last_error='联系人已开启免打扰，禁止主动回复'
            where status not in ('success','cancelled') and inbox_id in(
              select i.id from inbox_items i
              where i.device_id=new.device_id and i.account_key is new.account_key
                and trim(i.contact)=new.contact
            );
          insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
            select i.id,'联系人已开启免打扰，禁止主动回复',i.status from inbox_items i
            where i.device_id=new.device_id and i.account_key is new.account_key
              and trim(i.contact)=new.contact and i.status in ('queued','pending');
          update inbox_items set status='manual'
            where device_id=new.device_id and account_key is new.account_key
              and trim(contact)=new.contact and status in ('queued','pending');
        end;
        """)


def install(app, auth, path) -> None:
    migrate(path)

    def db():
        conn = sqlite3.connect(path, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    @app.get("/api/admin/contact-mute")
    def list_mutes(request: Request):
        auth(request)
        with db() as conn:
            return {"version": VERSION, "contacts": [dict(row) for row in conn.execute(
                "select id,device_id,account_key,contact,muted,muted_at,muted_source,muted_note "
                "from contact_states order by contact,id"
            )]}

    @app.post("/api/admin/contact-mute/{ident}")
    def set_mute(ident: int, body: dict, request: Request):
        auth(request)
        if not isinstance(body.get("muted"), bool):
            raise HTTPException(400, "请明确设置免打扰状态")
        source = str(body.get("source") or "中控人工同步")[:40]
        note = str(body.get("note") or "")[:160]
        with db() as conn:
            conn.execute("begin immediate")
            row = conn.execute(
                "select id,device_id,account_key,contact,muted from contact_states where id=?", (ident,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "联系人不存在，请刷新")
            muted = int(body["muted"])
            changed = int(row["muted"] or 0) != muted
            active_before = conn.execute("""select count(*) from assignments a join inbox_items i on i.id=a.inbox_id
                where a.status not in ('success','cancelled') and i.device_id=?
                  and i.account_key is ? and trim(i.contact)=?""",
                (row["device_id"], row["account_key"], row["contact"])).fetchone()[0]
            conn.execute(
                "update contact_states set muted=?,muted_at=?,muted_source=?,muted_note=?,updated_at=? where id=?",
                (muted, stamp() if muted else "", source if muted else "", note, stamp(), ident),
            )
            active_after = conn.execute("""select count(*) from assignments a join inbox_items i on i.id=a.inbox_id
                where a.status not in ('success','cancelled') and i.device_id=?
                  and i.account_key is ? and trim(i.contact)=?""",
                (row["device_id"], row["account_key"], row["contact"])).fetchone()[0]
            cancelled_a = active_before - active_after if muted else 0
            # Also guard queued commands even if an old build omitted assignment status updates.
            conn.execute("""update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
                where ? = 1 and status in ('queued','delivered') and assignment_id in(
                  select a.id from assignments a join inbox_items i on i.id=a.inbox_id
                  where i.device_id=? and i.account_key is ? and trim(i.contact)=?
                )""", (muted, row["device_id"], row["account_key"], row["contact"]))
            cancelled_c = conn.execute("select changes()").fetchone()[0]
            conn.execute(
                "insert into hid_f18_mute_events(contact_id,muted,source,note,cancelled_assignments,cancelled_commands,created_at) "
                "values(?,?,?,?,?,?,?)",
                (ident, muted, source, note, cancelled_a, cancelled_c, stamp()),
            )
            return {"ok": True, "id": ident, "contact": row["contact"], "muted": bool(muted),
                    "changed": changed, "cancelled_assignments": cancelled_a,
                    "cancelled_commands": cancelled_c,
                    "phone_setting_changed": False, "messages_deleted": False}
