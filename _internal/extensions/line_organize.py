"""One-shot, non-destructive green-screen organizer. Sources are never moved or overwritten."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python_deps'))
sys.path.insert(0, str(ROOT / '_internal' / 'extensions'))

import line_assets as b
import story_api as a

MEDIA = {'.mp4', '.mov', '.m4v', '.mkv', '.webm'}
KEYWORDS = {
    '笑-憋笑-吃瓜': ('笑', '吃瓜', 'happy', '开心', '高兴', '欢乐', '喜庆', '恭喜', '生日快乐', '祝福'),
    '哭-委屈-难受': ('哭', '委屈', '难受', '忧伤', '忧郁', '悲伤', '抽泣', '流泪', '落泪'),
    '无语-呆滞-破防': ('无语', '呆滞', '破防', '发呆', '目瞪', '震惊', '惊异', '惊讶', '疑惑', '痴呆', '麻木', '蔑视', '不屑', '冷漠', 'huh', '死亡凝视', '不知所措', '晕死', '生无可恋', '不可置信'),
    '手舞足蹈': ('手舞足蹈', '跳舞', '舞蹈', '摇摆', '蹦迪', '蹦跳', '劲舞', '舞爪', '花手', '科目三', '扭屁股', '韵律', '摇头摆尾', '动次打次', '猫狗共舞', '肚皮舞', 'dance', 'makeba'),
}


def emotion_for_text(value):
    name = str(value).lower()
    found = [emotion for emotion, words in KEYWORDS.items() if any(word in name for word in words)]
    return found[0] if len(found) == 1 else ''


def safe_member(name):
    path = PurePosixPath(str(name).replace('\\', '/'))
    return (not path.is_absolute() and '..' not in path.parts and len(str(path)) <= 240
            and not re.match(r'^[a-zA-Z]:', str(path)) and not any(ord(x) < 32 for x in str(path)))


def clean_stem(value):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip(' ._')
    return (value or '绿幕素材')[:64]


def target_for(folder, source_name, sha, suffix):
    return folder / (clean_stem(Path(source_name).stem) + '__' + sha[:12] + suffix.lower())


def link_without_duplicate(source, dest):
    """Same-volume hardlink preserves the source without another media payload."""
    try:
        os.link(source, dest)
        return 'hardlink'
    except (OSError, NotImplementedError):
        shutil.copy2(source, dest)
        return 'copy'


def frame_metrics(path, duration):
    middle = max(.1, duration * .5)
    end = max(.2, duration - .1)
    select = f"select='eq(n,0)+gte(t,{middle:.3f})+gte(t,{end:.3f})',scale=64:36,format=rgb24"
    try:
        run = subprocess.run([str(a.FF), '-nostdin', '-hide_banner', '-loglevel', 'error', '-i', str(path),
                              '-vf', select, '-fps_mode', 'vfr', '-frames:v', '3', '-f', 'rawvideo', '-'],
                             capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return {'black': True, 'green_ratio': 0, 'frames': 0}
    data = run.stdout
    frames = []
    size = 64 * 36 * 3
    for offset in range(0, len(data) - size + 1, size):
        frame = data[offset:offset + size]
        luminance = sum(frame[0::3]) / (64 * 36)
        green = sum(1 for i in range(0, size, 3)
                    if frame[i + 1] > 50 and frame[i + 1] > frame[i] * 1.25 and frame[i + 1] > frame[i + 2] * 1.25)
        frames.append((luminance, green / (64 * 36)))
    return {'black': not frames or all(x[0] < 7 for x in frames),
            'green_ratio': round(max((x[1] for x in frames), default=0), 4), 'frames': len(frames)}


def inspect_media(path):
    meta = a.probe(path)
    metrics = frame_metrics(path, float(meta.get('duration') or 0))
    quality, note = '', ''
    if not meta.get('w') or not meta.get('duration') or metrics['black']:
        quality, note = 'blocked', '解码失败、有效画面缺失或抽帧均为黑屏'
    elif not meta.get('audio'):
        quality, note = 'review', '未检测到音轨，不进入当前绿幕音效自动池'
    elif metrics['green_ratio'] < .015:
        quality, note = 'review', '绿色背景特征不明显，需人工确认抠像方式'
    return meta, metrics, quality, note


def mark(path, sha, emotion, quality, note):
    if not quality:
        return
    value = {'tags': emotion, 'rights': '仅内部', 'proof': '', 'usage': '', 'sha': sha,
             'checked': False, 'labelRev': 0, 'quality': quality, 'review': note}
    with b.db() as c:
        c.execute('insert or replace into marks values(?,?)', (b.identify(path), a.pack(value)))


def main(password):
    b.init()
    folders = b.emotion_folders()
    if set(folders) != set(b.EMOTIONS):
        raise RuntimeError('四个既有情绪目录未完整匹配，停止整理')
    report = {'sources': [str(b.PET_SOURCE), str(b.MIX_SOURCE)], 'target': str(b.GREEN),
              'source_files_untouched': True, 'counts': {}, 'items': [], 'errors': []}
    known = set()

    def record(source, emotion, status, dest=None, **extra):
        key = emotion or '待复核'
        report['counts'][key] = report['counts'].get(key, 0) + 1
        report['counts'][status] = report['counts'].get(status, 0) + 1
        item = {'source': str(source), 'emotion': emotion, 'status': status, **extra}
        if dest:
            item['target'] = str(dest)
        report['items'].append(item)

    def accept(source, emotion, dest, method):
        meta, metrics, quality, note = inspect_media(dest)
        mark(dest, a.digest(dest), emotion, quality, note)
        status = '隔离' if quality == 'blocked' else '待复核' if quality == 'review' else '已归类'
        record(source, emotion, status, dest, method=method, quality=quality, review=note,
               duration=meta.get('duration', 0), audio=bool(meta.get('audio')), **metrics)

    for source in sorted(b.PET_SOURCE.rglob('*')):
        if not source.is_file() or source.suffix.lower() not in MEDIA:
            continue
        emotion = emotion_for_text(source.name)
        if not emotion:
            record(source, '', '待复核', reason='文件名无法唯一映射四类情绪')
            continue
        sha = a.digest(source)
        if sha in known:
            record(source, emotion, '内容去重')
            continue
        dest = target_for(folders[emotion], source.name, sha, source.suffix)
        if dest.exists():
            known.add(sha)
            record(source, emotion, '已存在')
            continue
        method = link_without_duplicate(source, dest)
        known.add(sha)
        accept(source, emotion, dest, method)

    for archive in sorted(b.MIX_SOURCE.rglob('*.zip')):
        try:
            with zipfile.ZipFile(archive) as zf:
                members = [x for x in zf.infolist() if not x.is_dir() and Path(x.filename).suffix.lower() in MEDIA]
                if not members:
                    record(archive, '', '待复核', reason='压缩包内没有支持的媒体文件')
                    continue
                for member in members:
                    if not safe_member(member.filename) or member.file_size > 800 * 1024 * 1024:
                        record(archive, '', '隔离', reason='媒体路径不安全或单文件过大', member=member.filename)
                        continue
                    inner = emotion_for_text(Path(member.filename).name)
                    outer = emotion_for_text(archive.name)
                    emotion = inner or outer
                    if not emotion or inner and outer and inner != outer:
                        record(archive, '', '待复核', reason='压缩包与媒体情绪不能唯一对应', member=member.filename)
                        continue
                    try:
                        data = zf.read(member, pwd=password.encode('utf8'))
                    except (RuntimeError, zipfile.BadZipFile, NotImplementedError) as ex:
                        record(archive, emotion, '解压失败', reason=type(ex).__name__, member=member.filename)
                        continue
                    sha = hashlib.sha256(data).hexdigest()
                    if sha in known:
                        record(archive, emotion, '内容去重', member=member.filename)
                        continue
                    dest = target_for(folders[emotion], Path(member.filename).name, sha, Path(member.filename).suffix)
                    if dest.exists():
                        known.add(sha)
                        record(archive, emotion, '已存在', member=member.filename)
                        continue
                    with dest.open('xb') as out:
                        out.write(data)
                    known.add(sha)
                    accept(archive, emotion, dest, 'zip-media')
        except (OSError, zipfile.BadZipFile, RuntimeError) as ex:
            report['errors'].append({'source': str(archive), 'error': type(ex).__name__})

    dest = b.STORE / 'green_import_report.json'
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf8')
    print(json.dumps({'report': str(dest), 'counts': report['counts'], 'errors': len(report['errors'])}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--password-env', default='HID_GREEN_ZIP_PASSWORD')
    args = parser.parse_args()
    password = os.environ.get(args.password_env, '')
    if not password:
        raise SystemExit('缺少本次解压密码环境变量')
    main(password)
