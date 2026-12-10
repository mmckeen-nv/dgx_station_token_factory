(() => {
  'use strict';
  function start() {
    const workOrders=document.body.dataset.analysisTables==='orders';
    const targets=workOrders ? Array.from(document.querySelectorAll('table'))
      : Array.from(document.querySelectorAll('table')).filter(t=>t.id!=='casetable' && /^(input set|gate)$/i.test(t.rows[0]?.cells[0]?.textContent.trim()));
    if (!targets.length || !window.simpleDatatables) return;
    const instances=[];
    for (const table of targets) {
      if (table.rows.length<2 || table.querySelector('button,input,select,a,td[onclick]')) continue;
      if (!table.tHead) {
        const row=table.rows[0];
        if (![...row.cells].every(c=>c.tagName==='TH')) continue;
        table.createTHead().append(row);
      }
      const dt=new simpleDatatables.DataTable(table,{
        searchable:true,sortable:true,perPage:15,perPageSelect:false,labels:{placeholder:'Filter rows',noRows:'No saved rows',noResults:'No matching rows'},
        layout:workOrders?{top:'',bottom:''}:{top:'{search}',bottom:'{info}{pager}'}
      });
      instances.push(dt);
    }
    if (!instances.length) return;
    document.body.classList.add('analysis-table-reader');
    if (workOrders) {
      const bar=document.createElement('div');bar.className='analysis-order-filter';
      const label=document.createElement('label');label.textContent='Find an order or event';
      const input=document.createElement('input');input.type='search';input.placeholder='Order ID, status, resource or event';label.append(input);bar.append(label);
      const heading=document.querySelector('h1,header');
      if(heading)heading.after(bar);else document.body.prepend(bar);
      input.addEventListener('input',()=>instances.forEach(t=>t.search(input.value)));
    }
    document.body.dataset.analysisTableCount=String(instances.length);
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>setTimeout(start,0),{once:true});else setTimeout(start,0);
})();
