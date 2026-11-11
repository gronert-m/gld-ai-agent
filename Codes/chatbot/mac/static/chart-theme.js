/* Shared report-style charts. Data stays separate from presentation and exports. */
(() => {
  const palette = Object.freeze({ink:'#002960', blue:'#007dd6', dark:'#003973', light:'#91b0ff', pale:'#c7e0fb',
    text:'#20262d', muted:'#626b75', grid:'#ebebeb', white:'#ffffff'});
  const colors = [palette.blue, palette.dark, palette.light, palette.pale];
  const lineColors = [palette.blue, palette.dark, '#0066cc', '#808080'];
  const family = 'Arial, "Helvetica Neue", sans-serif';
  function valid(spec) {
    return !!spec && ['bar','line'].includes(spec.type) && typeof spec.title === 'string' &&
      typeof spec.unit === 'string' && typeof spec.source === 'string' &&
      Array.isArray(spec.labels) && spec.labels.length > 0 && spec.labels.length <= 50 &&
      spec.labels.every(x => typeof x === 'string') && Array.isArray(spec.series) && spec.series.length > 0 && spec.series.length <= 4 &&
      spec.series.every(s => typeof s.name === 'string' && Array.isArray(s.values) && s.values.length === spec.labels.length &&
        s.values.every(v => v === null || typeof v === 'number' && Number.isFinite(v)));
  }
  function number(value, exact=false) {
    if (value === null) return 'Not available';
    if (value !== 0 && Math.abs(value) < .01) return value.toExponential(2);
    return new Intl.NumberFormat('en-US', exact ? {maximumSignificantDigits:12} :
      {notation:Math.abs(value)>=1000000?'compact':'standard', maximumFractionDigits:2}).format(value);
  }
  function valueLabel(value, unit, exact=false) {
    return number(value, exact) + (value !== null && /^(%|percent|percentage)$/i.test(unit.trim()) ? '%' : '');
  }
  function horizontal(spec, width) {
    return spec.type === 'bar' && (spec.labels.length > 8 || spec.labels.some(label=>label.length > 16) ||
      width < 480 && spec.labels.length * spec.series.length > 7);
  }
  function height(spec, width) {
    return horizontal(spec,width) ? Math.max(320, spec.labels.length*(22+spec.series.length*24)+90) : width < 480 ? 300 : 350;
  }
  function plotWidth(spec, availableWidth) {
    if (spec.type !== 'bar' || horizontal(spec,availableWidth)) return availableWidth;
    // Sparse categories should form a compact comparison, not stretch across the page.
    return Math.min(availableWidth, Math.max(320,64+spec.labels.length*(80+spec.series.length*48)));
  }
  function wrap(context, text, maxWidth) {
    const lines = []; let line = '';
    for (const character of String(text)) {
      if (character === '\n') { lines.push(line); line=''; continue; }
      if (line && context.measureText(line+character).width > maxWidth) {
        const space = line.lastIndexOf(' ');
        if (space > line.length/2) { lines.push(line.slice(0,space)); line=line.slice(space+1); }
        else { lines.push(line); line=''; }
      }
      line += character;
    }
    lines.push(line);
    return lines;
  }
  function categoryLines(text, limit) {
    const lines=[];let line='';
    for(let word of text.split(/\s+/)) {
      if(line && line.length+word.length+1>limit) {lines.push(line);line='';}
      while(word.length>limit) {lines.push(word.slice(0,limit));word=word.slice(limit);}
      line+=(line?' ':'')+word;
    }
    if(line)lines.push(line);
    return lines.length>3?[...lines.slice(0,2),lines[2].slice(0,-3)+'...']:lines;
  }
  const paper = {id:'reportPaper', beforeDraw(chart) {
    const ctx=chart.ctx; ctx.save(); ctx.fillStyle=palette.white; ctx.fillRect(0,0,chart.width,chart.height); ctx.restore();
  }};
  function labelsPlugin(spec, sideLabels) {
    return {id:'reportLabels', afterDatasetsDraw(chart) {
      const ctx=chart.ctx, area=chart.chartArea, horizontal=chart.options.indexAxis==='y', boxes=[];
      ctx.save(); ctx.font=`600 12px ${family}`; ctx.textBaseline='middle'; ctx.fillStyle=palette.text;
      function label(text,x,y,align='center') {
        const w=ctx.measureText(text).width, h=16;
        const left=align==='left'?x:align==='right'?x-w:x-w/2;
        const box={left,right:left+w,top:y-h/2,bottom:y+h/2};
        if (box.left<0 || box.right>chart.width || box.top<0 || box.bottom>chart.height ||
            boxes.some(b=>box.left<b.right+5 && box.right>b.left-5 && box.top<b.bottom+3 && box.bottom>b.top-3)) return false;
        ctx.textAlign=align; ctx.fillText(text,x,y); boxes.push(box); return true;
      }
      const ends=[];
      spec.series.forEach((series, datasetIndex)=>{
        if (!chart.isDatasetVisible(datasetIndex)) return;
        const points=chart.getDatasetMeta(datasetIndex).data;
        const last=series.values.findLastIndex(value=>value!==null);
        series.values.forEach((value,i)=>{
          if (value===null || !points[i] || points[i].skip) return;
          const point=points[i], text=valueLabel(value,spec.unit);
          if (spec.type==='line' && sideLabels && i===last) {
            ends.push({text:series.name+'  '+text, x:point.x, y:point.y, color:lineColors[datasetIndex]}); return;
          }
          if (spec.type==='line' && spec.labels.length>7 && i!==last && i!==0) return;
          if (horizontal) label(text,point.x+(value<0?-8:8),point.y,value<0?'right':'left');
          else if(spec.type==='line' && (i===0 || i===last))
            label(text,point.x+(i===0?6:-6),point.y+(value<0?14:-14),i===0?'left':'right');
          else label(text,point.x,point.y+(value<0?14:-14));
        });
      });
      ends.sort((a,b)=>a.y-b.y);
      ends.forEach((end,i)=>{end.labelY=Math.max(end.y,area.top+9,i?ends[i-1].labelY+22:0);});
      if (ends.length && ends.at(-1).labelY>area.bottom-9) {
        ends.at(-1).labelY=area.bottom-9;
        for(let i=ends.length-2;i>=0;i--) ends[i].labelY=Math.min(ends[i].labelY,ends[i+1].labelY-22);
      }
      ends.forEach(end=>{
        ctx.strokeStyle=end.color; ctx.lineWidth=1; ctx.beginPath(); ctx.moveTo(end.x+5,end.y);
        ctx.lineTo(area.right+10,end.labelY); ctx.lineTo(area.right+17,end.labelY); ctx.stroke();
        label(end.text,area.right+22,end.labelY,'left');
      });
      ctx.restore();
    }};
  }
  function config(spec, width) {
    const isHorizontal=horizontal(spec,width), hasValues=spec.series.some(s=>s.values.some(v=>v!==null));
    const sideLabels=spec.type==='line' && width>=600 && spec.series.every(s=>s.values.at(-1)!==null &&
      s.name.length+valueLabel(s.values.at(-1),spec.unit).length<=25);
    const tickCount=Math.min(spec.labels.length,Math.max(2,Math.floor((width-(sideLabels?220:12)-65)/70)));
    const visibleTicks=new Set(Array.from({length:tickCount},(_,i)=>Math.round(i*(spec.labels.length-1)/(tickCount-1 || 1))));
    const category={grid:{display:false},border:{display:false},ticks:{color:palette.muted,font:{family,size:12},
      maxRotation:0,autoSkip:false,padding:10,callback(value) {
        if(!isHorizontal && !visibleTicks.has(value)) return '';
        const text=this.getLabelForValue(value), limit=isHorizontal?Math.max(14,Math.floor(width/19)):Math.max(8,Math.floor(width/(spec.labels.length*7)));
        if(text.length<=limit) return text;
        return categoryLines(text,limit);
      }}};
    const measure={beginAtZero:true,grace:'16%',border:{display:false},grid:{color:palette.grid,drawTicks:false},
      ticks:{color:palette.muted,font:{family,size:12},maxTicksLimit:5,padding:10,callback:value=>number(value)}};
    category.display=hasValues;measure.display=hasValues;
    const empty={id:'reportEmpty',afterDraw(chart) {if(hasValues)return;const ctx=chart.ctx;ctx.save();ctx.fillStyle=palette.muted;
      ctx.font=`14px ${family}`;ctx.textAlign='center';ctx.fillText('No numeric values available',chart.width/2,chart.height/2);ctx.restore();}};
    return {type:spec.type, plugins:[paper,labelsPlugin(spec,sideLabels),empty], data:{labels:spec.labels.slice(),
      datasets:spec.series.map((series,i)=>({label:series.name,data:series.values.slice(),
        backgroundColor:spec.type==='line'?lineColors[i]:colors[i],borderColor:spec.type==='line'?lineColors[i]:colors[i],borderWidth:spec.type==='bar'?0:2.5,
        borderRadius:0,maxBarThickness:isHorizontal?42:120,categoryPercentage:.84,barPercentage:.94,
        pointRadius:spec.labels.length>14?0:3.5,pointHoverRadius:5,pointStyle:['circle','rect','triangle','rectRot'][i],
        borderDash:spec.type==='line'?[[],[7,3],[2,3],[9,3,2,3]][i]:[], tension:0,spanGaps:false}))},
      options:{responsive:true,maintainAspectRatio:false,animation:false,indexAxis:isHorizontal?'y':'x',
        color:palette.text,font:{family,size:12},layout:{padding:{top:24,bottom:10,left:isHorizontal && width>=480?24:4,right:sideLabels?220:isHorizontal?(width<480?44:65):12}},
        interaction:{mode:'index',intersect:false},
        plugins:{legend:{display:spec.series.length>1 && !sideLabels,position:'top',align:'start',
          labels:{color:palette.text,font:{family,size:12},boxWidth:14,boxHeight:10,padding:16,usePointStyle:spec.type==='line'}},
          tooltip:{backgroundColor:palette.ink,titleFont:{family,size:12},bodyFont:{family,size:12},padding:12,
            callbacks:{label:item=>item.dataset.label+': '+valueLabel(item.raw,spec.unit,true)}}},
        scales:isHorizontal?{x:measure,y:category}:{x:category,y:measure}}};
  }
  function missingNote(spec) {
    return spec.series.some(series=>series.values.some(value=>value===null)) ?
      'Missing values are not plotted; they are not zero.' : '';
  }
  function exportCanvas(spec) {
    const margin=48, plotWidthPx=plotWidth(spec,1104), width=plotWidthPx+2*margin,
      plotHeight=height(spec,plotWidthPx), measuring=document.createElement('canvas');
    const probe=measuring.getContext('2d');
    probe.font=`bold 30px ${family}`; const title=wrap(probe,spec.title,width-2*margin);
    probe.font=`18px ${family}`; const unit=wrap(probe,spec.unit,width-2*margin);
    const note=wrap(probe,[spec.note,missingNote(spec)].filter(Boolean).join(' '),width-2*margin);
    const source=wrap(probe,'Source: '+spec.source,width-2*margin);
    const subtitle=spec.subtitle?wrap(probe,spec.subtitle,width-2*margin):[];
    const plotTop=margin+title.length*38+20+(unit.length+subtitle.length)*25;
    const total=plotTop+plotHeight+30+note.length*24+source.length*24+margin;
    const output=document.createElement('canvas'); output.width=width*2; output.height=total*2;
    const ctx=output.getContext('2d'); ctx.scale(2,2); ctx.fillStyle=palette.white; ctx.fillRect(0,0,width,total);
    ctx.textBaseline='top'; ctx.fillStyle=palette.ink; ctx.font=`bold 30px ${family}`;
    let y=margin; title.forEach(line=>{ctx.fillText(line,margin,y);y+=38;});
    y+=16; ctx.fillStyle=palette.muted;ctx.font=`18px ${family}`;
    [...subtitle,...unit].forEach(line=>{ctx.fillText(line,margin,y);y+=25;});
    const plot=document.createElement('canvas'); plot.width=width-2*margin;plot.height=plotHeight;
    const settings=config(spec,width-2*margin);settings.options.responsive=false;settings.options.devicePixelRatio=2;
    const rendered=new Chart(plot,settings);
    try { ctx.drawImage(plot,margin,plotTop,width-2*margin,plotHeight); } finally { rendered.destroy(); }
    y=plotTop+plotHeight+20;ctx.strokeStyle=palette.grid;ctx.beginPath();ctx.moveTo(margin,y);ctx.lineTo(width-margin,y);ctx.stroke();y+=16;
    ctx.fillStyle=palette.muted;ctx.font=`18px ${family}`;
    [...note,...source].forEach(line=>{ctx.fillText(line,margin,y);y+=24;});
    return output;
  }
  window.FolderChart={palette,valid,number,valueLabel,horizontal,height,plotWidth,wrap,categoryLines,config,missingNote,exportCanvas};
})();
