const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const base = 'http://local.test';
const bridge = spawn(process.env.TEST_PYTHON || 'python',['-m','tests.http_bridge'], {stdio:['pipe','pipe','inherit']});
const pending = new Map(); let seq = 0;
readline.createInterface({input:bridge.stdout}).on('line',line => {const r=JSON.parse(line);pending.get(r.id)?.(r);pending.delete(r.id);});
bridge.on('exit',code=>{if(pending.size){console.error('Bridge exited',code);process.exitCode=1;}});
const fetch = (url,options={}) => new Promise(resolve => {const id=++seq;pending.set(id,r=>resolve({ok:r.status<400,status:r.status,json:async()=>r.body}));bridge.stdin.write(JSON.stringify({id,path:new URL(url).pathname+new URL(url).search,method:options.method||'GET',body:options.body?JSON.parse(options.body):null})+'\n');});
const source = fs.readFileSync('frontend/staff/index.html','utf8').match(/<script>([\s\S]*?)<\/script>/)[1].replace(/\bstart\(\);\s*$/, '');
const nodes = new Map();
function element(id) {
 if(!nodes.has(id)) nodes.set(id,{innerHTML:'',textContent:'',hidden:false,contains:()=>false,classList:{toggle(){}},addEventListener(type,fn){this[type]=fn;}});
 return nodes.get(id);
}
element('colNew').parentElement={parentElement:element('board')};
const ctx=vm.createContext({document:{getElementById:element,activeElement:null},location:{search:''},URLSearchParams,fetch:(url,opts)=>fetch(base+url,opts),console,setTimeout:()=>0,clearTimeout(){},setInterval:()=>0,structuredClone});
vm.runInContext(source,ctx);
const evaluate=code=>vm.runInContext(code,ctx);
async function post(path,body={}) {const r=await fetch(base+'/api'+path,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});assert.ok(r.ok,`${path}: ${r.status}`);return r.json();}
async function click(action,oid,task,course='') {await element('board').click({target:{closest:()=>({disabled:false,dataset:{action,order:String(oid),task,course:String(course)}})}});}
(async()=>{
 const o=await post('/orders',{table_id:4,idempotency_key:'staff-ui-check',items:[{menu_item_id:2,qty:1,course_no:1},{menu_item_id:3,qty:2,course_no:1}]});
 await evaluate('poll()'); assert.match(element('colNew').innerHTML,/Accept/);
 await click('accept',o.id); assert.match(element('colCook').innerHTML,/Suggested start in 11 min/); assert.match(element('colCook').innerHTML,/finish gap: 0 min/);
 assert.match(element('stationGrid').innerHTML,/Stove/);
 const [curry,roti]=evaluate('state.plan.tasks');
 await click('task-start',o.id,curry.id); assert.match(element('colCook').innerHTML,/\+5 min delay/);
 await click('task-delay',o.id,curry.id); assert.match(element('colCook').innerHTML,/Suggested start in 16 min/);
 const other=await post('/orders',{table_id:5,idempotency_key:'staff-ui-conflict',items:[{menu_item_id:6,qty:1,course_no:1}]});
 await evaluate('poll()'); await click('accept',other.id); assert.match(element('colCook').innerHTML,/Station busy/);
 await click('task-ready',o.id,curry.id); await click('task-start',o.id,roti.id); await click('task-ready',o.id,roti.id);
 assert.match(element('colReady').innerHTML,/Mark served/); await click('served',o.id,undefined,1);
 const status=await fetch(base+'/api/orders/'+o.id).then(r=>r.json()); assert.equal(status.status,'completed');
 const bill=await fetch(base+'/api/tables/4/bill').then(r=>r.json()); assert.ok(bill.total>0);
 console.log('PASS: staff event handlers + live API: accept, synchronization, +5 delay, station contention, ready, served, bill');
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>bridge.stdin.end());
