"""统一版启动与完整性检查。不会切总闸、恢复设备或创建空库。"""
from pathlib import Path
import sys, json, time, urllib.request, hashlib, subprocess, sqlite3, socket, webbrowser
home=Path(__file__).resolve().parent
sys.path.insert(0,str(home/"python_deps"))
def stop(reason):
    print(reason)
    sys.exit(1)
def read(url):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url,timeout=3) as response:
        return response.read()
def active(port):
    with socket.socket() as s:
        s.settimeout(.5)
        return s.connect_ex(("127.0.0.1",port))==0
def wait(port):
    for _ in range(60):
        if active(port):return
        time.sleep(.35)
    stop("服务启动超时，请查看日志。端口 "+str(port))
def main():
    doc=json.loads((home/"U2-manifest.json").read_text(encoding="utf8"))
    for rel,sha in doc["files"].items():
        file=home/rel
        if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()!=sha:
            stop("文件缺失或被其他版本覆盖，请先核对统一包。"+rel)
    db=home/"data/app.db"
    if not db.is_file():stop("请在原中控目录运行。未找到原数据库，已停止，避免产生第二套数据。")
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as c:
        if c.execute("select count(*) from sqlite_master where name in ('hid_u3_repeats','hid_u3_paths','hid_u3_dialogue','hid_u3_requeue','hid_u2_incoming')").fetchone()[0]!=5:
            stop("数据库尚未完成 U3 迁移。请先备份并按升级说明处理。")
        if c.execute("select count(*) from sqlite_master where type='trigger' and name in ('hid_mm1_submission','hid_mm1_receipt','hid_mm1_forget','hid_mm1_reset')").fetchone()[0]!=4:
            stop("缺少相册回执组件，请先核对数据库版本。")
        if c.execute("select count(*) from sqlite_master where type='table' and name in ('hid_u2_turns','hid_u2_review','hid_u2_no_friend','hid_u2_verify')").fetchone()[0]!=4:
            stop("缺少 U2 数据组件，请先在已备份的 U1 库中完成升级。")
        invalid=[r[0] for r in c.execute("select id,path from materials where length(path)>0") if not Path(r[1]).is_file() or (Path(r[1]).resolve().parent!=(home/"data/materials").resolve() and not (Path(r[1]).resolve().is_relative_to(Path(r"D:\霖哥内容工厂素材库\09_流水线输出\成片")) and Path(r[1]).resolve()==Path(r[1])))]
        if invalid:print("警告，以下素材路径无效，请核对迁移记录",invalid)
    url="http://127.0.0.1:8787/"
    verify="--check" in sys.argv
    if not active(8787) and not verify:
        subprocess.Popen([str(home/"HID中控.exe")],cwd=home,creationflags=subprocess.CREATE_NO_WINDOW)
        wait(8787)
    if not active(8787) or read(url)!=(home/"_internal/static/index.html").read_bytes():
        stop("主程序未运行或正在使用其他版本，请检查端口 8787。")
    if not active(8788) and not verify:
        import fastapi,uvicorn
        subprocess.Popen([sys.executable,"-B",str(home/"_internal/extensions/wechat_addons.py")],
                         cwd=home,creationflags=subprocess.CREATE_NO_WINDOW)
        wait(8788)
    status=json.loads(read("http://127.0.0.1:8788/api/health")) if active(8788) else {}
    required={"copy_first_17","studio_f8","profiles_f9","factory_cleanup_f2","factory_drafts_f4","factory_stories_f6","factory_unified_f7"}
    if status.get("story_version")!="20261216-F9" or status.get("version")!=doc["version"] or not required.issubset(status.get("features",[])):
        stop("统一扩展未运行或与主程序版本不一致。")
    print("统一版检查通过",doc["version"],url)
    if not verify:webbrowser.open(url)
if __name__=="__main__":main()
