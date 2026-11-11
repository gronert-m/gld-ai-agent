/* Render model text as restricted Markdown; chart specifications contain data, never code. */
(() => {
  const markdown = window.markdownit({html:false, linkify:false, breaks:false, typographer:false});
  markdown.disable('image');
  const charts = new Set();
  const observers = new Set();
  function node(tag, text, cls) {
    const result = document.createElement(tag);
    if (text !== undefined) result.textContent = text;
    if (cls) result.className = cls;
    return result;
  }
  function reply(text) {
    const result = node('div', undefined, 'text markdown');
    result.innerHTML = DOMPurify.sanitize(markdown.render(String(text).slice(0, 150000)), {
      ALLOWED_TAGS:['p','br','strong','em','s','del','code','pre','a','ul','ol','li','blockquote',
                    'h1','h2','h3','h4','h5','h6','hr','table','thead','tbody','tr','th','td'],
      ALLOWED_ATTR:['href','title','start'], ALLOW_DATA_ATTR:false, ALLOW_ARIA_ATTR:false
    });
    result.querySelectorAll('a').forEach(link => {
      try {
        const url = new URL(link.getAttribute('href'));
        if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) throw new Error();
        link.target = '_blank'; link.rel = 'noopener noreferrer';
      } catch { link.replaceWith(node('span', link.textContent)); }
    });
    result.querySelectorAll('table').forEach(table => {
      const scroll = node('div', undefined, 'table-scroll'); scroll.tabIndex = 0;
      scroll.setAttribute('role','region'); scroll.setAttribute('aria-label','Response table');
      table.replaceWith(scroll); scroll.append(table);
    });
    return result;
  }
  function chart(spec) {
    const theme=window.FolderChart;
    if (!theme?.valid(spec)) return null;
    const figure = node('figure', undefined, 'chat-chart');
    const caption = node('figcaption'), title = node('strong', spec.title), download = node('button');
    download.className = 'icon'; download.title = 'Download chart image'; download.setAttribute('aria-label', download.title);
    const icon = node('i'); icon.setAttribute('data-lucide', 'download'); download.append(icon);
    caption.append(title, download);
    const frame = node('div', undefined, 'chart-canvas'), canvas = node('canvas');
    canvas.setAttribute('role','img'); canvas.setAttribute('aria-label', `${spec.title}. Units: ${spec.unit}. Data table follows.`);
    frame.append(canvas);
    const data = node('details', undefined, 'chart-data'); data.append(node('summary', 'Data'));
    const scroll = node('div', undefined, 'table-scroll'), table = node('table'), head = node('thead'), row = node('tr');
    row.append(node('th','Category'));
    spec.series.forEach(s => row.append(node('th', s.name + (spec.unit ? ` (${spec.unit})` : ''))));
    head.append(row); table.append(head);
    const body = node('tbody');
    spec.labels.forEach((label, i) => { const tr = node('tr'); tr.append(node('th',label)); spec.series.forEach(s=>tr.append(node('td',s.values[i] ?? 'Not available'))); body.append(tr); });
    table.append(body); scroll.append(table); data.append(scroll);
    figure.append(caption);
    if(spec.subtitle) figure.append(node('p',spec.subtitle,'chart-subtitle'));
    figure.append(node('p',spec.unit,'chart-unit'),frame);
    const note=[spec.note,theme.missingNote(spec)].filter(Boolean).join(' ');
    if(note) figure.append(node('p',note,'chart-note'));
    figure.append(node('p', 'Source: ' + spec.source, 'chart-source'), data);
    download.onclick = () => {
      try { const a=node('a');a.href=theme.exportCanvas(spec).toDataURL('image/png');
        a.download=String(spec.title).replace(/[^a-z0-9_-]+/gi,'-').slice(0,60)+'.png';a.click();
      } catch { download.title='Chart image could not be created. Try again.'; }
    };
    requestAnimationFrame(() => {
      if (!figure.isConnected) return;
      let rendered, lastWidth=0;
      function resize() {
        const width=theme.plotWidth(spec,Math.round(figure.getBoundingClientRect().width));
        if(!width || width===lastWidth) return;
        lastWidth=width;
        if(rendered) {rendered.destroy();charts.delete(rendered);}
        frame.style.width=width+'px';frame.style.height=theme.height(spec,width)+'px';
        rendered=new Chart(canvas,theme.config(spec,width));charts.add(rendered);
      }
      resize();
      const observer=new ResizeObserver(resize);observer.observe(figure);observers.add(observer);
    });
    return figure;
  }
  function clearCharts() { observers.forEach(observer=>observer.disconnect());observers.clear();charts.forEach(chart=>chart.destroy());charts.clear(); }
  window.FolderChatView = {reply, chart, clearCharts};
})();
