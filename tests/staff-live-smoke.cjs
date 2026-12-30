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
const customerNodes = new Map();
function customerElement(id) {
 if (!customerNodes.has(id)) customerNodes.set(id,{innerHTML:'',textContent:'',hidden:false,addEventListener(type,fn){this[type]=fn;}});
 return customerNodes.get(id);
}
let customerDisconnected=false;
const customerSource=fs.readFileSync('frontend/customer/index.html','utf8').match(/<script>([\s\S]*?)<\/script>/)[1].split('\nrenderChips();\nrefreshMenu();')[0];
const customer=vm.createContext({window:{},document:{getElementById:customerElement, addEventListener(){}, visibilityState:"visible"},location:{pathname:'/t/4',search:''},URLSearchParams,console:{...console,warn(){}},fetch:(url,opts)=>customerDisconnected?Promise.reject(new Error('offline')):fetch(base+url,opts),setInterval:()=>0,setTimeout:()=>0,clearTimeout(){},localStorage:{getItem:()=>null,setItem(){},removeItem(){}},structuredClone});
vm.runInContext(customerSource,customer);
const customerEval=code=>vm.runInContext(code,customer);

async function post(path,body={}) {const r=await fetch(base+'/api'+path,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});assert.ok(r.ok,`${path}: ${r.status}`);return r.json();}
async function click(action,oid,task,course='') {await element('board').click({target:{closest:()=>({disabled:false,dataset:{action,order:String(oid),task,course:String(course)}})}});}
(async()=>{
 await evaluate('start()');
 await customerEval('refreshMenu()');
 const initial=customerEval('dishById(2).estimated_wait_min'); assert.ok(initial>0);
 assert.match(customerElement('menu').innerHTML,new RegExp(`Est. ${initial} min for 1 serving`));
 assert.match(element('forecastResults').innerHTML,/No recent demand yet/);
 assert.match(element('opsDish').innerHTML,/Paneer Butter Masala/);
 const o=await post('/orders',{table_id:4,idempotency_key:'staff-ui-check',items:[{menu_item_id:2,qty:1,course_no:1},{menu_item_id:3,qty:2,course_no:1}]});
 await evaluate('poll()'); assert.match(element('colNew').innerHTML,/Accept/);
 await click('accept',o.id); assert.match(element('colCook').innerHTML,/Suggested start in 11 min/); assert.match(element('colCook').innerHTML,/finish gap: 0 min/);
 assert.match(element('stationGrid').innerHTML,/Stove/);
 await customerEval('refreshMenu()');
 const busyEta=customerEval('dishById(2).estimated_wait_min'); assert.ok(busyEta>initial);
 assert.match(customerElement('menu').innerHTML,new RegExp(`Est. ${busyEta} min for 1 serving`));
 await customerEval('ask("paneer butter masala")'); assert.match(customerElement('recs').innerHTML,/Est. \d+ min for 1 serving/);
 await evaluate('refreshCopilot()'); assert.match(element('forecastResults').innerHTML,/Paneer/);
 assert.match(element('forecastResults').innerHTML,/Suggested restock/);
 for(const [id,value] of Object.entries({opsOrderCount:'2',opsDish:'2',opsQty:'1',opsStation:'stove',opsPause:'10',opsTask:'',opsDelay:'0'})) element(id).value=value;
 const ordersBefore=await fetch(base+'/api/orders').then(r=>r.json());
 const inventoryBefore=await fetch(base+'/api/inventory').then(r=>r.json());
 await element('opsRun').click(); assert.match(element('scenarioResults').innerHTML,/Hypothetical order 2/); assert.match(element('scenarioResults').innerHTML,/Read-only snapshot/);
 assert.deepEqual(await fetch(base+'/api/orders').then(r=>r.json()),ordersBefore);
 assert.deepEqual(await fetch(base+'/api/inventory').then(r=>r.json()),inventoryBefore);
 customerDisconnected=true; await customerEval('refreshMenu()'); assert.doesNotMatch(customerElement('menu').innerHTML,/Est. \d+ min/); assert.match(customerElement('modeBadge').textContent,/disconnected/);
 customerDisconnected=false; await customerEval('refreshMenu()'); assert.match(customerElement('menu').innerHTML,/Est. \d+ min/);

 const [curry,roti]=evaluate('state.plan.tasks');
 await click('task-start',o.id,curry.id); assert.match(element('colCook').innerHTML,/\+5 min delay/);
 await click('task-delay',o.id,curry.id); assert.match(element('colCook').innerHTML,/Suggested start in 16 min/);
 await evaluate('refreshCopilot()'); assert.match(element('forecastResults').innerHTML,/net reservations/); assert.match(element('opsTask').innerHTML,/Paneer Butter Masala/);
 Object.assign(element('opsOrderCount'),{value:'2'}); Object.assign(element('opsDish'),{value:'2'});
 Object.assign(element('opsQty'),{value:'1'}); Object.assign(element('opsStation'),{value:'stove'});
 Object.assign(element('opsPause'),{value:'30'}); Object.assign(element('opsTask'),{value:''}); Object.assign(element('opsDelay'),{value:'0'});
 await evaluate('runCopilotScenario()'); assert.match(element('scenarioResults').innerHTML,/Hypothetical order 2/); assert.match(element('scenarioResults').innerHTML,/Read-only snapshot/);
 const other=await post('/orders',{table_id:5,idempotency_key:'staff-ui-conflict',items:[{menu_item_id:6,qty:1,course_no:1}]});
 await evaluate('poll()'); await click('accept',other.id); assert.match(element('colCook').innerHTML,/Station busy/);
 await click('task-ready',o.id,curry.id); await click('task-start',o.id,roti.id); await click('task-ready',o.id,roti.id);
 assert.match(element('colReady').innerHTML,/Mark served/); await click('served',o.id,undefined,1);
 const status=await fetch(base+'/api/orders/'+o.id).then(r=>r.json()); assert.equal(status.status,'completed');
 const bill=await fetch(base+'/api/tables/4/bill').then(r=>r.json()); assert.ok(bill.total>0);
 console.log('PASS: customer ETA, recommendations and reconnect; staff live forecast, read-only what-if, scheduling and billing');
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>bridge.stdin.end());
