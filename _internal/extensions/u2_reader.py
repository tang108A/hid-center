import asyncio,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python_deps'))
sys.path.insert(0,str(Path(__file__).resolve().parent/'ocr_lib'))
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.graphics.imaging import BitmapDecoder
from winrt.windows.storage.streams import InMemoryRandomAccessStream,DataWriter
from winrt.windows.globalization import Language

async def scan(raw):
    stream=InMemoryRandomAccessStream()
    writer=DataWriter(stream)
    writer.write_bytes(raw)
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    dec=await BitmapDecoder.create_async(stream)
    image=await dec.get_software_bitmap_async()
    try:
        engine=OcrEngine.try_create_from_language(Language('zh-Hans-CN'))
        if engine is None:raise RuntimeError("Chinese OCR unavailable")
        res=await engine.recognize_async(image)
        return [dict(x=round(l.words[0].bounding_rect.x/image.pixel_width,3),y=round(l.words[0].bounding_rect.y/image.pixel_height,3),cx=round((l.words[0].bounding_rect.x+l.words[-1].bounding_rect.x+l.words[-1].bounding_rect.width)/2/image.pixel_width,4),cy=round((l.words[0].bounding_rect.y+l.words[0].bounding_rect.height/2)/image.pixel_height,4),text=l.text.replace(' ','')) for l in res.lines if len(l.words)]
    finally:
        image.close()
        stream.close()
async def scan_editor(raw):
    import io
    from PIL import Image,ImageChops
    rows=await scan(raw)
    pic=Image.open(io.BytesIO(raw))
    w,h=pic.size
    if w>=h or w*h>14000000:return rows
    if rows and any('存草稿' in i['text'] or '发布笔记' in i['text'] for i in rows):
        # A thin title and a multi-line caption use different weights on XHS.
        # Re-read both from the same frame. Never fill letters from the expected text.
        for top,bottom,focus in ((.22,.49,'page'),(.18,.493,'focus')):
            area=pic.crop((round(.017*w),round(top*h),round(.98*w),round(bottom*h))).convert('RGB').getchannel('G')
            variants=[]
            for img in (area,area.point(lambda v:0 if v>100 else 255)):
                buf=io.BytesIO();img.save(buf,'PNG')
                variants.append(await scan(buf.getvalue()))
            if focus=='page':
                # At the last glyph the insertion caret sometimes joins the text.
                # Read the entire caption at a second scale, excluding only blank margins.
                for edge in (.45,.47):
                    tail=pic.crop((round(.017*w),round(edge*h),round(.98*w),round(.49*h))).convert('L')
                    if tail.getextrema()[0]<160:continue
                    part=pic.crop((round(.017*w),round(.22*h),round(.98*w),round(edge*h))).convert('RGB')
                    buf=io.BytesIO()
                    part.resize((int(part.width*1.3),int(part.height*1.3))).save(buf,'PNG')
                    variants.append(await scan(buf.getvalue()))
            rows[0]['readback_'+focus]=[[x['text'] for x in v] for v in variants]
    def tools():
        return {z["text"] for z in rows if z["x"]<.75 and z["y"]>.775 and z["text"] in ("文字","滤镜","贴纸","裁切","裁剪","调节","调整","标记","拼图")}
    async def region(box,width):
        a,b,x,y=box
        tmp=pic.crop(box).resize((width,round((y-b)*width/(x-a))),Image.Resampling.LANCZOS)
        buf=io.BytesIO();tmp.save(buf,"PNG")
        found=await scan(buf.getvalue())
        for z in found:
            for k in ("x","cx"):z[k]=(a+z[k]*(x-a))/w
            for k in ("y","cy"):z[k]=(b+z[k]*(y-b))/h
        return found
    if (w<1050 or tools()) and (len(tools())<2 or "标记" not in tools()):
        extra=await region((0,round(h*.77),w,h),1540)
        for z in extra:
            if z["text"] in ("文字","滤镜","贴纸","裁切","裁剪","调节","调整","标记","拼图") and z["text"] not in tools():
                rows.append(z)
    if len(tools())>=2 and not any(z["y"]>.78 and z["x"]>.47 and "下一步" in z["text"] for z in rows):
        # Read only an isolated coloured button. Its colour alone never permits a tap.
        ox,oy=round(.70*w),round(.81*h)
        red,green,blue=pic.convert("RGB").crop((ox,oy,w,h)).split()
        mask=ImageChops.darker(ImageChops.subtract(red,green),ImageChops.subtract(red,blue))
        bounds=mask.point(lambda x:255 if x>110 else 0).getbbox()
        if bounds:
            a,b,x,y=bounds
            if .115*w<x-a<.29*w and .022*h<y-b<.084*h:
                box=(max(0,ox+a-3),max(0,oy+b-3),min(w,ox+x+3),min(h,oy+y+3))
                # Compare only the text silhouette for 下一步 from the known image editor.
                # Three characters, centred, at least two other labelled tools present.
                # No signature fallback on a final publish screen.
                field=green.crop(bounds)
                text_box=field.point(lambda t:255 if t>155 else 0).getbbox()
                if text_box and not any(any(s in z['text'] for s in ('发作品','发布笔记','存草稿','仅自己可见','公开可见','发笔记')) for z in rows):
                    l,t,r,d=text_box
                    baseline=0x3c000100e000010388000106980011049000090ffdff8700d80003009000010790001ff080001ff
                    if (2.9<(r-l)/(d-t)<3.55 and .4<(r-l)/field.width<.62
                         and abs((l+r)/field.width-1)<.09 and abs((t+d)/field.height-1)<.12):
                        glyph=field.crop(text_box).resize((32,10))
                        sig=sum(1<<i for i,p in enumerate(glyph.get_flattened_data()) if p>=125)
                        if (sig^baseline).bit_count()<=24:
                            rows.append(dict(text="下一步",x=(ox+a+l)/w,y=(oy+b+t)/h,
                              cx=(ox+(a+x)/2)/w,cy=(oy+(b+y)/2)/h))
                            return rows
                for size in (450,340,620):
                    found=[z for z in await region(box,size) if z["text"]=="下一步"]
                    if len(found)==1:
                        rows.append(found[0]);break
    return rows

if __name__=='__main__':
    print(json.dumps(asyncio.run((scan_editor if "--editor" in sys.argv else scan)(sys.stdin.buffer.read()))))
