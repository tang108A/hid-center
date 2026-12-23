"""F25. Only reads device state. This module has no command or dispatch client."""
from contextlib import closing
import sqlite3,json
from pathlib import Path
import story_api as a
from functools import lru_cache

@lru_cache(maxsize=1)
def library():
    path=a.HOME/'_internal/f25/library.json'
    if not path.is_file():return {}
    return json.loads(path.read_text('utf8'))

def device_status():
    info=dict(id=1,read_only=True,platform='unknown',ops='unknown',phone=False,board=False)
    try:
        with closing(sqlite3.connect((a.HOME/'data/app.db').as_uri()+'?mode=ro',uri=True,timeout=2)) as c:
            row=c.execute("""select enabled,control_mode,input_mode,
              (julianday('now')-julianday(phone_last_seen))*86400,
              (julianday('now')-julianday(esp_last_seen))*86400 from devices where id=1""").fetchone()
            if row:
                info.update(enabled=bool(row[0]),control=row[1],input=row[2],phone=row[3] is not None and -5<=row[3]<=70,
                            board=row[4] is not None and -5<=row[4]<=70)
            gate=c.execute("select value from settings where key='platform_gate'").fetchone()
            if gate:info['platform']=json.loads(gate[0]).get('active_platform','unknown')
            info['busy']=bool(c.execute("select 1 from assignments where device_id=1 and status in ('pending','running','scheduled') union all select 1 from commands where device_id=1 and status in ('queued','delivered') limit 1").fetchone())
        with closing(sqlite3.connect((a.HOME/'data/ops_ext.db').as_uri()+'?mode=ro',uri=True,timeout=2)) as c:
            info['ops']=c.execute('select mode from ops_state limit 1').fetchone()[0]
    except (sqlite3.Error,ValueError,TypeError,AttributeError):
        info['unknown']=True
    return info

def preflight(c,t,review):
    info=device_status()
    blockers=[]
    if t['platform']=='dy':
        from line_delivery26 import fingerprint
        try:
            fp=fingerprint(t['result']['path'],'video','douyin')
            if fp['media_sha256']!=t['result']['sha']:blockers.append('视频指纹不一致')
        except Exception as ex:blockers.append('视频预检未通过，'+str(getattr(ex,'detail',ex))[:120])
    if t.get('example'):blockers.append('小红书图片使用示例资料，未绑定已核对人物')
    if len(t.get('tags',[]))>2:blockers.append('超过两个原生标记')
    for role in ('底图','绿幕'):
        if any(z.get('rights')!='已核对' and z['role']==role for z in t['layers']):blockers.append(role+'缺少平台使用授权')
    try:review(c,t,True)
    except Exception as ex:
        message=str(getattr(ex,'detail',ex))[:120]
        if not ('授权' in message and any('授权' in z for z in blockers)):blockers.append(message)
    if info.get('unknown'):blockers.append('设备状态未完全读取')
    if info['ops']!='auto':blockers.append('全局转人工或状态未知')
    if info['platform']!=('douyin' if t['platform']=='dy' else 'xhs'):blockers.append('平台总闸暂停或未切到本平台')
    if not (info['phone'] and info['board']):blockers.append('1 号手机或控制板无近期心跳')
    if not info.get('enabled') or info.get('control')!='manual' or info.get('input')!='hid':blockers.append('1 号机未进入 HID 人工接管')
    if info.get('busy'):blockers.append('1 号机有待处理任务或命令')
    return dict(stage='local_only',device=info,blockers=blockers,policy='只读预检，禁止下发、提交及自动补发',
                result_sha=t['result']['sha'],checked_at=a.now(),sent=False,submitted=False)
