// The same chart space is used for prop layout, pointer planning and drawing.
export const round=(x,k=4)=>+x.toFixed(k);
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
function check(v,m){if(!v)throw Error(m)}
export function chartOf(input){
  const {type='bar',title,unit='',data,aliases=[]}=input;
  check(['bar','line'].includes(type),'数据表类型请填 bar 或 line');
  check(typeof title==='string'&&title.trim()&&typeof unit==='string','图表请提供标题和单位');
  check(Array.isArray(data)&&data.length>0&&data.length<=80,'一张图需要 1 至 80 个数据点');
  const marks=data.map((row,i)=>{
    const {label,value,aliases=[]}=Array.isArray(row)?{label:row[0],value:row[1]}:row;
    check(typeof label==='string'&&label.trim()&&String(value??'').trim()&&Number.isFinite(+value),'检查第 '+(i+1)+' 个标签和数值');
    check(Array.isArray(aliases)&&aliases.every(v=>typeof v==='string'),'别名应为文字数组');
    return {label:label.trim(),value:+value,aliases,score:1}
  });
  check(Array.isArray(aliases)&&aliases.every(v=>typeof v==='string'),'标题别名应为文字数组');
  const low=Math.min(0,...marks.map(o=>o.value)),high=Math.max(0,...marks.map(o=>o.value));
  const y=v=>round(.802-(v-low)/((high-low)||1)*.457);
  for(const [i,m] of marks.entries()){
    m.u=marks.length===1?.5:round(.119+.762*i/(marks.length-1));m.v=y(m.value)
  }
  return {type,title:title.trim(),aliases,unit,marks,axis:y(0),ratio:1000/780}
}
function readCSV(source){
  const table=[];let row=[],cell='',quoted=false;
  const sep=source.split('\n',1)[0].includes('\t')?'\t':',';
  for(let i=0;i<=source.length;i++){
    const c=source[i]??'\n';
    if(c==='"'){
      if(quoted&&source[i+1]==='"'){cell+='"';i++}else quoted=!quoted
    }else if(!quoted&&(c===sep||c==='\n')){
      row.push(cell.trim());cell='';
      if(c==='\n'){if(row.some(Boolean))table.push(row);row=[]}
    }else if(c!=='\r')cell+=c
  }
  check(!quoted&&table.length>1&&table[0].length>=2,'CSV 首行为列名，其后为标签和数据');
  const [header,...rows]=table;
  check(rows.every(row=>row.length===header.length),'CSV 每行列数需要相同');
  return header.slice(1).map((name,j)=>{
    const match=name.match(/^(.+?)[（(]([^）)]+)[）)]$/);
    const pc=rows.every(row=>row[j+1].endsWith('%'));
    const data=rows.map(r=>[r[0],r[j+1].replace(/,/g,'').replace(pc?/%$/:/$^/,'')]);
    return chartOf({type:'bar',title:match?.[1]||name,unit:match?.[2]||(pc?'%':''),data})
  })
}
export function readCharts(source,filename){
  const text=source.replace(/^\uFEFF/,'').trim();
  if(/\.(csv|tsv)$/i.test(filename))return readCSV(text);
  let value;
  try{value=JSON.parse(text)}catch{throw Error('图表 JSON 格式有误 '+filename)}
  return (Array.isArray(value)?value:value.charts??[value]).map(chartOf)
}
export function chartBox(page,side,aspect=16/9){
  const portrait=aspect<1.28;
  const w=Math.min(portrait?.88:.478,(portrait?.427:.84)*page.ratio/aspect);
  const h=w*aspect/page.ratio;
  const center=portrait?.5:side==='left'?.696:.304;
  return {x:center-w*.5,y:(portrait?.242:.477)-h*.5,w,h}
}
export function screenPoint(page,side,mark,aspect=16/9){
  const r=chartBox(page,side,aspect);
  return {x:round(r.x+mark.u*r.w,6),y:round(r.y+mark.v*r.h,6)}
}
const ink='#322740',violet='#7352aa',purple='#9171cb',gold='#d28320';
function text(c,t,x,y,size,color=ink,align='center',bold=true,max=1000){
  c.textAlign=align;c.textBaseline='middle';
  c.font=(bold?'700 ':'400 ')+size+'px "Microsoft YaHei UI","Microsoft YaHei",sans-serif';
  c.fillStyle=color;c.fillText(t,x,y,max)
}
function path(c,points,color,width){
  c.beginPath();for(const p of points)c.lineTo(...p);
  c.lineWidth=width;c.lineJoin=c.lineCap='round';c.strokeStyle=color;c.stroke()
}
function diamond(c,x,y,r,color){
  c.fillStyle=color;c.beginPath();
  for(let i=0;i<8;i++){
    const a=Math.PI*i/4,d=i%2?.3*r:r;
    c.lineTo(x+.8*d*Math.cos(a),y+d*Math.sin(a))
  }
  c.fill()
}
function circle(c,x,y,r,color){c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fill()}
export function drawPlot(c,page,active=-1){
  const {marks,title,unit,axis,type}=page,N=marks.length,bottom=axis*780;
  const width=Math.min(88,592/N),step=Math.min(170,762/Math.max(1,N-1));
  const positions=marks.map(m=>[1000*m.u,780*m.v]);
  diamond(c,49,80,24,'#e4ab45');diamond(c,74,60,11,'#9473c2');
  text(c,title,101,79,58,ink,'left',true,unit?660:835);
  if(unit)text(c,'单位  '+unit,956,91,29,'#786b85','right',false,182);
  path(c,[[38,155],[961,155]],'#e5deee',2);
  for(let j=0;j<=3;j++){
    const y=780*(.345+j*.457/3);
    if(Math.abs(y-bottom)<5)continue;
    c.setLineDash([4,9]);path(c,[[40,y],[960,y]],'#e3dcee',2.4);c.setLineDash([])
  }
  path(c,[[40,bottom],[960,bottom]],'#c9bdd9',3);
  if(type==='line'&&N>1){
    const shade=c.createLinearGradient(0,241,0,642);
    shade.addColorStop(0,'#b698e876');shade.addColorStop(1,'#c8b5ed11');
    c.beginPath();c.moveTo(positions[0][0],bottom);
    for(const p of positions)c.lineTo(...p);
    c.lineTo(positions.at(-1)[0],bottom);c.closePath();c.fillStyle=shade;c.fill();
    path(c,positions,violet,8)
  }
  for(const [i,m] of marks.entries()){
    const [x,y]=positions[i],hot=active===i,shade=hot?gold:violet;
    if(type==='bar'){
      const g=c.createLinearGradient(0,y,0,bottom||1);
      g.addColorStop(0,hot?'#f1ad4d':'#8962bc');g.addColorStop(1,hot?'#f6cf87':'#c6b3e6');
      c.fillStyle=g;
      const r=Math.min(13,width/3,Math.abs(bottom-y)*.5);
      c.beginPath();c.roundRect(x-width/2,Math.min(y,bottom),width,Math.max(2,Math.abs(bottom-y)),m.value<0?[0,0,r,r]:[r,r,0,0]);c.fill()
    }else{
      circle(c,x,y,hot?19:14,'white');circle(c,x,y,hot?14:10,shade);
      circle(c,x,y,4,'white')
    }
    if(hot||N<=12||i%Math.ceil(N/10)===0){
      const ynum=y+(m.value<0?39:-48);
      text(c,String(m.value),x,ynum,hot?47:42,hot?gold:ink,'center',true,Math.max(step*.9,75));
      text(c,m.label,x,707,37,hot?gold:'#5d526c','center',hot,Math.max(step*.92,72))
    }
  }
}
export function drawPage(c,shot,lecture,aim,photo,W,H,t){
  if(shot.page==null)return;
  const p=lecture.pages[shot.page],box=chartBox(p,shot.side,W/H);
  const x=W*box.x,y=H*box.y,w=W*box.w,h=H*box.h;
  const cue=aim?.event;
  const current=cue?.page===shot.page&&t>=cue.start-.12&&t<cue.end+.08;
  const active=current?cue.mark:-1;
  const pair=lecture.compare?.find(o=>o.page===shot.page&&t>=o.start&&t<o.end);
  c.save();
  if(p.type==='image'){
    if(!photo)throw Error('找不到图表 '+p.title);
    c.drawImage(photo,Math.round(x),Math.round(y),Math.round(w),Math.round(h));
  }else{
    c.save();c.translate(x,y);c.scale(w/1000,h/780);
    drawPlot(c,p,active);c.restore()
  }
  if(pair){
    const pts=pair.marks.map(i=>[x+p.marks[i].u*w,y+p.marks[i].v*h]);
    const v=clamp((t-pair.start)/.32,0,1);
    const [u,z]=pts[0],r=pts[1];
    c.globalAlpha=clamp((pair.end-t)/.13,0,1);
    if(p.type==='line')path(c,[[u,z],[u+v*(r[0]-u),z+v*(r[1]-z)]],gold,7);
    for(const [i,xy] of pts.entries()){
      if(i&&v<.97)continue;
      circle(c,...xy,16,gold);circle(c,...xy,7,'#ffffff')
    }
    c.globalAlpha*=v;
    const cx=x+w*.5,cy=Math.min(H-58,y+h+.072*H);
    c.beginPath();c.roundRect(cx-118,cy-39,236,78,39);
    c.fillStyle='#faf1dc';c.fill();text(c,pair.label,cx,cy,46,'#9d5d13');
    c.globalAlpha=1
  }
  if(current&&cue.marker!=='none'&&aim.hold){
    const m=p.marks[active];
    if(m?.box){
      const [u,v,bw,bh]=m.box;
      c.strokeStyle='#d39239';c.fillStyle='#f7bd481c';c.lineWidth=3;
      c.beginPath();c.roundRect(x+u*w-8,y+v*h-6,bw*w+16,bh*h+12,9);c.fill();c.stroke();
      if(m.shape==='bar'&&Math.abs(aim.target.x-shot.anchor)<.255&&W/H>1.28){
        const left=shot.side==='left',tx=x+(left?u:u+bw)*w+(left?-17:17);
        const labelW=Math.min(138,20+31*m.label.length);
        const rx=left?tx-labelW:tx,ry=y+(v+bh/2)*h;
        c.fillStyle='#fff6e4';c.beginPath();c.roundRect(rx,ry-23,labelW,46,10);c.fill();
        text(c,m.label,rx+labelW*.5,ry,30,'#8e510b','center',true,labelW-10)
      }
    }
  }
  c.restore()
}

