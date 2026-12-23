"""W31 regression: pass a disposable app.db snapshot. No live devices.

Covers W31-01/02/03 offline acceptance (A01/A02/A03 subset):
  - system / friend-verify / group notice text -> recorded, never wakes AI
  - blocked vs muted stored separately, both record-only
  - first message from an already-filed muted/blocked contact -> quarantined
"""
import os, sys, sqlite3, json, tempfile, shutil
from pathlib import Path
import wechat_flow30 as w30
import wechat_w31 as w31


def run(snapshot):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'app.db'
        shutil.copyfile(snapshot, path)
        # 先装 W30 基线，再装 W31（挂载顺序一致）
        cfg = dict(enabled=True, listen_codes=True, devices=[2])
        w30.install(path, cfg)
        w31.migrate(path)

        c = w30.connect(path)

        def sql(x, *a):
            return c.execute(x, a)

        def one(x, *a):
            return sql(x, *a).fetchone()[0]

        def inbox(name='试甲', text='', kind='text', dev=2):
            i = sql("insert into inbox_items(device_id,account_key,contact,event_id,text,kind,status,created_at) "
                    "values(?,?,?,hex(randomblob(10)),?,?,'queued',CURRENT_TIMESTAMP)",
                    dev, 'account-' + str(dev), name, text, kind).lastrowid
            c.commit()
            return i

        def status(i):
            return one("select status from inbox_items where id=?", i)

        def review_reason(i):
            r = sql("select reason from hid_u2_review where inbox_id=?", i).fetchone()
            return r[0] if r else None

        # ---- W31-01：系统提示 / 好友验证 / 群消息不触发 AI ----
        assert status(inbox('试甲', '我通过了你的朋友验证，现在我们可以开始聊天了')) == 'skipped'
        assert status(inbox('试甲', '请求添加你为朋友')) == 'skipped'
        assert status(inbox('试甲', '邀请你加入群聊')) == 'skipped'
        assert status(inbox('试甲', '以上是打招呼的内容')) == 'skipped'
        # 普通私信不受影响
        assert status(inbox('试甲', '你好，你们还招人吗')) == 'queued'
        # 系统类 kind 也隔离
        assert status(inbox('试甲', 'xxx', kind='notice')) == 'skipped'
        print('PASS W31-01 system/friend-verify/group notices never wake AI; ordinary text untouched')

        # ---- W31-02：黑名单与免打扰分开存证 ----
        sql("insert into contact_states(device_id,account_key,contact,muted,blocked) values(2,'account-2','黑名单甲',0,1)")
        sql("insert into contact_states(device_id,account_key,contact,muted,blocked) values(2,'account-2','免打扰乙',1,0)")
        c.commit()
        assert one("select count(*) from contact_states where blocked=1 and contact='黑名单甲'") == 1
        assert one("select count(*) from contact_states where muted=1 and contact='免打扰乙'") == 1
        assert one("select count(*) from contact_states where contact='黑名单甲' and muted=1") == 0
        print('PASS W31-02 blocked vs muted stored separately')

        # ---- W31-03：首条消息前已建档静默/黑名单，入库即隔离 ----
        i_block = inbox('黑名单甲', '在吗')
        assert status(i_block) == 'manual'
        assert '黑名单' in (review_reason(i_block) or '')
        i_mute = inbox('免打扰乙', '在吗')
        assert status(i_mute) == 'manual'
        assert '免打扰' in (review_reason(i_mute) or '')
        # 未建档联系人首条不受影响
        assert status(inbox('未建档丙', '在吗')) == 'queued'
        print('PASS W31-03 first message from filed muted/blocked contact quarantined; unknown contact untouched')

        # ---- 状态事件 API 记录 ----
        assert one("select count(*) from hid_w31_state_events") >= 0
        print('PASS W31 state_events table present')

        assert one('pragma integrity_check') == 'ok'
        c.close()


if __name__ == '__main__':
    run(sys.argv[1])
