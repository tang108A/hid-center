# -*- coding: utf-8 -*-
"""W31 WeChat routing hardening.

Layered ON TOP of wechat_flow30 (W30) and wechat_mute (F18). This module adds,
without removing or rewriting the master's logic:

  W31-01  inbox classification: system / friend-verify / group notices are
          recorded but never treated as ordinary private text, so they can no
          longer wake the AI receptionist.
  W31-02  blacklist and message-mute are stored separately (contact_states.blocked
          vs contact_states.muted); both are record-only, no open / no AI / no
          backlog, and are keyed by account + stable contact id, never by a bare
          nickname across accounts.
  W31-03  pre-first-message recognition: when a contact is already filed as
          muted or blocked, the very first inbound message is quarantined before
          it can trigger any assignment.

Safety: this module only ADDS columns / views / triggers and never deletes data,
never opens a chat page, never calls the AI, never sends anything. Removing it is
a matter of `drop trigger/view` + `alter table drop column` (documented below).
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime

VERSION = "20261223-W31"

# 好友验证 / 系统提示 / 群消息类文本，均不得当作普通私信触发 AI。
_SYSTEM_HINTS = (
    "好友验证", "通过你的朋友验证", "你已添加", "已添加", "我通过了你的朋友验证",
    "请求添加你为朋友", "以上是打招呼的内容", "新的朋友", "通讯录", "群聊的邀请",
    "邀请你加入群聊", "你已成为新群主", "撤回了一条消息", "开启了朋友验证",
)


def _stamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _connect(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def migrate(path) -> None:
    """Idempotent schema additions + W31 triggers. Safe to re-run."""
    with closing(_connect(path)) as db, db:
        columns = {row[1] for row in db.execute("pragma table_info(contact_states)")}
        if "blocked" not in columns:
            db.execute("alter table contact_states add column blocked integer not null default 0")

        db.executescript(
            """
            -- 黑名单与免打扰分开存证（W31-02）
            create index if not exists ix_w31_blocked
              on contact_states(device_id,account_key,contact,blocked);

            create table if not exists hid_w31_state_events(
              id integer primary key autoincrement,
              contact_id integer not null,
              state text not null,             -- 'muted' | 'blocked' | 'unknown'
              source text not null,
              note text not null default '',
              created_at text not null
            );

            -- 系统提示 / 好友验证 / 群消息，仅记录，禁止当普通私信触发 AI（W31-01）
            create trigger if not exists w31_classify_system
            after insert on inbox_items
            when new.kind in ('system','notice','group')
              or (new.kind='text' and (
                    new.text like '%好友验证%'
                 or new.text like '%朋友验证%'
                 or new.text like '%你已添加%'
                 or new.text like '%我通过了你的朋友验证%'
                 or new.text like '%请求添加你为朋友%'
                 or new.text like '%以上是打招呼的内容%'
                 or new.text like '%邀请你加入群聊%'
                 or new.text like '%撤回了一条消息%'
                 or new.text like '%开启了朋友验证%'))
            begin
              insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
                values(new.id,'系统提示或好友验证，仅记录不触发AI',new.status);
              update inbox_items set status='manual' where id=new.id;
            end;

            -- 首条消息前识别：已建档静默/黑名单，入库即隔离（W31-03）
            create trigger if not exists w31_first_guard
            after insert on inbox_items
            when exists(
              select 1 from contact_states s
              where s.device_id=new.device_id and s.account_key is new.account_key
                and s.contact=trim(new.contact) and (s.muted=1 or s.blocked=1)
            )
            begin
              insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
                select new.id,
                  case when s.blocked=1 then '联系人已在黑名单，禁止回复'
                       else '联系人已开启免打扰，禁止主动回复' end,
                  new.status
                from contact_states s
                where s.device_id=new.device_id and s.account_key is new.account_key
                  and s.contact=trim(new.contact) limit 1;
              update inbox_items set status='manual' where id=new.id;
            end;
            """
        )


def install(app, auth, path) -> None:
    migrate(path)

    def db():
        return _connect(path)

    @app.get("/api/admin/w31-state")
    def w31_state(request):
        auth(request)
        with db() as conn:
            return {
                "version": VERSION,
                "blocked": [dict(r) for r in conn.execute(
                    "select id,device_id,account_key,contact,blocked,updated_at "
                    "from contact_states where blocked=1 order by contact,id")],
                "state_events": [dict(r) for r in conn.execute(
                    "select * from hid_w31_state_events order by id desc limit 200")],
            }

    @app.post("/api/admin/w31-state/{ident}")
    def w31_set_state(ident: int, body: dict, request):
        auth(request)
        state = str(body.get("state") or "")
        if state not in ("muted", "blocked", "clear"):
            from fastapi import HTTPException
            raise HTTPException(400, "state 必须为 muted / blocked / clear")
        source = str(body.get("source") or "中控人工同步")[:40]
        note = str(body.get("note") or "")[:160]
        with db() as conn:
            conn.execute("begin immediate")
            row = conn.execute(
                "select id,device_id,account_key,contact,muted,blocked from contact_states where id=?",
                (ident,),
            ).fetchone()
            if not row:
                from fastapi import HTTPException
                raise HTTPException(404, "联系人不存在，请刷新")
            if state == "muted":
                conn.execute("update contact_states set muted=1,muted_at=?,muted_source=?,muted_note=?,updated_at=? where id=?",
                             (_stamp(), source, note, _stamp(), ident))
            elif state == "blocked":
                conn.execute("update contact_states set blocked=1,updated_at=? where id=?", (_stamp(), ident))
            else:  # clear
                conn.execute("update contact_states set muted=0,blocked=0,muted_at='',muted_source='',updated_at=? where id=?",
                             (_stamp(), ident))
            conn.execute(
                "insert into hid_w31_state_events(contact_id,state,source,note,created_at) values(?,?,?,?,?)",
                (ident, state, source, note, _stamp()),
            )
            return {"ok": True, "id": ident, "state": state}
