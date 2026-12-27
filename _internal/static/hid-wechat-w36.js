/* W36. Private contact options live inside WeChat > running status. */
(() => {
  "use strict";
  const endpoint = "/api/admin/w36";
  window.hidConversation36 = async ({extApi,post,esc}) => {
    if (document.querySelector("#wc36")) return;
    const dlg=document.createElement("dialog");
    dlg.id="wc36";
    dlg.setAttribute("aria-labelledby","wc36title");
    dlg.innerHTML='<style id="wc36-css">'+
      '#wc36{width:min(900px,95vw);max-height:91vh;overflow:auto;padding:0;border:1px solid #cbd9de;border-radius:16px;color:#163442;background:#f5f8fa;font:15px/1.65 "Microsoft YaHei",sans-serif;box-shadow:0 24px 70px #102b4240}'+
      '#wc36::backdrop{background:#122d4390}#wc36 *{box-sizing:border-box;overflow-wrap:anywhere}#wc36 .wcbar{position:sticky;top:0;padding:16px 22px 10px;background:white;border-bottom:1px solid #d1dfe6;z-index:1}'+
      '#wc36 .wchead,#wc36 .wcrow{display:flex;align-items:center;flex-wrap:wrap;gap:10px}#wc36 .wchead{justify-content:space-between}#wc36 .wcrow{margin:8px 0}#wc36 h2,#wc36 h3{color:#17364b;margin:0}#wc36 h2{font-size:20px}#wc36 h3{font-size:16px}'+
      '#wc36 section{margin:14px 18px;padding:16px 18px;background:white;border:1px solid #dbe5e9;border-radius:12px}#wc36 small,#wc36 .wchint{font-size:13px;color:#526c7e}#wc36 p{margin:5px 0}'+
      '#wc36 button,#wc36 input,#wc36 textarea,#wc36 select{font:inherit;color:#1d4258;background:white;border:1px solid #c4d5df;padding:7px 12px;border-radius:8px;max-width:100%;min-height:36px}#wc36 button{cursor:pointer}#wc36 button:disabled{opacity:.5;cursor:wait}#wc36 button:hover{border-color:#097361}'+
      '#wc36 button[data-active],#wc36 .wcok{background:#106a5d;color:white;border-color:#106a5d}#wc36 textarea{width:100%;resize:vertical;min-height:82px}#wc36 .wcwarn{color:#995500}#wc36 #wc36msg{font-size:14px;color:#09685c}#wc36 #wc36msg.err{color:#ac3126}#wc36 time{font-size:13px;color:#577181}</style>'+
      '<div class="wcbar"><div class="wchead"><h2 id="wc36title">微信沟通 · W36</h2><div class="wcrow"><button data-op="reload">刷新</button><button data-op="exit">关闭</button></div></div><div id="wc36tabs" class="wcrow"></div><div id="wc36msg" role="status">读取中…</div></div><div id="wc36body"></div>';
    document.body.appendChild(dlg);
    dlg.onclose=()=>dlg.remove();
    dlg.showModal();
    const el=s=>dlg.querySelector(s),body=el('#wc36body'),msg=el('#wc36msg');
    let data,tab="review",changed=false,saving=false,selected=0,contact=0;
    const btn=(op,label,attrs='')=>'<button type="button" data-op="'+op+'" '+attrs+'>'+esc(label)+'</button>';
    const options=(entries,key)=>Object.entries(entries).map(([k,v])=>'<option value="'+esc(k)+'" '+(k===key?'selected':'')+'>'+esc(v)+'</option>').join('');
    const time=v=>esc(new Date(String(v).replace(' ','T')+'Z').toLocaleString('zh-CN',{hour12:false}));
    const block=(head,content)=>'<section><h3>'+esc(head)+'</h3>'+content+'</section>';
    const hint=x=>'<p class="wchint">'+esc(x)+'</p>';
    const status={executed:"任务已执行",active:"进行中",waiting:"排队中",manual:"待人工",draft:"仅拟稿",reading:"转写中",stopped:"已停止",cancelled:"已取消"};
    const tabs={review:'沟通复盘',attention:'待处理',modes:'联系人模式',styles:'表达规则',options:'接待设置'};
    function info(t,bad=false){msg.textContent=t;msg.className=bad?'err':''}
    async function load(){data=await extApi(endpoint);info('');render()}
    function render(){
      changed=false;
      el('#wc36tabs').innerHTML=Object.entries(tabs).map(([k,v])=>btn('tab',v+(k==='attention'?' '+data.pending.length:''),'data-key="'+k+'" '+(tab===k?'data-active':''))).join('');
      if(tab==='review'){
        body.innerHTML=block('本次升级后的最近 30 轮',hint('只展示已记录的新接待。核对实际话术后，可将去掉个人信息的写法保存为示例。保存不会发送消息。'))+
          (data.turns.map((x,i)=>block(x.device+' 号机 · '+x.name+'　#'+x.aid,
             '<time>'+time(x.created)+'</time> · '+esc(status[x.state]||x.state)+
             '<p>来信　'+esc(x.input)+'</p><p>手机已执行　'+esc(x.reply||'没有文字发送回执')+'</p>'+
             (x.reason?'<p class="wcwarn">'+esc(x.reason)+'</p>':'')+btn('revise','提炼表达规则','data-index="'+i+'"'))).join('')||block('尚无新接待',hint('不会从旧记录自动学习，也不会补发旧私信。')));
      }
      if(tab==='attention'){
        body.innerHTML=data.pending.map(x=>block(x.device+' 号机 · '+x.name+' · #'+x.item,
          '<time>'+time(x.since)+'</time> · '+esc(status[x.state]||x.state)+'<p>'+esc(x.reason)+'</p>'+
          (x.body?'<p>来信　'+esc(x.body)+'</p>':'')+(x.draft?'<p>建议　'+esc(x.draft)+'</p>':'')+
          (['draft','manual'].includes(x.state)?btn('closeItem','已核对，归档不补发','data-id="'+x.item+'"'):'')
        )).join('')||block('当前没有待处理的语音、表情或日常消息',hint('其他联系人与群发异常仍在原运行核对页。'));
      }
      if(tab==='modes'){
        body.innerHTML=block('单独设置已有会话',
          hint('默认走原招聘接待。建议先选“日常沟通 · 只拟稿”。已静默、转人工或拒绝的联系人不会因切换模式而恢复。')+
          '<div class="wcrow"><select id="wc36person" aria-label="联系人"><option value="">选择设备与联系人</option>'+data.people.map(p=>'<option value="'+p.id+'" '+(p.id===contact?'selected':'')+'>'+esc(p.device+' 号机 · '+p.name+(p.blocked?' · 受保护':''))+'</option>').join('')+'</select><select id="wc36mode" aria-label="接待方式">'+options(data.modes,'recruit')+'</select></div>'+
          hint('日常自动短句仅限已批准的招呼、致谢、收尾。其他来信只拟稿或提示人工。修改只影响未来来信。')+btn('saveMode','保存联系人模式','class="wcok"'));
        selectPerson();
      }
      if(tab==='styles'){
        const source=selected?data.turns.find(x=>x.aid===selected):null;
        body.innerHTML=(source?block('本轮 #'+selected,hint('来信　'+source.input)+hint('原回复　'+(source.reply||'无'))):'')+
        block('仅学习你明确批准的表达',hint('可分别设置处理方式和一条通用示例。选择按上下文决定可取消特定处理要求。不要写入姓名、电话、具体门店和承诺。清空后保存即可撤销。')+
        '<div class="wcrow"><select id="wc36tag" aria-label="适用场景">'+options(data.tags,source?.tag||'general')+'</select></div>'+
        '<select id="wc36choice" aria-label="这类话题如何处理"></select><textarea id="wc36sample"  aria-label="表达示例" placeholder="写下你认可的表达方式"></textarea><p id="wc36guide" class="wchint"></p>'+
        btn('saveStyle','确认并保存','class="wcok"'));
        selectStyle();
      }
      if(tab==='options'){
        body.innerHTML=block('接待状态',hint('招聘接待 '+(data.recruiting?'已开':'关闭')+' · 自然对话 '+(data.natural?'已开':'关闭')+' · 同会话最近 '+data.recent+' 小时。原平台总闸和手机控制方式仍然有效。'))+
        block('一轮最多两条',hint('第一条完成后至少等 4 秒再核对。对方已补话、结果不明、已经收尾或内容重复时取消补充。')+btn('toggle',data.options.supplement?'停用补充回复':'允许补充回复','data-key="supplement"'))+
        block('微信语音转文字',hint('需手机 1.6.9。只处理可核对的最新收到语音，不录音。未定位或转写不稳时转人工。'+(data.voice_capable?'曾收到新版语音事件。':'尚未收到新版语音事件。'))+btn('toggle',data.options.voice?'停用转写':'允许转写','data-key="voice"'))+
        block('使用范围',hint('本页没有发送按钮。日常模式不会主动索取资料或预约面试。开关只管理新任务，关闭后不会补发。'));
      }
      dlg.scrollTop=0;
    }
    function selectPerson(){
      contact=Number(el('#wc36person').value);
      el('#wc36mode').value=data.people.find(p=>p.id===contact)?.mode||'recruit';
    }
    function selectStyle(){
      const key=el('#wc36tag').value,daily=['greet','thanks','bye'].includes(key),field=el('#wc36sample');
      const choice=el('#wc36choice');
      choice.hidden=daily;
      choice.innerHTML=options(data.decisions,daily?'auto':data.guides[key]||'auto');
      field.maxLength=daily?30:96;field.value=data.styles[key]||'';
      el('#wc36guide').textContent=daily?'最多 30 字。有明确授权的日常联系人会直接使用此短句。':'最多 96 字。仅供招聘 AI 参考表达方式。';
    }
    const leave=()=>!changed||confirm('放弃未保存的修改？');
    dlg.oncancel=e=>{if(saving||!leave())e.preventDefault()};
    dlg.oninput=e=>{if(e.target.matches('textarea,#wc36mode,#wc36choice'))changed=true};
    dlg.onchange=e=>{
      if(e.target.id==='wc36person')selectPerson();
      if(e.target.id==='wc36tag')selectStyle();
    };
    dlg.onclick=async e=>{
      const b=e.target.closest('[data-op]');if(!b||saving)return;
      const {op,key,id,index}=b.dataset;
      if(['tab','exit','reload','revise'].includes(op)&&!leave())return;
      if(op==='exit'){dlg.close();return}
      if(op==='tab'||op==='revise'){selected=op==='revise'?data.turns[Number(index)].aid:0;tab=op==='revise'?'styles':key;info('');render();return}
      b.disabled=true;saving=true;
      try {
        if(op==='reload'){await load();return}
        let params;
        if(op==='saveMode'){
          const p=data.people.find(p=>p.id===contact);if(!p)throw Error('请先选择联系人');
          const mode=el('#wc36mode').value;
          if(!confirm('确认将 '+p.device+' 号机的 '+p.name+' 设置为“'+data.modes[mode]+'”？'+(mode==='approved'?'开闸后可能自动发出已批准短句。':'')))return;
          params={op:'mode',id:p.id,name:p.name,device:p.device,mode,approve:true};
        }else if(op==='saveStyle'){
          const text=el('#wc36sample').value.trim(),tag=el('#wc36tag').value;
          if(!confirm('确认保存“'+data.tags[tag]+'”的处理方式和示例？空白示例将清除原文。'))return;
          params={op:'style',tag,text,choice:el('#wc36choice').value,approve:true};
        }else if(op==='toggle')params={op:'switch',key,on:!data.options[key]};
        else if(op==='closeItem')params={op:'close',item:Number(id)};
        if(params){await post(endpoint,params);await load();info('已保存，未补发历史消息。')}
      }catch(ex){info(ex.message,true)}
      finally{b.disabled=false;saving=false}
    };
    try{await load()}catch(ex){info(ex.message,true)}
  };
})();