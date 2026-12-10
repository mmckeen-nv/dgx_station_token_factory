// Schematic equipment visuals. Layout, inventory and cycle timing come from worker state.
function rollerBed(x,y,w=56){
  box(x-w/2,y,w,8,3,'#9ca8a5','#627572','#374f51');
  for(let i=-w/2+3;i<w/2;i+=5)stroke([[x+i,y-2],[x+i+7,y-9]],'#d6dcd2',1.4);
}
function cabinet(x,y){box(x,y,9,5,18,'#b3c3c0','#76908e','#3b6063');rect(x+2,y-14,5,4,'#193c48');rect(x+3,y-7,2,2,'#a5d96b')}
function fence(x,y,w){for(let i=0;i<=w;i+=8)stroke([[x+i,y],[x+i,y-12]],'#697e7b',1);stroke([[x,y-12],[x+w,y-12]],'#a1b2a5',1)}
function carBody(x,y,color,progress=1){
  box(x-16,y,32,8,5,'#d1d9d4',color,'#34535d');
  poly([[x-10,y-5],[x-6,y-14],[x+7,y-14],[x+13,y-5]],'#496776');
  poly([[x-6,y-14],[x+1,y-20],[x+14,y-20],[x+7,y-14]],'#c3d2d7');
  stroke([[x-15,y-4],[x+15,y-4]],'#e3e7da',1);
  if(progress>.6)for(const dx of [-11,11]){ctx.fillStyle='#273e45';ctx.beginPath();ctx.ellipse(x+dx,y+1,4,5,0,0,Math.PI*2);ctx.fill();rect(x+dx-1,y-1,2,3,'#9fbbb9')}
}
function humanAt(x,y){rect(x-2,y-8,5,7,'#ceaa5b');ctx.fillStyle='#c9a987';ctx.beginPath();ctx.arc(x,y-11,2.8,0,Math.PI*2);ctx.fill();stroke([[x-1,y-1],[x-2,y+4]],'#3e5358',1.7);stroke([[x+2,y-1],[x+3,y+4]],'#3e5358',1.7)}
function hazardStrip(x,y,w){rect(x,y,w,3,'#dcb457');for(let i=0;i<w;i+=6)poly([[x+i,y],[x+i+3,y],[x+i+6,y+3],[x+i+3,y+3]],'#435252')}
function louvers(x,y,w,h){rect(x,y,w,h,'#476168');for(let i=2;i<h;i+=3)rect(x+1,y+i,w-2,1,'#92b2b0')}
function beacon(x,y,active){rect(x,y,2,10,'#637c7e');rect(x-1,y-5,4,3,active?'#a8e17d':'#607873');rect(x-1,y-1,4,3,'#c5a966')}
function moduleTray(x,y,rows=3,cols=5){box(x,y,cols*4+3,rows*3+2,3,'#506c79','#355562','#263e4c');for(let row=0;row<rows;row++)for(let col=0;col<cols;col++)box(x+2+col*4+row*2,y-3-row*3,3,2,4,'#b8d4d6','#689caa','#3c697c')}
function detailedPaint(x,y,active,progress){
  // Cutaway spray booth and separate curing enclosure; original equipment art.
  box(x-39,y+2,78,20,4,'#96acac','#617c7e','#3c5968');hazardStrip(x-37,y+2,74);
  box(x-36,y-4,69,6,39,'#d8e4dc','#799b9c','#426776');
  for(let i=0;i<6;i++){rect(x-33+i*11,y-39,9,24,'#345966');rect(x-32+i*11,y-38,2,22,'#8cb8b9');}
  rollerBed(x-4,y-3,63);
  for(const xx of [-33,30])box(x+xx,y-1,4,15,36,'#d9e3d7','#b0c6bd','#6f999e');
  box(x-38,y-37,78,19,5,'#e5eadc','#9cb7b1','#5e858d');
  for(const xx of [-29,-10,9]){box(x+xx,y-43,13,10,5,'#d6e3da','#a1b5ae','#698d90');louvers(x+xx+1,y-47,10,4);}
  // Exhaust duct, service ladder and filtered air cabinet.
  box(x+27,y-44,7,8,14,'#bcd0ca','#829d99','#4e747c');box(x+26,y-58,16,6,4,'#cbdad1','#8ba8a4','#577d87');
  carBody(x-5,y-8,active&&progress>.45?'#558fbb':'#aabcc1',.4);
  for(const xx of [-23,-8,7,22]){rect(x+xx,y-35,3,11,'#708f94');rect(x+xx-1,y-25,5,3,'#d9d5a8');}
  if(active&&progress>.12&&progress<.72){for(let i=0;i<24;i++){const k=(i*7+Math.floor(progress*180))%24;rect(x-24+(i*11)%46,y-23+k*.55,1,2,i%3?'#a5dee699':'#d9eff077');}}
  box(x+45,y,19,15,29,'#d4c9ae','#aa9775','#6e755f');louvers(x+47,y-25,14,19);
  if(active&&progress>.72){rect(x+48,y-22,12,14,'#df9a5577');for(let i=0;i<3;i++)rect(x+49+i*4,y-21,2,12,'#f0bb68');}
  cabinet(x-50,y+1);beacon(x-45,y-23,active);
}
function detailedBattery(x,y,active,progress){
  box(x-35,y,69,18,6,'#aec7c7','#5f8c98','#345d72');hazardStrip(x-32,y,64);
  box(x-34,y-8,66,4,27,'#b9dcde','#799fa8','#426a80');
  for(let i=0;i<4;i++){rect(x-29+i*16,y-30,12,15,'#345a6c');rect(x-28+i*16,y-29,2,13,'#a5d5d6');}
  moduleTray(x-28,y-9,2,4);moduleTray(x+1,y-9,3,5);
  for(const xx of [-32,30])box(x+xx,y,3,7,32,'#d3e2d9','#8db1b7','#4d7b8e');
  box(x-34,y-33,69,6,5,'#c8dbd6','#77a5b0','#3d7186');
  const travel=active?Math.sin(progress*Math.PI)*35:0;
  box(x-21+travel,y-26,10,7,6,'#c4b16d','#b18e45','#6c663e');rect(x-17+travel,y-22,3,active?5+Math.sin(progress*Math.PI)*5:5,'#a7cbce');
  cabinet(x+43,y);louvers(x+44,y-9,7,6);rack(x-49,y,'cells');
  // Status lights indicate the current assembly cycle, not electrical test results.
  for(let i=0;i<5;i++)rect(x-27+i*12,y-4,5,2,active&&progress>(i/5)?'#a4dc8d':'#385d68');
}
function detailedBatteryTest(x,y,active,progress){
  box(x-30,y+2,61,17,5,'#a8c4c4','#608a96','#355d74');hazardStrip(x-28,y+2,56);
  moduleTray(x-16,y-6,3,6);
  for(const dx of [-28,29])box(x+dx,y-3,3,8,29,'#c9ddd5','#83a9ad','#476f84');
  box(x-29,y-31,62,7,4,'#d4e3d8','#89aeb0','#527e91');
  const drop=active?Math.sin(progress*Math.PI)*8:0;
  for(const dx of [-10,12]){rect(x+dx,y-27,2,7+drop,'#d7b868');rect(x+dx-1,y-20+drop,4,3,'#819e9e');}
  box(x+42,y,17,10,31,'#bbd0cb','#6e9b9e','#365f75');rect(x+44,y-27,12,11,'#173a4b');
  if(active)for(let i=0;i<9;i++)rect(x+45+i,y-22-Math.round(2*Math.sin(i+progress*8)),1,1,'#a6dfb2');
  louvers(x+44,y-12,12,8);stroke([[x+42,y-7],[x+26,y-7],[x+26,y-13]],'#c5aa62',2);
  beacon(x-33,y-24,active);
}
function machine(n,x,y,active){
  const job=processing.find(j=>j.node===n.id&&j.t<=t&&t<j.end_t);
  const setup=job&&t<job.setupUntil;
  const progress=job?Math.max(0,Math.min(1,(t-(job.setupUntil||job.t))/Math.max(1,job.end_t-(job.setupUntil||job.t)))):0;
  const shop=n.shop||'',id=(n.id+' '+n.name).toLowerCase();
  ctx.save();ctx.translate(x,y);
  // Glyph dimensions are fitted to their actual footprint, not used as collision geometry.
  const tile=live.floor.tiles.find(k=>k.id===n.id);
  const w=tile?.w||8,h=tile?.h||6,fit=Math.max(.2,Math.min(1.8,(w+h)*live.floor.tile_m*worldScale/110));ctx.scale(fit,fit);x=0;y=0;
  poly([[-34,5],[26,5],[38,-7],[-22,-7]],'#516a6133');
  rollerBed(x,y);
  if(shop==='blanking'){
    coil(x-38,y-3,'#829f9f');box(x-44,y+2,17,8,4,'#c2b88d','#8c895f','#55615b');
    rollerBed(x-9,y-1,45);box(x-15,y-4,34,13,8,'#a8c4c0','#658c90','#345d70');
    for(const dx of [-13,17])box(x+dx,y-3,4,8,26,'#c4d3bf','#8ba09b','#577c83');
    box(x-15,y-29,38,8,5,'#c7d6c5','#879f99','#4b707c');
    box(x-9,y-20+(active&&!setup?Math.sin(progress*Math.PI)*12:0),24,5,4,'#dbe4db','#9bb4b5','#5d7a8c');
    for(let i=0;i<5;i++)box(x+30,y-i*2,17,9,1,'#bacfd0','#75999e','#416773');
    hazardStrip(x-14,y-2,34);cabinet(x-27,y+11);louvers(x-25,y+1,7,6);
  }else if((shop==='stamping'||/press|stamp/.test(id))&&!/card|mold|mould|hemm|door_assembly/.test(id)){
    coil(x-31,y-2,metal);
    box(x-23,y-2,42,10,7,'#a5b5b0','#647d7d','#3b555c');
    for(const dx of [-20,15])box(x+dx,y-4,5,7,38,'#e5c17a','#bc9450','#765b36');
    box(x-24,y-39,48,11,8,'#e7c580','#af8544','#765c3a');
    const drop=active&&!setup?17*Math.sin(Math.PI*progress):0;
    for(const dx of [-10,10])rect(x+dx,y-38,3,7+drop,'#d6e1db');
    box(x-15,y-26+drop,29,8,5,'#d4e0da','#91a7aa','#546e78');
    box(x-13,y-6,25,7,3,'#d3d8c7','#8fa69e','#54747b');
    for(let k=0;k<3;k++)box(x+28,y-2-k*4,15,8,3,'#a6b7b9','#647f87','#405e69');
    cabinet(x-38,y+5);hazardStrip(x-22,y-1,42);
    for(const dx of [-20,15]){rect(x+dx+1,y-32,2,22,'#e8cf8b');for(let i=0;i<3;i++)rect(x+dx,y-10-i*7,5,1,'#897447');}
    box(x+28,y-18,14,8,15,'#a7bdb7','#708e8b','#3c626c');louvers(x+30,y-30,10,9);
    stroke([[x+32,y-32],[x+32,y-46],[x+20,y-46]],'#6b8589',2);beacon(x-29,y-36,active);
  }else if(/door.*card|uphol|mold|mould/.test(id)){
    box(x-23,y,40,12,14,'#c2c9b6','#8c9e84','#4b6966');
    const offset=active?Math.sin(Math.PI*progress)*7:0;
    box(x-18-offset,y-12,15,10,14,'#dae0d3','#6c8888','#365961');
    box(x+1+offset,y-12,15,10,14,'#dae0d3','#6c8888','#365961');
    box(x+22,y-2,13,8,9,'#b6a88b','#8a795e','#56625b');humanAt(x-26,y+8);
    cabinet(x+36,y+1);
    // Injection unit, resin hopper, cooling pipes and guarded mold bed.
    box(x-42,y-6,22,7,7,'#b6ceca','#75999b','#3f697c');
    poly([[x-40,y-27],[x-23,y-27],[x-27,y-15],[x-36,y-15]],'#bdcbb9');rect(x-34,y-15,5,8,'#7e9b91');
    for(let k=0;k<4;k++)rect(x-40+k*5,y-11,2,5,'#d0b266');
    stroke([[x+20,y-6],[x+27,y-6],[x+27,y-19],[x+35,y-19]],'#65a4b4',2);hazardStrip(x-22,y+2,40);
    if(active&&!setup)rect(x-38+Math.floor(progress*13),y-5,4,2,'#e1c478');
  }else if(/door|hemm|closure/.test(id)){
    box(x-22,y-3,39,12,9,'#aec5c2','#6c908f','#3c656f');
    drawLoad(x-9,y-12,'door_outer');drawLoad(x+9,y-13,/trim|card/.test(id)?'door_card':'door_inner');
    for(const dx of [-19,16])box(x+dx,y-10,3,3,active?7+progress*5:7,'#dfc26e','#ae8d45','#715d39');
    rack(x+34,y-2,'panel');humanAt(x-26,y+6);
    box(x-36,y-7,12,6,16,'#a9c5bd','#72978d','#426b6b');louvers(x-34,y-20,8,8);
    for(let k=0;k<4;k++)box(x-18+k*10,y+1,3,3,active?4+Math.sin(progress*Math.PI)*3:4,'#d8bd6a','#a68c4d','#6a633e');
    hazardStrip(x-22,y+4,40);stroke([[x-19,y-26],[x+19,y-26]],'#829f9a',2);
    for(const xx of [-19,19])rect(x+xx,y-26,2,17,'#779594');
  }else if(shop==='body_weld'){
    carBody(x,y-3,'#99acb3',.4);
    for(const dx of [-23,21]){box(x+dx,y-1,4,5,16,'#c5b478','#968755','#60603d');stroke([[x+dx,y-17],[x+dx,y-23],[x+dx/2,y-23]],'#708b91',2)}
    fence(x-28,y-9,57);cabinet(x+35,y+1);hazardStrip(x-25,y+5,53);
    for(const dx of [-19,-6,8,20]){box(x+dx,y+1,3,4,8,'#b6c2b2','#6b8c88','#3b646a');rect(x+dx,y-10,3,3,'#d8bc6e');}
    box(x+32,y-22,13,8,14,'#99b8b3','#608d90','#3d6477');louvers(x+34,y-33,9,7);
    if(active&&!setup&&progress>.3&&progress<.8){const sx=x-12+24*progress;stroke([[sx-3,y-10],[sx+3,y-16]],'#ffe7a0',1);stroke([[sx-2,y-16],[sx+3,y-10]],'#fff6ce',1)}
  }else if(shop==='paint'){
    detailedPaint(x,y,active&&!setup,progress);
  }else if((shop==='battery_test'||shop==='battery_inspection')){
    detailedBatteryTest(x,y,active&&!setup,progress);
  }else if(/battery|cell_module|pack_assembly/.test(id)){
    detailedBattery(x,y,active&&!setup,progress);
  }else if(shop==='chassis'){
    box(x-25,y-5,47,12,4,'#a8b7b1','#5d7c7d','#345662');
    for(const dx of [-18,17])for(const dy of [-8,3]){ctx.fillStyle='#263d46';ctx.beginPath();ctx.ellipse(x+dx,y+dy,4,5,0,0,Math.PI*2);ctx.fill()}
    box(x-13,y-10,25,8,4,'#80a9b8','#547f93','#305566');
    moduleTray(x-12,y-11,2,5);
    for(const dx of [-25,22])box(x+dx,y+2,4,6,9,'#c4b16b','#98854a','#5b6248');
    box(x-37,y-4,11,7,14,'#afc7c6','#6896a3','#385e76');
    stroke([[x-31,y-18],[x-31,y-25],[x-4,y-25],[x-4,y-19]],'#d2b866',2);
    if(active&&!setup)rect(x-6,y-19+Math.sin(progress*Math.PI)*4,4,3,'#c2ded9');
    hazardStrip(x-24,y+5,47);
    for(let k=0;k<5;k++)rect(x-10+k*4,y-14,1,3,'#b9d6d3');humanAt(x-28,y+10);cabinet(x+33,y);
  }else if(shop==='marriage'){
    const lift=active?12*(1-progress):12;
    box(x-22,y,42,10,3,'#7f9e9e','#4d747c','#294f5f');
    for(const dx of [-24,23])box(x+dx,y,4,5,30,'#d2b16a','#ad8741','#6d5936');
    carBody(x,y-5-lift,'#7098ab',.4);cabinet(x+35,y);
  }else if(shop==='test'){
    for(const dx of [-13,13])box(x+dx-6,y+1,12,9,2,'#a5bfbe','#688b91','#3e616f');
    carBody(x,y-3,'#618fa5');
    box(x+29,y,12,6,23,'#becdca','#779b9f','#385e6d');rect(x+31,y-20,8,8,'#183846');
    if(active){stroke([[x+32,y-16],[x+34,y-13],[x+36,y-18],[x+38,y-14]],'#a6de8b',1)}
    for(const dx of [-25,23])box(x+dx,y-2,3,7,35,'#b8cfcb','#7b9c9b','#466c7c');
    box(x-25,y-37,52,7,4,'#cbdcd2','#87aaa9','#517f8d');
    for(let i=0;i<7;i++)rect(x-21+i*7,y-34,3,2,active&&Math.floor(progress*14)%7===i?'#c8ecb3':'#4d717c');
    stroke([[x+29,y-7],[x+18,y-7]],'#496774',1);humanAt(x-29,y+6);
  }else if(shop==='trim'||shop==='final_assembly'){
    carBody(x,y-4,'#6d9cac');
    rack(x+34,y-2,'components');
    box(x-38,y-3,14,8,10,'#c6c7ae','#889c85','#476c6c');humanAt(x-21,y+8);humanAt(x+21,y+8);
    stroke([[x-24,y-29],[x+25,y-29]],'#8eaaa9',2);
    for(const dx of [-18,17]){stroke([[x+dx,y-29],[x+dx,y-17]],'#527781',1);box(x+dx-2,y-16,4,3,5,'#d1b963','#aa8745','#69613e');}
    for(let k=0;k<3;k++)box(x-37+k*5,y-15,4,3,3,'#b5d3cb','#719e9e','#426a7b');
    if(active&&!setup){const ix=Math.floor(progress*3);rect(x-37+ix*5,y-19,4,2,'#bceca2');}hazardStrip(x-22,y+7,44);
  }else if(n.kind==='dock'||shop==='receiving'||shop==='shipping'){
    box(x-27,y-6,48,14,24,'#d3d9c9','#96aaa0','#567c7e');
    for(let k=0;k<3;k++){rect(x-23+k*15,y-27,12,20,'#3a5d62');for(let j=0;j<5;j++)rect(x-22+k*15,y-25+j*3,10,1,'#6c8989')}
    for(let k=0;k<3;k++){box(x-20+k*15,y+2,12,8,3,'#bfa775','#9a8155','#6c674c');box(x-18+k*15,y-1,8,5,6,'#d6c8a7','#ac9b77','#7e7b61')}
    cabinet(x+30,y);
  }else if(n.kind==='storage'){rack(x-14,y-2,id);rack(x+18,y-2,id)}
  else{unit(x,y,active,active?progress*Math.PI*2:0);cabinet(x+23,y)}
  rect(x+32,y-16,2,14,'#536d6b');rect(x+31,y-20,4,4,setup?'#eac06e':active?'#b0dd7b':'#7a9291');
  // Progress bar derives from the current operation; no simulated activity when idle.
  if(job){rect(x-22,y+12,44,3,'#6f8985');rect(x-22,y+12,44*progress,3,setup?'#e9bd72':'#8fc9b1')}
  ctx.restore();
}
