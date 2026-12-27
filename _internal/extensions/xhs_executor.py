# -*- coding: utf-8 -*-
"""单机单图私密验收。

只执行 content_auto_api 已冻结的确认稿。每个页面都以新画面 OCR 复核，
发布按钮只由 publish_api.attempt_once 调用一次；任何不明结果都不重试。
"""
from __future__ import annotations

import base64, os, hashlib
from PIL import Image, ImageOps, ImageChops, ImageStat
import io
import json
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

import ops_api, frame_checks as fc


def clean(value) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", str(value or "")).lower() if c.isalnum())


class BrowserSession:
    """真实发布只使用当前登录会话；会话只留内存，不写库、不自动登录。"""

    def __init__(self, main_url: str):
        self.main_url = main_url.rstrip("/")
        self.verify_url = "http://127.0.0.1:%d" % int(os.environ.get("HID_ADDON_PORT","8788"))
        self._session = ""
        self._lock = threading.Lock()

    def authorize(self, request) -> None:
        sid = request.cookies.get("hid_session", "")
        if not sid:
            raise RuntimeError("请重新登录中控后再发起真实验收")
        with self._lock:
            self._session = sid

    def call(self, path: str, method: str = "GET", payload: dict | None = None) -> dict:
        with self._lock:
            sid = self._session
        if not sid:
            raise RuntimeError("当前没有真实验收会话，请重新登录并再次确认")
        cleanup_only = path.endswith(("/view-stop", "/platform-gate", "/stop"))
        if ops_api.is_manual() and not cleanup_only:
            raise RuntimeError("全局转人工中，禁止手机写动作")
        verifier = path in ("/api/admin/u2/verify","/api/admin/u2/markcheck") or (path.startswith("/api/admin/u2/verify/") and path.endswith(("/stop","/arm")))
        base = self.verify_url if verifier else self.main_url
        raw = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            base + path,
            data=raw,
            method=method,
            headers={"Origin": "http://127.0.0.1:8787", "Cookie": "hid_session=" + sid, "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=40) as response:
                value = json.loads(response.read() or b"{}")
                return value if isinstance(value, dict) else {"result": value}
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read() or b"{}").get("detail", str(exc))
            except Exception:
                detail = str(exc)
            if exc.code in (401, 403):
                with self._lock:
                    self._session = ""
            raise RuntimeError("主程序 HTTP %s：%s" % (exc.code, detail)) from exc
        except Exception as exc:
            raise RuntimeError("主程序连接失败：%s" % exc) from exc


def keyboard_present(rows):
    keys={clean(z['text']) for z in rows if z['y']>.59}
    return len(keys.intersection(set('qwertyuiopasdfghjklzxcvbnm')) )>=6 and ('123' in keys or '分词' in keys or '符' in keys)


class XhsExecutor:
    def __init__(self, job: dict, session: BrowserSession, app_db: Path, data_dir: Path):
        self.job = dict(job)
        self.session = session
        self.app_db = Path(app_db)
        self.data_dir = Path(data_dir)
        self.device_id = int(self.job["device_id"])
        self.platform = self.job["platform"]
        self.prefix = "/api/admin/devices/%d/" % self.device_id
        self.binding = None
        self.profile_ok = False
        self.photo_ok = False
        self.tag_ok = False
        self.latest = None
        self.snapshot = json.loads(self.job["snapshot_json"])
        self.author = str(self.job["author"]).strip()
        self.visibility = str(self.job["visibility"])
        self.view_opened = False
        self.verify_id = 0
        self.last_command_at = time.time()
        self.material = None

    def app_ro(self):
        conn = sqlite3.connect(self.app_db.as_uri() + "?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def preflight(self) -> None:
        ops_api.require_auto()
        if self.device_id not in (1,2) or self.platform not in ("xhs","douyin") or self.job["mode"] != "live":
            raise RuntimeError("只允许 1 或 2 号机单次执行")
        if self.visibility != "private":
            raise RuntimeError("仅支持私密验收，禁止公开提交")
        if len(clean(self.author)) < 2:
            raise RuntimeError("请填写本人主页显示名，供作品详情核验")
        ids = self.snapshot.get("material_ids") or []
        if len(ids) != 1:
            raise RuntimeError("一次只允许一张图片或一个抖音 MP4")
        import line_delivery26 as gate26
        gate26.tags(self.snapshot)
        if self.snapshot.get("platform") != self.platform:raise RuntimeError("平台不匹配")
        if str(self.snapshot.get("comment") or "").strip():
            raise RuntimeError("首评尚未纳入真实一键链路，本稿未发布")
        title = str(self.snapshot.get("title") or "").strip()
        body = str(self.snapshot.get("body") or "").strip()
        final_text = str(self.snapshot.get("final_text") or "").strip()
        expected = body + ("\n" + " ".join("#" + str(x).lstrip("#") for x in self.snapshot.get("hashtags") or []) if self.snapshot.get("hashtags") else "")
        if not title or not body or final_text != expected:
            raise RuntimeError("冻结稿标题、正文或最终文本不完整")
        if len(clean(title)) < 6 or len(set(clean(title))) < 4:
            raise RuntimeError("标题至少要有六个有效字符，供发布后内容核验")
        with self.app_ro() as conn:
            device = conn.execute(
                """select id,enabled,control_mode,input_mode,account_key,
                   julianday('now')-julianday(phone_last_seen) phone_age,
                   julianday('now')-julianday(esp_last_seen) esp_age
                   from devices where id=?""",
                (self.device_id,),
            ).fetchone()
            if not device or not device["enabled"] or device["control_mode"] != "manual" or device["input_mode"] != "hid":
                raise RuntimeError("当前设备须启用、人工接管并使用 HID 板子通道")
            if device["phone_age"] is None or device["phone_age"] > 70 / 86400 or device["esp_age"] is None or device["esp_age"] > 70 / 86400:
                raise RuntimeError("当前设备手机端或板子不在线，未下发任何动作")
            gate = conn.execute("select value from settings where key='platform_gate'").fetchone()
            try:
                active = json.loads(gate["value"] if gate else "{}").get("active_platform")
            except (ValueError, TypeError):
                active = ""
            if self.binding is None:self.binding=(device["account_key"],)
            if self.binding != (device["account_key"],):raise RuntimeError("设备绑定已变化")
            if active != self.platform:
                raise RuntimeError("平台总闸未切到当前平台，未下发任何动作")
            assignments = [str(row[0]) for row in conn.execute(
                "select id from assignments where device_id=? and status in ('pending','running','scheduled') order by id",
                (self.device_id,),
            )]
            if assignments:
                raise RuntimeError("当前设备仍有旧分派占用（编号 %s），未取消、未发布" % ",".join(assignments))
            commands = [str(row[0]) for row in conn.execute(
                "select id from commands where device_id=? and status in ('queued','delivered') order by id",
                (self.device_id,),
            )]
            if commands:
                raise RuntimeError("当前设备仍有等待回执的命令（编号 %s），未发布" % ",".join(commands))
            material = conn.execute("select id,title,kind,path,mime from materials where id=?", (int(ids[0]),)).fetchone()
        if not material or material["kind"] not in ("image","video") or not material["path"]:
            raise RuntimeError("确认稿绑定的素材不存在")
        path = Path(material["path"]).resolve()
        media_root = (self.data_dir / "materials").resolve()
        import line_bridge
        if path.parent != media_root:
            if not line_bridge.check(int(ids[0]),path,self.snapshot,True):raise RuntimeError('流水线未通过来源复核')
        fp=gate26.fingerprint(Path(material['path']),material['kind'],self.platform)
        self.video=material['kind']=='video'
        if any(self.snapshot.get(k,'image' if k=='media_kind' else None)!=v for k,v in fp.items()):
            raise RuntimeError('确认稿的媒体内容、时长或类型变化，请重新确认')
        if self.video and material['mime']!='video/mp4':raise RuntimeError('视频媒体类型不匹配')
        self.material = dict(material)
        self.material["file"] = path

    def bottom(self):
        import io
        from PIL import Image
        im=Image.open(io.BytesIO(self.latest))
        b=io.BytesIO()
        im.crop((0,round(.906*im.height),im.width,round(.98*im.height))).save(b,'PNG')
        items=self.ocr(b.getvalue())
        for z in items:
            for k in ('y','cy'):
                if k in z:z[k]=.906+.074*z[k]
        return items

    def wait_command(self, command_id: int, timeout: float = 45) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.app_ro() as conn:
                row = conn.execute("select id,action,status,detail,finished_at from commands where id=? and device_id=?", (command_id, self.device_id)).fetchone()
            if row and row["status"] == "done":
                self.last_command_at = time.time()
                return dict(row)
            if row and row["status"] in ("failed", "cancelled"):
                raise RuntimeError("命令 #%d %s：%s" % (command_id, row["status"], row["detail"] or "未成功"))
            time.sleep(0.45)
        raise RuntimeError("命令 #%d 回执超时，不能当作成功" % command_id)

    def phone(self, action: str, payload: dict) -> dict:
        self.guard()
        result = self.session.call(self.prefix+"phone-command", "POST", {"action": action, "payload": payload})
        command_id = int(result.get("command_id") or result.get("id") or 0)
        if not command_id:
            raise RuntimeError("主程序未返回手机命令编号")
        return self.wait_command(command_id)

    def board(self, x: float, y: float) -> dict:
        if not (0.02 <= x <= 0.98 and 0.02 <= y <= 0.98):
            raise RuntimeError("点按坐标超出安全范围")
        self.guard()
        result = self.session.call(self.prefix+"manual-action", "POST", {"action": "tap", "x": x, "y": y})
        command_id = int(result.get("command_id") or result.get("id") or 0)
        if not command_id:
            raise RuntimeError("主程序未返回板子命令编号")
        return self.wait_command(command_id)

    def wait_frame(self, after: float, timeout: float = 28):
        frame = self.data_dir / "live" / (str(self.device_id)+".jpg")
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                stamp = frame.stat().st_mtime
                if stamp > after and 0 <= time.time() - stamp < 8:
                    raw = frame.read_bytes()
                    if frame.stat().st_mtime == stamp:
                        return raw, stamp
            except OSError:
                pass
            time.sleep(0.4)
        raise RuntimeError("等待手机新画面超时，禁止按旧画面继续")

    def ocr(self, raw: bytes) -> list[dict]:
        if getattr(self,'local_ocr29',False):
            import u2_reader,asyncio
            return asyncio.run(asyncio.wait_for(u2_reader.scan_editor(raw),timeout=14))
        python = Path(sys.executable).with_name("python.exe")
        reader = Path(__file__).with_name("u2_reader.py")
        process = subprocess.run(
            [str(python), "-B", str(reader), "--editor"], input=raw, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if process.returncode:
            raise RuntimeError("本机中文画面识别失败")
        rows = json.loads(process.stdout or b"[]")
        return rows if isinstance(rows, list) else []

    def rows_after(self, after: float, timeout=28) -> tuple[list[dict], float]:
        raw, stamp = self.wait_frame(after,timeout)
        self.latest = raw
        return self.ocr(raw), stamp

    @staticmethod
    def find(rows: list[dict], *labels: str, last: bool = False) -> dict | None:
        found = [row for row in rows if any(label in str(row.get("text") or "") for label in labels)]
        if not found:
            return None
        return sorted(found, key=lambda row: float(row.get("y") or 0))[-1 if last else 0]

    def click_row(self, row: dict) -> dict:
        return self.board(float(row.get("cx",row["x"])), float(row.get("cy",row["y"])))

    def fresh(self,delay=.65):
        time.sleep(delay)
        return self.rows_after(self.last_command_at+delay*.6)[0]

    def guard(self):
        ops_api.require_auto()
        with self.app_ro() as cx:
            row=cx.execute("""select account_key from devices where id=? and enabled=1 and control_mode='manual'
             and input_mode='hid' and julianday('now')-julianday(phone_last_seen) between -.0001 and 70./86400
             and julianday('now')-julianday(esp_last_seen) between -.0001 and 70./86400
             and exists(select 1 from settings where key='platform_gate' and json_extract(value,'$.active_platform')=?)
             and not exists(select 1 from assignments where device_id=? and status in ('pending','scheduled','running','held'))
             """,(self.device_id,self.platform,self.device_id)).fetchone()
        if not row or tuple(row)!=self.binding:raise RuntimeError("设备绑定、心跳或平台已变化，停止操作")

    def empty_mark(self):
        # Match only the narrow empty input bubble on the 1080 x 2460 editor.
        import io
        from PIL import Image
        im=Image.open(io.BytesIO(self.latest)).convert('L')
        if im.size!=(1080,2460):return False
        return (im.getpixel((510,1076))>195 and im.getpixel((563,1076))<102
                and im.getpixel((594,1076))>im.getpixel((563,1076))+26 and im.crop((541,1058,582,1092)).getextrema()[1]<155)
    def mark_text(self,rows,tag):
        import io
        from PIL import Image
        if any(clean(tag)==clean(i['text']) for i in rows if .15<i['y']<.56):return True
        im=Image.open(io.BytesIO(self.latest));w,h=im.size
        for l,a,r,b in ((.30,.38,.78,.50),(.22,.25,.79,.57)):
            crop=im.crop((round(w*l),round(h*a),round(w*r),round(h*b))).convert('L')
            buf=io.BytesIO();crop.resize((2*crop.width,2*crop.height)).save(buf,'PNG')
            if any(clean(z['text'])==clean(tag) for z in self.ocr(buf.getvalue())):return True
        return False

    def paste_tag(self,text):
        rows=self.fresh()
        if not self.find(rows,'一键标记') or not self.tag_done(rows):raise RuntimeError('未确认小红书原生标记输入框')
        if any(clean(text) in clean(i['text']) for i in rows if .13<i['y']<.54):raise RuntimeError('已有标记，不重复粘贴')
        matches=[i for i in rows if .60<i['y']<.73 and i['x']<.65 and clean(i['text'])==clean(text)]
        if len(matches)==1:
            z=matches[0]
            self.board(z.get('cx',z['x']),min(.73,z.get('cy',z['y'])+.012))
            rows=self.fresh(1.6)
            if self.mark_text(rows,text) or not self.empty_mark() or not self.find(rows,'一键标记'):return
        self.guard()
        cmd=self.session.call(self.prefix+'manual-action','POST',dict(action='chord',keys=['ctrl','v']))
        self.wait_command(int(cmd['command_id']))

    def put(self,text,tag=False):
        # Existing phone-side field paste is explicit and does not send Enter.
        if tag:
            self.paste_tag(text)
        else:self.phone("phone_paste",{"text":text})
        rows=self.fresh(1.2)
        combined=''.join(z['text'] for z in sorted(rows,key=lambda z:(z['y'],z['x'])) if .065<z['y']<(.54 if tag else .72))
        if not tag and self.platform=='xhs':
            a,b=fc.caption_parts(rows,self.snapshot['title'],self.snapshot['final_text'],True)
            if a and (text==self.snapshot['title'] or b and text==self.snapshot['final_text']):return rows
        if tag and fc.readable(text) not in fc.readable(combined):
            import io
            from PIL import Image
            im=Image.open(io.BytesIO(self.latest));w,h=im.size
            for left,top,right,bottom in ((.27,.35,.78,.51),(.22,.25,.79,.57)):
                crop=im.crop((round(w*left),round(h*top),round(w*right),round(h*bottom))).convert('L')
                buf=io.BytesIO();crop.resize((crop.width*2,crop.height*2)).save(buf,'PNG')
                if any(fc.readable(text)==fc.readable(z['text']) for z in self.ocr(buf.getvalue())):combined=text;break
        if fc.readable(text) not in fc.readable(combined):raise RuntimeError("粘贴未完整匹配，需人工核对")
        return rows

    def separate_tags(self,rows,receipt):
        # XiaoHongShu sometimes inserts every new label at the exact same centre.
        # Move only an observed new pill, never drag a face or a presumed coordinate.
        from u2_verify import verify_label,native_boxes
        import io
        from PIL import Image
        prior=receipt.get('prior',[])
        if not prior or not self.find(rows,'标记','滤镜','调整'):return rows
        im=Image.open(io.BytesIO(self.latest)).convert('RGB')
        if not verify_label(self.latest,receipt['label']):return rows
        if all(verify_label(self.latest,v) for v in prior):return rows
        h=round(1080*im.height/im.width)
        for x,y,box in native_boxes(im):
            if not .26<y/h<.62 or not .21<x/1080<.75:continue
            buf=io.BytesIO();box.save(buf,'PNG')
            if not any(clean(i['text'])==clean(receipt['label']) for i in self.ocr(buf.getvalue())):continue
            start=(x+36+box.width/2)/1080
            if not .25<start<.72:continue
            self.guard()
            cmd=self.session.call(self.prefix+'manual-action','POST',dict(action='swipe',x=start,y=y/h,x2=.32,y2=min(.60,y/h+.13),hold_ms=720))
            self.wait_command(int(cmd['command_id']))
            return self.fresh(1.7)
        return rows

    def add_tag(self,rows):
        from line_delivery26 import tags
        evidence=getattr(self,'evidence',[])
        for mark in tags(self.snapshot)[len(evidence):]:
            tag=mark['text'].strip()
            pending=getattr(self,'pending_mark',None)
            if pending:
                if pending['label']!=tag:raise RuntimeError('标记顺序已变化')
                receipt=pending.copy()
                if self.find(rows,'滤镜','贴纸','裁剪') and self.find(rows,'标记') and not self.find(rows,'一键标记'):
                    import io
                    from PIL import Image
                    from u2_verify import native_boxes,verify_label
                    # A clipboard helper can close an empty tag dialog. Re-open only on the bare tool page.
                    if not evidence and not native_boxes(Image.open(io.BytesIO(self.latest)).convert('RGB')) and not verify_label(self.latest,tag) and not self.mark_text(rows,tag):
                        self.pending_mark=None
                        rows,receipt=self.add_one(rows,tag)
                elif self.find(rows,'一键标记') and self.tag_done(rows):
                    if not self.mark_text(rows,tag):
                        if not self.empty_mark():raise RuntimeError('标记框有内容，未重复粘贴')
                        self.guard()
                        rows=self.put(tag,tag=True)
                    done=self.tag_done(rows)
                    if len(done)!=1:raise RuntimeError('标记完成按钮未确认')
                    self.click_row(done[0]);rows=self.fresh(1.8)
            else:rows,receipt=self.add_one(rows,tag)
            receipt['prior']=[z['label'] for z in evidence]
            rows=self.separate_tags(rows,receipt)
            result=self.session.call('/api/admin/u2/markcheck','POST',receipt)
            if not result.get('matched'):raise RuntimeError('未在同一画面确认现有标记及圆点，停止并保留现场')
            evidence.append(receipt);self.evidence=evidence;self.pending_mark=None
        self.tag_ok=bool(evidence)
        return rows

    def tag_done(self,rows):
        exact=fc.buttons(rows,('完成',),.024,.18,.65)
        if exact:return exact
        import io
        from PIL import Image
        im=Image.open(io.BytesIO(self.latest));w,h=im.size
        for left,sc,cut in ((.78,1,110),(.70,2,60),(.75,2,160)):
            crop=im.crop((round(left*w),round(.045*h),round(.99*w),round(.114*h)))
            mask=crop.resize((crop.width*sc,crop.height*sc)).convert('L').point(lambda v:0 if v>cut else 255)
            buf=io.BytesIO();mask.save(buf,'PNG')
            hits=self.ocr(buf.getvalue())
            if len(hits)==1 and clean(hits[0]['text'])=='完成':
                return [dict(x=left+(.99-left)*hits[0]['cx'],y=.045+.069*hits[0]['cy'])]
        return []

    def add_one(self,rows,tag):
        if self.find(rows,'一键标记') and self.tag_done(rows):raise RuntimeError('已有标记编辑框，请先复核，未重复添加')
        for i in range(3):
            tools=[r for r in rows if .775<r['y']<.987 and .015<r['x']<.754 and clean(r['text']) in ('滤镜','文字','裁切','裁剪','调节','调整','标记','拼图','贴纸')]
            if len({clean(r['text']) for r in tools})<2 or max(z['y'] for z in tools)-min(z['y'] for z in tools)>.05:raise RuntimeError('图片编辑栏未确认，未横滑')
            found=[z for z in tools if clean(z['text'])=='标记']
            if len(found)==1:
                clip=self.phone("set_clipboard",{"text":tag})
                stable=self.fresh(1.5)
                toolbar=[r for r in stable if .775<r['y']<.987 and clean(r['text'])=='标记' and abs(found[0]['x']-r['x'])<.06]
                if len(toolbar)!=1:raise RuntimeError('备好剪贴板后工具栏发生变化，未点击')
                field=toolbar[0];xx=field.get('cx',field['x']);yy=field.get('cy',field['y'])
                # On a touch digitizer tap the icon, not the bottom text next to the gesture bar.
                tap=self.board(xx,max(.78,yy-.024));break
            if found or i==2:raise RuntimeError('未确认唯一标记入口，停止')
            y=sum(z.get("cy",z["y"]) for z in tools)/len(tools)
            self.guard()
            cmd=self.session.call(self.prefix+"manual-action","POST",dict(action="swipe",x=.63,y=y,x2=.12,y2=y,hold_ms=380))
            self.wait_command(int(cmd["command_id"]))
            rows=self.fresh()
        editor=self.fresh(1.6)
        if not self.find(editor,'一键标记') and any(clean(i['text'])=='标记' and abs(i['y']-field['y'])<.01 for i in editor):
            tap=self.board(xx+.006,yy-.012)
            editor=self.fresh(1.6)
        return self.fill_label(editor,tag,tap,clip)

    def fill_label(self,editor,tag,tap,clip):
        done=self.tag_done(editor)
        if len(done)!=1:raise RuntimeError('标记编辑框未确认')
        self.pending_mark=dict(device=self.device_id,clip=clip['id'],tap=tap['id'],label=tag)
        editor=self.put(tag,tag=True)
        done=self.tag_done(editor)
        if len(done)!=1:raise RuntimeError('标记完成按钮未确认')
        self.click_row(done[0])
        rows=self.fresh(1.65)
        return rows,dict(device=self.device_id,clip=clip['id'],tap=tap['id'],label=tag)

    def caption_target(self,rows):
        titles=[r for r in rows if .07<r['y']<.53 and clean(r['text']).startswith(('添加标题','填写标题'))]
        if len(titles)==1:return titles[0],False
        if not titles and self.video:
            desc=[r for r in rows if .07<r['y']<.49 and r['x']<.75 and clean(r['text']).startswith(('添加作品描述','填写作品描述','添加描述','分享此刻的想法'))]
            if len(desc)==1:return desc[0],True
        return None,False

    def profile(self,rows):
        names=[clean(z['text']) for z in rows if .03<z['y']<.39]
        full=''.join(clean(z['text']) for z in rows)
        user=clean(self.author)
        matched=user in names
        if not matched and self.platform=='xhs' and getattr(self,'latest',None) and '小红书号' in full:
            import io
            from PIL import Image
            im=Image.open(io.BytesIO(self.latest));w,h=im.size
            buf=io.BytesIO()
            im.crop((round(.27*w),round(.114*h),round(.62*w),round(.157*h))).save(buf,'PNG')
            matched=any(clean(z['text'])==user for z in self.ocr(buf.getvalue()))
        if self.platform=='douyin' and getattr(self,'expected_number',''):
            # Require the bound numeric account AND the base display name before a wrapping parenthesis.
            import re
            matched=(any(re.search('抖音号'+re.escape(self.expected_number)+r'(?![0-9])',clean(z['text'])) for z in rows if .06<z['y']<.38) and
                    any(clean(re.split(r'[（(]',z['text'],1)[0].rstrip('一- '))==user or clean(z['text'])==user for z in rows if .04<z['y']<.31))
        return (matched and ('编辑资料' in full or '编辑主页' in full) and
                ('粉丝' in full or '关注' in full) and ('抖音号' if self.platform=='douyin' else '小红书号') in full)

    def choose_private(self,rows):
        if fc.private_row(rows,self.platform):return rows
        mode=[z for z in rows if .58<z['y']<.88 and z['x']<.4 and any(k in clean(z['text']) for k in ('公开可见','公开所有人可见','互关好友可见','谁可以看','所有人可见'))]
        if len(mode)!=1:raise RuntimeError('未定位到可见范围，请收起键盘并人工核对')
        self.click_row(mode[0]);rows=self.fresh()
        choice=[z for z in rows if z['x']<.6 and z['y']>.32 and clean(z['text']) in ('仅自己可见','私密','私密仅自己可见','私密仅自己')]
        if len(choice)!=1:raise RuntimeError('私密选项未确认')
        self.click_row(choice[0]);rows=self.fresh()
        if not fc.private_row(rows,self.platform):raise RuntimeError('切换后未确认仅自己可见')
        return rows

    def check_final(self,rows,raw):
        if not self.profile_ok or (self.snapshot.get('image_tags') and not self.tag_ok):
            raise RuntimeError('账号或图片标记未经确认')
        if not fc.private_row(rows,self.platform):raise RuntimeError('仅自己可见未确认，已停止')
        matched=fc.caption(rows,self.platform,self.snapshot['title'],self.snapshot['final_text'],getattr(self,'video',False))
        if self.platform=='xhs':
            precise=all(fc.caption_parts(rows,self.snapshot['title'],self.snapshot['final_text']))
            matched=precise if self.snapshot.get('hashtags') else precise or matched
        if not matched:
            raise RuntimeError('发布页标题或完整正文未匹配，已停止')
        if not fc.matches(raw,self.material['file'],self.platform):raise RuntimeError('发布页封面与确认稿未匹配')
        return fc.publish_button(rows,raw,self.platform,self.ocr,getattr(self,"video",False))

    def prepare(self):
        self.preflight()
        self.guard()
        import line_accept27
        if line_accept27.continue_verified(self):return self.begin_verification()
        self.session.call(self.prefix+"view","POST",{"minutes":15})
        self.view_opened=True
        self.last_command_at=time.time()
        import line_dispatch29
        routed29=line_dispatch29.navigate(self)
        if isinstance(routed29,list):
            rows=routed29
            if self.platform=='xhs' and self.pending_mark:
                try:rows=self.add_tag(rows)
                finally:line_dispatch29.checkpoint(self,'editor')
            if self.find(rows,'全部','最近项目','所有照片') and fc.matches(self.latest,self.material['file'],self.platform,gallery=True):
                rows=self.select_media(rows)
            elif self.find(rows,'相机','创作灵感') and self.find(rows,'相册','倒计时'):
                rows=self.select_media(self.album(rows))
            try:
                if fc.matches(self.latest,self.material['file'],self.platform) and fc.private_row(rows,self.platform) and not self.caption_target(rows)[0]:
                    self.check_final(rows,self.latest)
                else:self.complete_editor(rows)
            finally:line_dispatch29.checkpoint(self,'editor')
            if self.snapshot.get('prepare_only',True):return
            return self.begin_verification()
        rows=self.fresh()
        if not self.profile(rows):rows=self.fresh(1)
        if not self.profile(rows):raise RuntimeError("请先在对应手机打开目标平台本人主页，确保作者名、账号和编辑入口可见")
        self.profile_ok=True
        source=self.material['file'].read_bytes()
        if hashlib.sha256(source).hexdigest()!=self.snapshot['media_sha256']:raise RuntimeError('素材在预检后改变')
        pushed=self.phone("push_media",dict(base64=base64.b64encode(source).decode('ascii'),
           filename='hid_'+self.job['job_id'][:12]+self.material['file'].suffix,mime=self.material['mime'] or 'image/jpeg'))
        if '已存相册' not in str(pushed.get('detail') or ''):raise RuntimeError('手机未回执已存相册')
        line_dispatch29.checkpoint(self,'pushed')
        rows=self.fresh(1.8)
        if not self.profile(rows):rows=self.fresh(1.2)
        if not self.profile(rows):raise RuntimeError('账号页面发生变化')
        if not any('首页' in z['text'] and z['y']>.84 for z in rows) and not (routed29 and line_accept27.nav27(self.bottom(),self.platform)):raise RuntimeError('缺少底部导航栏')
        try:
            self.board(.501,.946)
            rows=self.fresh(1.25)
            if self.profile(rows) and self.find(rows,'首页'):
                rows=self.fresh(1.4)
                if self.profile(rows) and self.find(rows,'首页'):
                    self.board(.49,.938);rows=self.fresh(1.85)
            if not (self.platform=='xhs' and self.find(rows,'全部','最近','所有照片','最近项目') and fc.matches(self.latest,self.material['file'],self.platform,gallery=True)):
                rows=self.album(rows)
            rows=self.select_media(rows)
            self.complete_editor(rows)
        finally:line_dispatch29.checkpoint(self,'editor')
        if self.snapshot.get('prepare_only',True):return
        self.begin_verification()

    def album(self,rows):
        album=fc.buttons(rows,('相册','从相册选择'),.44,.96,0)
        if not album and self.platform=='douyin' and self.find(rows,'选择音乐') and self.find(rows,'相机','倒计时') and self.find(rows,'创作灵感','灵感跟拍') and self.find(rows,'翻转','闪光灯'):
            album=[dict(x=.795,y=.815)]
        if len(album)!=1:raise RuntimeError('未确认相册入口')
        self.click_row(album[0]);return self.fresh(1.85)

    def select_media(self,rows):
        if not self.find(rows,'全部','最近','所有照片','相册','图片','视频'):raise RuntimeError('相册页面未确认')
        match=fc.matches(self.latest,self.material['file'],self.platform,gallery=True)
        if not match:raise RuntimeError('相册首图未匹配，未盲选')
        if self.video:
            from line_delivery26 import album_duration,crop_duration
            if not album_duration(rows,match,self.snapshot['video_seconds']) and not crop_duration(self.latest,match,self.snapshot['video_seconds'],self.ocr):raise RuntimeError('相册首项视频时长不匹配或不可读，未点选')
        self.board(match[1],match[2]);return self.fresh(1.8)

    def next_buttons(self,rows):
        nxt=[z for z in rows if .78<z['y']<.98 and z['x']>.47 and clean(z['text']) in ('下一步','下一步1')]
        if nxt or self.platform!='xhs':return nxt
        if not self.find(rows,'一键成片','滤镜','贴纸','裁剪','调节','调整','标记','选择音乐'):
            if self.find(rows,'发布','存草稿','仅自己可见','公开可见','发笔记','添加标题'):return []
            # XHS photo preview sometimes yields no lines in a full-frame OCR pass.
            # Require all three independent preview controls, with a fresh frame.
            import io
            from PIL import Image
            image=Image.open(io.BytesIO(self.latest));w,h=image.size
            def region(l,a,r,b):
                pic=image.crop((round(l*w),round(a*h),round(r*w),round(b*h)))
                buf=io.BytesIO()
                pic.resize((pic.width*2,pic.height*2)).save(buf,'PNG')
                return self.ocr(buf.getvalue())
            if not self.find(region(.016,.904,.48,.977),'一键成片') or not self.find(region(.83,.036,.998,.102),'选择'):return []
            hits=region(.50,.903,.972,.97)
            if len(hits)!=1 or clean(hits[0]['text'])!='下一步':return []
            return [dict(x=.50+.472*hits[0]['cx'],y=.903+.067*hits[0]['cy'])]
        import io
        from PIL import Image
        im=Image.open(io.BytesIO(self.latest));w,h=im.size
        for left in (.50,.68):
            crop=im.crop((round(w*left),round(h*.911),round(w*.976),round(h*.968))).convert('RGB').getchannel('G').point(lambda x:0 if x>110 else 255)
            for sc in (1.25,1.,.8):
                b=io.BytesIO();crop.resize((round(crop.width*sc),round(crop.height*sc))).save(b,'PNG')
                got=self.ocr(b.getvalue())
                if len(got)==1 and clean(got[0]['text']) in ('下一步','下一步1'):
                    return [dict(x=left+(.976-left)*got[0]['cx'],y=.911+.057*got[0]['cy'])]
        return []

    def complete_editor(self,rows):
        previous=None
        for n in range(4):
            if self.caption_target(rows)[0]:break
            if self.snapshot.get('image_tags') and not self.tag_ok and any(z['y']>.775 and clean(z['text']) in ('标记','文字','滤镜','裁切','裁剪','调整','调节','贴纸') for z in rows):
                rows=self.add_tag(rows)
            nxt=self.next_buttons(rows)
            if len(nxt)!=1:raise RuntimeError('下一步入口未确认，已停止')
            signature=tuple(bool(self.find(rows,k)) for k in ('选择音乐','一键成片','选择','限时日常','滤镜','文字'))
            if signature==previous:raise RuntimeError('下一步后页面未变化，已停下，避免重复点按')
            previous=signature
            if self.video and self.find(rows,'限时日常') and not self.find(rows,'发作品','存草稿','提交作品'):
                # The hardware's configured height may omit Android's navigation inset.
                from PIL import Image
                import io
                cx,cy=nxt[0].get('cx',.74),nxt[0].get('cy',.93)
                with Image.open(io.BytesIO(self.latest)) as im:
                    w,h=im.size
                    with self.app_ro() as c:
                        dims=c.execute('select screen_w,screen_h from devices where id=?',(self.device_id,)).fetchone()
                    ratio=(h/w)*(dims[0]/dims[1]) if dims and all(dims) else 1
                    adjusted=cy*ratio if 1<=ratio<=1.04 else cy
                    if not .55<cx<.94 or not .84<cy<.967:raise RuntimeError('下一步位置超出编辑区')
                    self.board(min(.82,cx+.025),min(.962,adjusted))
            else:self.click_row(nxt[0])
            rows=self.fresh(2)
        title,combined=self.caption_target(rows)
        if not title or title['y']>.53:raise RuntimeError('未识别空白标题栏')
        if self.snapshot.get('image_tags') and not self.tag_ok:raise RuntimeError('未完成标记')
        if not fc.matches(self.latest,self.material['file'],self.platform):raise RuntimeError('未确认编辑页封面，未输入正文')
        rows=self.choose_private(rows)
        title,combined=self.caption_target(rows)
        if not title or title['y']>.53:raise RuntimeError('标题栏发生变化')
        self.click_row(title);self.fresh()
        if combined:
            rows=self.put(self.snapshot['title'].strip()+'\n'+self.snapshot['final_text'])
        else:
            rows=self.put(self.snapshot['title'].strip())
            body=self.find(rows,'添加正文','分享此刻','添加描述','添加作品描述','填写正文','分享你的想法')
            if not body or body['y']>.64:raise RuntimeError('空白正文栏未确认')
            self.click_row(body);self.fresh()
            rows=self.put(self.snapshot['final_text'])
        if not fc.private_row(rows,self.platform):
            # Only dismiss a positively identified keyboard after the full text was read back.
            if keyboard_present(rows):
                self.phone('hid_back',{})
                rows=self.fresh(1.4)
            for i in range(3):
                if fc.private_row(rows,self.platform):break
                rows=self.fresh(1.5)
                if fc.private_row(rows,self.platform):break
        self.check_final(rows,self.latest)

    def begin_verification(self):
        verify=self.session.call('/api/admin/u2/verify','POST',dict(device=self.device_id,draft=0,
             platform=self.platform,author=self.author,anchor=self.snapshot['title'].strip(),goal='private',
             pending_click=True))
        self.verify_id=int(verify.get('id') or 0)
        if not self.verify_id:raise RuntimeError('作品核验没有启动，禁止提交')

    def ready_to_click(self):
        if self.snapshot.get('prepare_only',True) or self.visibility!='private' or not self.verify_id:
            raise RuntimeError('未授权私密提交')
        self.preflight()
        rows,stamp=self.rows_after(time.time())
        button=self.check_final(rows,self.latest)
        if time.time()-stamp>3:
            # Slow OCR must finish before reserving a click. Compare with a new
            # frame byte-for-byte over the entire page below the status bar.
            import io
            from PIL import Image
            def page(data):
                im=Image.open(io.BytesIO(data)).convert('RGB')
                return (im.size,im.crop((0,round(im.height*.05),im.width,im.height)).tobytes())
            original=page(self.latest)
            for n in range(6):
                raw,ts=self.wait_frame(time.time(),timeout=5)
                if page(raw)==original and time.time()-ts<2:
                    stamp=ts
                    break
            else:raise RuntimeError('当前发布页与核对帧有变动，未申请发布点击')
        if time.time()-stamp>5:raise RuntimeError('最终画面过期')
        with self.app_ro() as db:
            if not db.execute("select 1 from hid_u2_verify where id=? and device_id=? and platform=? and expected='private' and state='watching'",(self.verify_id,self.device_id,self.platform)).fetchone():raise RuntimeError('核验已停止')
        if getattr(self,'click_attempted',False):raise RuntimeError('已尝试提交，禁止重发')
        self.checked_click=(button,stamp,self.verify_id)

    def publish_once(self):
        if not getattr(self,'checked_click',None):self.ready_to_click()
        button,stamp,vid=self.checked_click
        self.checked_click=None
        if self.snapshot.get('prepare_only',True) or self.visibility!='private' or self.verify_id!=vid or time.time()-stamp>5 or getattr(self,'click_attempted',False):
            raise RuntimeError('发布资格过期或已经使用')
        self.click_attempted=True
        receipt=self.click_row(button)
        self.session.call('/api/admin/u2/verify/%d/arm'%self.verify_id,'POST',dict(command=receipt['id']))
        return 'command:%d'%receipt['id']

    def private_photo(self,rows):
        import re
        if self.platform!='xhs' or self.video or not self.material:return None
        flags=[t for t in rows if clean(t['text'])=='仅自己可见' and t['x']<.4 and .44<t['y']<.83]
        if len(flags)!=1:return None
        m=fc.matches(self.latest,self.material['file'],'xhs_post')
        if not m or m[0]>15 or not .04<flags[0]['y']-m[2]<.2:return None
        title=clean(self.snapshot['title'])
        recent=any(re.match(r'^(刚刚|[1-9]分钟前)',clean(z['text'])) and z['x']<.28 and .04<z['y']-flags[0]['y']<.18 for z in rows)
        if not recent or not any(z['x']<.48 and .015<z['y']-flags[0]['y']<.097 and clean(z['text']).startswith(title[:4]) for z in rows):return None
        return m[1:]
    def open_owner_tab(self,attempt=0):
        # Call only after positive navigation-bar detection. Stay within the right-most tab.
        import io
        from PIL import Image
        with Image.open(io.BytesIO(self.latest)) as im:
            w,h=im.size
        with self.app_ro() as c:
            dims=c.execute('select screen_w,screen_h from devices where id=?',(self.device_id,)).fetchone()
        ratio=h*dims[0]/(w*dims[1]) if dims and all(dims) else 1
        y=.952 if self.platform=='xhs' else .947
        y=min(.971,y*ratio) if 1<=ratio<=1.04 else y
        self.board((.901,.927,.887)[min(2,attempt)],y)

    def open_latest(self):
        # Only open an exact title on the owner's list. Never use a 'just now' fallback.
        after=self.last_command_at
        deadline=time.monotonic()+45
        dismissed=False;opened=False;private_list=False;navigation=0
        while time.monotonic()<deadline:
            self.guard()
            with self.app_ro() as c:
                if not c.execute("select 1 from hid_u2_verify where id=? and state='watching'",(self.verify_id,)).fetchone():return
            rows,after=self.rows_after(after,timeout=8)
            if not dismissed and self.find(rows,'及时获得动态提醒') and self.find(rows,'仅开启朋友通知') and self.find(rows,'禁止'):
                self.phone('hid_back',{});dismissed=True;after=self.last_command_at
                continue
            if self.platform=='xhs' and self.find(rows,'编辑和权限设置') and self.find(rows,'评论') and any(clean(z['text'])==clean(self.author) for z in rows if .03<z['y']<.15):
                if not getattr(self,'revealed',False) and not self.find(rows,'浏览'):
                    self.revealed=True
                    c=self.session.call(self.prefix+'manual-action','POST',dict(action="swipe",x=.51,y=.74,x2=.51,y2=.35,hold_ms=540))
                    self.wait_command(int(c['command_id']));after=self.last_command_at
                    continue
                return
            if self.profile(rows):
                titles=[r for r in rows if .31<r['y']<.89 and clean(r['text'])==clean(self.snapshot['title'])]
                if len(titles)==1:
                    self.click_row(titles[0])
                    if self.platform!='xhs':return
                    after=self.last_command_at;time.sleep(1.4);continue
                loc=self.private_photo(rows)
                if loc:
                    self.board(*loc);after=self.last_command_at;time.sleep(1.4);continue
                if self.platform=='xhs' and not private_list:
                    links=[z for z in rows if .31<z['y']<.69 and .15<z['x']<.5 and '私密' in clean(z['text'])]
                    if len(links)==1:
                        self.click_row(links[0]);private_list=True;after=self.last_command_at
                if self.platform=='douyin' and not private_list:
                    links=[z for z in rows if .35<z['y']<.80 and z['x']<.42 and '私密作品' in clean(z['text'])]
                    if len(links)==1:
                        self.click_row(links[0]);private_list=True;after=self.last_command_at
            elif self.video and any('私密作品' in clean(z['text']) for z in rows if z['y']<.19):
                loc=fc.first_private_video(self.latest,self.material['file'])
                if loc:self.board(*loc);return
            elif navigation<3 and not private_list and not self.find(rows,'发布中','上传中','发布失败','重新上传','存草稿','发作品','下一步','发布笔记') and (__import__('line_accept27').nav27(rows,self.platform) or __import__('line_accept27').nav27(self.bottom(),self.platform)):
                navigation+=1
                self.open_owner_tab(navigation-1)
                opened=True;after=self.last_command_at+1.9
            elif any('评论' in z['text'] for z in rows):return
            elif not opened and not self.find(rows,'发布中','上传中','审核中','存草稿','发作品','发布','发笔记','重试','草稿','失败'):
                me=fc.buttons(rows,('我',),.87,.982,.78)
                if len(me)==1 and self.find(rows,'首页'):
                    self.click_row(me[0]);opened=True;after=self.last_command_at
            time.sleep(1)

    def verification(self) -> dict:
        if not self.verify_id:
            raise RuntimeError("缺少作品核验编号")
        deadline = time.time() + 125
        while time.time() < deadline:
            with self.app_ro() as conn:
                row = conn.execute("select id,state,reason,actual,digest from hid_u2_verify where id=? and device_id=? and platform=? and expected='private'", (self.verify_id,self.device_id,self.platform)).fetchone()
            if row and row["state"] != "watching":
                return dict(row)
            time.sleep(0.7)
        raise RuntimeError("作品详情核验超时")

    def cleanup(self) -> list[str]:
        errors = []
        if self.verify_id:
            try:
                with self.app_ro() as conn:
                    row = conn.execute("select state from hid_u2_verify where id=?", (self.verify_id,)).fetchone()
                if row and row["state"] == "watching":
                    self.session.call("/api/admin/u2/verify/%d/stop" % self.verify_id, "POST", {})
            except Exception as exc:
                errors.append("停止核验：" + str(exc)[:160])
        if self.view_opened:
            try:
                self.session.call(self.prefix+"view-stop", "POST", {})
            except Exception as exc:
                errors.append("关闭画面：" + str(exc)[:160])
            try:
                self.session.call("/api/admin/platform-gate", "PUT", {"active_platform": "paused", "strict_mutex": True})
            except Exception as exc:
                errors.append("恢复平台暂停：" + str(exc)[:160])
        return errors
