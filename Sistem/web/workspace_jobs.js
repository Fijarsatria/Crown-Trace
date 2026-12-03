"use strict";
const $=id=>document.getElementById(id);
const number=n=>Number(n??0).toLocaleString('id-ID');
const colors={Healthy:'#5de896',Small:'#9bcffc',Yellow:'#ffd56d',Dead:'#ff8785',palm_crown:'#56f7be',Unassigned:'#56f7be'};
const labels={Healthy:'Tampak normal',Small:'Tajuk kecil',Yellow:'Menguning',Dead:'Indikasi mati',palm_crown:'Belum dinilai',Unassigned:'Belum dinilai'};
const states={uploading:'Menunggu unggahan',ready:'Siap dianalisis',queued:'Dalam antrean',running:'Sedang dianalisis',mapping:'Menyusun peta',pausing:'Menjeda',paused:'Dijeda',done:'Selesai',partial:'Perlu ditinjau'};
const fileStates={waiting:'Belum diunggah',uploaded:'Siap',processing:'Diproses',done:'Selesai',duplicate:'Duplikat',error:'Gagal'};
const processing=new Set(['queued','running','mapping','pausing']);
let files=[],areas=[],examples={},busy=false,ready=false,active=null,layers={},generation=0,zoom=100,selected=null;
let project=null,projects=[],projectGeneration=0,timer=null,resultStamp='',listRunning=false,transfer=false;
let temporalPreparation = false;
const canvas=$('map-canvas'),ctx=canvas.getContext('2d');
const isTiff=f=>/\.tiff?$/i.test(f.name);
function notice(s){$('notice').textContent=s;$('notice').hidden=!s;}
async function json(url,options){const response=await fetch(url,options);let data;try{data=await response.json();}catch(_){throw Error('Server tidak mengirim hasil yang dapat dibaca.');}if(!response.ok)throw Error(data.detail||`Gagal (${response.status})`);return data;}
const post=(url,payload={})=>json(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
const base=()=>'/api/projects/'+project.id;
function remember(id){try{if(id)localStorage.setItem('crowntrace-active',id);else localStorage.removeItem('crowntrace-active');if(window.location&&window.history){const url=new URL(window.location.href);if(id)url.searchParams.set('project',id);else url.searchParams.delete('project');if(url.href!==window.location.href)window.history.replaceState(null,'',url.href);}}catch(_){}}
function syncSteps(){const phase=!project||project.waiting>0?0:project.areas>0&&!processing.has(project.status)?2:1;['upload','process','results'].forEach((name,index)=>{const step=$('step-'+name);step.classList.toggle('current',index===phase);step.classList.toggle('complete',index<phase);if(index===phase)step.setAttribute?.('aria-current','step');else step.removeAttribute?.('aria-current');});}
function locks(){syncSteps();const waiting=!project||project.waiting>0;const blocked=busy||!waiting;$('run').disabled=busy||!ready||!files.length||!waiting;$('run').textContent=busy?'Menyiapkan berkas...':project?'Lanjutkan unggahan':'Mulai analisis';$('run').classList.toggle('can-run',!$('run').disabled);$('pick').disabled=blocked;$('files').disabled=blocked;$('clear').disabled=busy;$('drop').classList.toggle('disabled',blocked);$('drop').hidden=!waiting;$('project-name-row').hidden=Boolean(project);$('examples-panel').hidden=Boolean(project);$('action-row').hidden=!waiting;$('new-project').disabled=busy;$('new-analysis').disabled=busy;$('rerun').disabled=busy||!project||processing.has(project.status)||project.waiting>0;for(const key of ['mosaic','separate','map','large','flight'])$('example-'+key).disabled=busy||Boolean(project)||!examples[key]?.length;$('stop').hidden=!project||!['queued','running','mapping'].includes(project.status);$('stop').disabled=busy;$('resume').hidden=!project||!['paused','ready'].includes(project.status);$('resume').disabled=busy;$('retry').hidden=!project||project.status!=='partial';$('retry').disabled=busy;}
function renderFiles(){const el=$('file-list');el.replaceChildren();const items=project?project.files:files;$('selection').hidden=!items.length;const maps=items.filter(isTiff).length;$('file-count').textContent=project?`${number(project.uploaded)}/${number(project.total)} berkas tersimpan`:`${number(files.length)} berkas dipilih`;$('file-meta').textContent=project?`${number(project.succeeded)} selesai · ${number(project.failed)} gagal · ${number(project.duplicates)} duplikat`:`${number(files.length-maps)} foto · ${number(maps)} GeoTIFF · ${(files.reduce((s,f)=>s+f.size,0)/1048576).toFixed(1)} MB`;for(let i=0;i<items.length;i++){const f=items[i],row=document.createElement('div');row.className='file-row';const name=document.createElement('span');name.className='file-name';name.textContent=f.name;const kind=document.createElement('span');kind.className='file-kind';kind.textContent=project?fileStates[f.status]||f.status:isTiff(f)?'Peta':'Foto';if(f.status==='done'){kind.classList.add('file-status-ok');if(Number.isInteger(f.trees))kind.textContent=f.trees===0?'0 tajuk terdeteksi':`${number(f.trees)} kandidat`;}if(f.status==='error')kind.classList.add('file-status-error');row.append(name,kind);if(!project){const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.title='Hapus '+f.name;remove.disabled=busy;remove.onclick=()=>{files.splice(i,1);renderFiles();};row.append(remove);}el.append(row);}$('clear').hidden=Boolean(project);locks();}
function addFiles(list,replace=false){
  if (busy || project && !project.waiting) return;
  if (temporalPreparation && !project) {
    list = Array.from(list);
    if (list.length !== 1 || !isTiff(list[0]) || list[0].size <= 0 || list[0].size > 12 * 1024 ** 3) {
      notice('Pilih satu GeoTIFF hingga 12 GiB untuk tanggal ini.');
      return;
    }
    replace = true;
  }
  const invalid=[];if(replace)files=[];const seen=new Set(files.map(f=>`${f.name}:${f.size}:${f.lastModified}`));for(const f of list){const key=`${f.name}:${f.size}:${f.lastModified}`;if(!/\.(jpe?g|png|avif|tiff?)$/i.test(f.name)||f.size<=0||(!isTiff(f)&&f.size>32*1048576)||(isTiff(f)&&f.size>12*1024**3)||files.length>=300){invalid.push(f.name);continue;}if(project&&!project.files.some(x=>x.status==='waiting'&&x.name===f.name&&x.size===f.size))continue;if(!seen.has(key)){files.push(f);seen.add(key);}}renderFiles();notice(invalid.length?`${invalid.length} berkas dilewati. Pilih JPG, PNG, AVIF atau GeoTIFF sesuai batas ukuran di atas.`:project?`${files.length} berkas yang cocok dipilih. Klik Lanjutkan unggahan.`:'');}
$('pick').onclick=e=>{e.stopPropagation();if(!busy)$('files').click();};$('drop').onclick=e=>{if(!busy&&e.target!==$('files'))$('files').click();};$('drop').onkeydown=e=>{if(e.target===$('drop')&&(e.key==='Enter'||e.key===' ')){e.preventDefault();if(!busy)$('files').click();}};$('files').onchange=()=>{addFiles($('files').files);$('files').value='';};
for(const e of ['dragenter','dragover'])$('drop').addEventListener(e,event=>{event.preventDefault();if(!busy)$('drop').classList.add('drag');});for(const e of ['dragleave','drop'])$('drop').addEventListener(e,event=>{event.preventDefault();$('drop').classList.remove('drag');if(e==='drop')addFiles(event.dataTransfer.files);});
$('clear').onclick=()=>{files=[];renderFiles();notice('');};
function resetProject(){if(busy)return;projectGeneration++;clearTimeout(timer);project=null;$('intro-grid').hidden=false;remember(null);files=[];areas=[];active=null;generation++;resultStamp='';$('results').hidden=true;$('progress-panel').hidden=true;$('project-state').textContent='ANALISIS BARU';$('upload-title').textContent='Unggah citra lahan';$('upload-subtitle').textContent='Satu foto atau banyak foto — semuanya dari sini.';$('action-title').textContent='Siap menganalisis?';$('action-desc').textContent='Foto dicocokkan dan dianalisis otomatis.';$('project-name').value='';$('image-hint').value = 'auto';if(temporalPreparation)showTemporalUpload();errorList([]);notice('');renderFiles();renderProjects();$('upload-card').scrollIntoView({behavior:'smooth'});}
$('new-project').onclick=resetProject;$('new-analysis').onclick=resetProject;
for(const key of ['mosaic','separate','map','large','flight'])$('example-'+key).onclick=async()=>{if(busy||project)return;busy=true;locks();notice('Menyiapkan contoh lokal…');try{const selected=[];for(const item of examples[key]){const res=await fetch(item.url);if(!res.ok)throw Error('Contoh tidak tersedia.');const blob=await res.blob();selected.push(new File([blob],item.name,{type:blob.type}));}busy=false;addFiles(selected,true);$('project-name').value={mosaic:'Contoh 24 foto',separate:'Contoh area terpisah',map:'Contoh GeoTIFF',large:'Contoh 120 foto',flight:'Contoh drone Palangka — mosaik 11 foto'}[key];$('image-hint').value=key==='flight'?'close':'auto';notice('Contoh dipilih. Klik Mulai analisis.');}catch(e){notice(e.message);}finally{busy=false;renderFiles();}};
function progress(done,total,title,msg){$('progress-panel').hidden=false;$('progress-title').textContent=title;$('progress-count').textContent=`${done}/${total}`;$('progress').max=Math.max(1,total);$('progress').value=done;$('progress-msg').textContent=msg;}
function errorList(errors){$('failures').hidden=!errors.length;const root=$('failure-list');root.replaceChildren();for(const error of errors){const li=document.createElement('li');li.textContent=error;root.append(li);}}
function renderProjects(){const root=$('project-list');root.replaceChildren();if(!projects.length){const p=document.createElement('p');p.className='muted';p.textContent='Belum ada riwayat. Mulai analisis dengan memilih foto.';root.append(p);return;}for(const p of projects){const b=document.createElement('button');b.className='project-item';b.classList.toggle('active',p.id===project?.id);b.disabled=busy;const left=document.createElement('span'),title=document.createElement('b'),desc=document.createElement('small'),status=document.createElement('span');title.textContent=p.name;desc.textContent=`${number(p.total)} berkas · ${p.areas||0} area · ${new Date(p.updated_at).toLocaleString('id-ID',{dateStyle:'short',timeStyle:'short'})}`;status.className='job-status';status.textContent=states[p.status]||p.status;left.append(title,desc);b.append(left,status);b.onclick=()=>openProject(p.id);root.append(b);}}
async function refreshProjects(){if(listRunning)return;listRunning=true;try{projects=(await json('/api/projects')).projects;renderProjects();}catch(e){if(!projects.length)$('project-list').textContent='Riwayat belum dapat dimuat.';}finally{listRunning=false;}}
$('refresh-projects').onclick=refreshProjects;
function updateProject(p){project=p;remember(p.id);const row=projects.findIndex(x=>x.id===p.id);if(row<0)projects.unshift(p);else projects[row]=p;$('project-state').textContent=(states[p.status]||p.status).toUpperCase();$('upload-title').textContent=p.name;$('upload-subtitle').textContent=p.waiting?`${p.waiting} berkas belum tersimpan. Pilih ulang file yang kurang jika unggahan terputus.`:'Pekerjaan tersimpan lokal. Setelah unggahan selesai, analisis tetap berjalan meski tab browser ditutup.';$('action-title').textContent=p.waiting?'Unggah berkas yang belum tersimpan':'Analisis otomatis';$('action-desc').textContent='Pekerjaan ini menggunakan berkas yang tersimpan.';progress(p.waiting?p.uploaded:p.processed,p.total,states[p.status]||p.status,[p.phase,p.current,p.waiting?`${p.waiting} menunggu unggahan`:`${p.succeeded} selesai · ${p.failed} gagal · ${p.duplicates} duplikat`].filter(Boolean).join(' · '));const errors=p.files.filter(f=>f.status==='error').map(f=>`${f.name} — ${f.error}`);if(p.map_error)errors.push(p.map_error);errorList(errors);renderFiles();renderProjects();}
async function showResult(p,token){const stamp=p.id+':'+p.updated_at;if(!p.areas){$('intro-grid').hidden=false;$('results').hidden=true;return;}if(resultStamp===stamp)return;const result=await json(`/api/projects/${p.id}/result`);if(token!==projectGeneration)return;resultStamp=stamp;areas=result.areas||[];if(!areas.length){$('intro-grid').hidden=false;$('results').hidden=true;return;}$('overview').textContent=`${p.name} · ${number(p.succeeded)} citra selesai · ${number(areas.length)} area${p.duplicates?` · ${p.duplicates} duplikat tidak dihitung`:''}. Pilih area untuk melihat hasil.`;$('group-note').textContent=areas.length>1?'Area yang tidak dapat diselaraskan tidak dipaksa menyatu. Jumlahnya tidak boleh dianggap satu sensus unik.':'Jumlah dan kondisi adalah prediksi yang perlu diperiksa.';$('results').hidden=false;$('rerun-hint').value=p.image_hint||'auto';$('intro-grid').hidden=p.status==='done';renderPhotoCounts(p);renderAreas();await openArea(0);}
function schedule(token){clearTimeout(timer);if(token!==projectGeneration||!project||!processing.has(project.status))return;timer=setTimeout(()=>poll(token),1200);}
async function poll(token){if(token!==projectGeneration||!project)return;try{const previous=project.status,p=await json(base());if(token!==projectGeneration)return;updateProject(p);if(!processing.has(p.status)){await showResult(p,token);await refreshProjects();if(processing.has(previous)&&p.areas)$('results').scrollIntoView({behavior:'smooth'});}schedule(token);}catch(e){if(token===projectGeneration){notice('Koneksi lokal terganggu. Pekerjaan tetap tersimpan; mencoba memuat status lagi.');timer=setTimeout(()=>poll(token),2500);}}}
async function openProject(id){if(busy)return;const token=++projectGeneration;clearTimeout(timer);files=[];areas=[];active=null;generation++;resultStamp='';$('intro-grid').hidden=false;$('results').hidden=true;notice('');try{const p=await json('/api/projects/'+id);if(token!==projectGeneration)return;updateProject(p);if(!processing.has(p.status))await showResult(p,token);schedule(token);$(p.areas?'results':'upload-card').scrollIntoView({behavior:'smooth'});}catch(e){if(token===projectGeneration)notice(e.message);}}
async function command(action){if(!project||busy)return;busy=true;locks();try{const p=await post(base()+'/'+action);updateProject(p);schedule(projectGeneration);await refreshProjects();if(!processing.has(p.status))await showResult(p,projectGeneration);}catch(e){notice(e.message);}finally{busy=false;locks();renderProjects();}}
$('stop').onclick=()=>command('pause');$('resume').onclick=()=>command('start');$('retry').onclick=()=>command('retry');
$('run').onclick=async()=>{if(busy||!files.length||!ready)return;busy=true;locks();notice('');try{if(!project){const title=$('project-name').value.trim()||(temporalPreparation ? files[0].name.replace(/\.tiff?$/i, '') : '')||`Pemetaan ${new Date().toLocaleString('id-ID',{dateStyle:'short',timeStyle:'short'})}`;const p=await post('/api/projects',{name:title,image_hint:$('image-hint').value||'auto',files:files.map(f=>({name:f.name,size:f.size}))});projectGeneration++;updateProject(p);}const chosen=[...files],errors=[];for(const slot of project.files.filter(f=>f.status==='waiting')){const index=chosen.findIndex(f=>f.name===slot.name&&f.size===slot.size);if(index<0)continue;const f=chosen.splice(index,1)[0];progress(project.uploaded,project.total,'Menyimpan berkas',f.name);try{const p=await json(base()+'/files/'+slot.id,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f});updateProject(p);}catch(e){errors.push(`${f.name}: ${e.message}`);}}files=[];if(project.waiting){notice(`${project.waiting} berkas belum tersimpan. Pilih ulang berkas yang belum diunggah. ${errors.join(' | ')}`);errorList(errors);}else{const p=await post(base()+'/start');updateProject(p);notice('Semua berkas sudah tersimpan. Anda boleh menutup tab browser selama terminal CrownTrace tetap berjalan.');schedule(projectGeneration);}await refreshProjects();}catch(e){notice(e.message);}finally{busy=false;renderFiles();renderProjects();}};
function prepareTemporalUpload(status) {
  const readyForTemporal = Boolean(status.profiles?.roboflow_fast?.ready);
  for (const id of ['image-hint', 'rerun-hint']) {
    const option = Array.from($(id).options || []).find(item => item.value === 'temporal');
    if (option) option.disabled = !readyForTemporal;
  }
  const mode = new URLSearchParams(window.location?.search || '').get('mode');
  if (mode !== 'temporal') return false;
  temporalPreparation = true;
  document.body.dataset.temporal = 'true';
  $('files').accept = '.tif,.tiff';
  $('files').multiple = false;
  $('drop-title').textContent = 'Tarik satu GeoTIFF ke sini';
  $('pick').textContent = 'Pilih GeoTIFF';
  showTemporalUpload();
  ready = readyForTemporal;
  $('engine').classList.toggle('ready', ready);
  $('engine').lastChild.textContent = ready ? ' Model siap' : ' Model belum siap';
  if (readyForTemporal) {
    notice('');
  } else {
    notice('Model multitemporal belum siap. Periksa bobot CrownPrompt Fast pada instalasi CrownTrace.');
  }
  return true;
}

function showTemporalUpload() {
  $('upload-title').textContent = 'Proses satu survei';
  $('upload-subtitle').textContent = 'Unggah satu GeoTIFF per tanggal. Hasilnya bisa dipilih di Inspeksi tajuk.';
  $('action-title').textContent = 'Segmentasi otomatis';
  $('action-desc').textContent = 'CrownTrace menyiapkan tajuk dan cakupan survei.';
  $('image-hint').value = 'temporal';
}
async function boot(){try{const [s,g,e]=await Promise.all([json('/api/segmentation/status'),json('/api/surveys/health'),json('/api/segmentation/examples')]);for(const id of ['image-hint','rerun-hint'])for(const option of $(id).options||[]){if(option.value.startsWith('sawitguard'))option.disabled=!s.profiles?.[option.value]?.ready;}ready=Boolean(s.workspace===5&&s.profiles?.mopad_recall?.ready);examples=e;$('engine').classList.toggle('ready',ready);$('engine').lastChild.textContent=ready?' Model siap':' Model belum siap';if(!ready)notice('Model belum siap atau server versi lama. Jalankan ulang CrownTrace.');await refreshProjects();const preparing=prepareTemporalUpload(s);let previous=null;try{previous=localStorage.getItem('crowntrace-active');}catch(_){}const requested=new URLSearchParams(window.location?.search||'').get('project');if(requested&&/^[a-f0-9]{32}$/.test(requested)&&projects.some(p=>p.id===requested))await openProject(requested);else if(!preparing&&previous&&projects.some(p=>p.id===previous&&p.status!=='done'))await openProject(previous);}catch(e){$('engine').lastChild.textContent=' Server belum siap';notice('Server belum siap. Klik dua kali Buka.cmd di folder CrownTrace.');}locks();}

$('history-link').onclick=()=>{$('history').open=true;};
$('guide-link').onclick=()=>{$('guide').open=true;};

function renderPhotoCounts(p){
  const root=$('photo-counts');root.replaceChildren();const valid=p.files.filter(f=>f.status==='done'&&f.kind==='photo');
  $('per-photo').hidden=valid.length<2;
  for(const f of valid){const row=document.createElement('div'),name=document.createElement('span'),count=document.createElement('b');row.className='file-row';name.className='file-name';name.textContent=f.name;count.textContent=f.trees==null?'—':number(f.trees)+' pohon';row.append(name,count);root.append(row);}
}

$('rerun').onclick=async()=>{
  if(!project||busy||processing.has(project.status))return;
  busy=true;locks();try{
    const p=await post(base()+'/rerun',{image_hint:$('rerun-hint').value||'auto'});
    busy=false;await openProject(p.id);
    notice('Analisis ulang menggunakan model terbaru. Hasil lama tetap tersimpan.');
  }catch(e){$('area-warning').textContent=e.message;}
  finally{busy=false;locks();await refreshProjects();}
};
