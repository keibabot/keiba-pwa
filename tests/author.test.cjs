const {test}=require('node:test'),assert=require('node:assert/strict'),C=require('../author-core.js');
test('12 supplied rows are extraction fixtures with no year or results',()=>{
const text=`激絞り・大井：
2R 軸5 相手6,14
3R 軸10 相手5,7
6R 軸9 相手11,14
11R 軸4 相手10,8
12R 軸1 相手5,12
水沢
3R 軸12 相手4,10
7R 軸1 相手5,9
8R 軸6 相手8,3
11R 軸4 相手2,10
金沢
1R 軸3 相手7,8
2R 軸9 相手6,4
12R 軸5 相手7,6`;
const p=C.parse(text);assert.equal(p.rows.length,12);assert.equal(p.year,null);assert.deepEqual(p.rows[3].opponents,[10,8]);assert.equal(p.rows[5].track,'水沢');assert.equal(p.rows[11].axis,5);assert.ok(!('result' in p.rows[0]));});
test('circled numerals and symbols retain raw text without weights',()=>{let p=C.parse('大井\n2R 軸⑤ 相手⑥,⑭ ⭐＝⇔');assert.deepEqual(p.rows[0].opponents,[6,14]);assert.equal(p.rows[0].raw,'2R 軸⑤ 相手⑥,⑭ ⭐＝⇔');assert.equal(p.rows[0].symbols,'⭐＝⇔');assert.notEqual(C.SERIES.spaia.meaning,C.SERIES.five.meaning);assert.equal(C.parse('3R 軸1 相手1,2').rows.length,0);});
test('all nine two-opponent plans, five-opponent flows and dedupe',()=>{const p=C.plans(5,[6,14]);assert.deepEqual(p.map(x=>x.tickets.length),[1,1,2,2,2,4,1,2,6]);const f=C.plans(1,[2,3,4,5,6]);assert.equal(f.find(x=>x.id==='trio').tickets.length,10);assert.equal(f.find(x=>x.id==='wide').tickets.length,5);assert.equal(C.dedupe('wide',[[1,2],[2,1]]).length,1);assert.equal(C.dedupe('exacta',[[1,2],[2,1]]).length,2);assert.throws(()=>C.plans(1,[1,2]));});
test('daily uniqueness includes race and kind; no automatic budget increase',()=>{const a={raceKey:'r',kind:'wide',tickets:[[1,2],[1,3]],unit:100};assert.deepEqual(C.daily([a,a]),{tickets:2,total:200});assert.equal(C.daily([a,{...a,raceKey:'other'}]).total,400);assert.throws(()=>C.amount(150));});
test('identity and date never guessed',()=>{assert.throws(()=>C.url('https://x.com/other/status/1'));assert.throws(()=>C.url('https://x.com/1nuO1EtvJlqlhyl'));assert.equal(C.url('https://x.com/1nuO1EtvJlqlhyl/status/2127734426641875139'),'https://x.com/1nuO1EtvJlqlhyl/status/2127734426641875139');assert.throws(()=>C.date('12/1'));assert.throws(()=>C.date('2026-02-30'));});
test('missing odds, ranges and final values remain distinct',()=>{assert.equal(C.quote({low:'',at:null}),null);const q=C.quote({low:'2.1',high:'3.4',kind:'final',at:'2026-12-01T00:00:00Z'});assert.equal(q.high,3.4);assert.equal(q.input,'manual');assert.throws(()=>C.quote({low:0,at:'2026-12-01'}));});
test('refunds, multiple dead-heat payouts and incomplete results',()=>{let p={kind:'wide',tickets:[[1,2],[1,3]],unit:100};let r={url:'https://www.keiba.go.jp/result',confirmed:true,completeKinds:['wide'],paybacks:[{kind:'wide',numbers:[1,2],amount:500},{kind:'wide',numbers:[1,3],amount:700}],scratched:[]};assert.equal(C.settlement(p,r).payout,1200);assert.equal(C.settlement(p,{...r,scratched:[2]}).refund,100);assert.equal(C.settlement(p,{...r,completeKinds:[]}).status,'pending');assert.equal(C.settlement(p,{...r,paybacks:[]}).status,'pending');assert.equal(C.settlement(p,{...r,url:'https://example.com/'}).status,'pending');});
test('after-race and annotated images never enter verified paper metrics',()=>{const r={confirmed:true,evidence:'original',track:'大井',confirmedAt:'2026-12-01T12:00:00Z',start:'2026-12-01T13:00:00Z',axis:1,opponents:[2],plan:{kind:'win',tickets:[[1]],unit:100}};assert.equal(C.eligible(r),true);assert.equal(C.eligible({...r,evidence:'reference'}),false);assert.equal(C.eligible({...r,confirmedAt:'2026-12-01T14:00:00Z'}),false);const m=C.metrics([r,{...r,evidence:'reference'}]);assert.equal(m.pending,1);assert.equal(m.reference,1);assert.equal(m.roi,null);});

test('fully refunded records do not add a losing race and malformed units are rejected',()=>{const p={kind:'wide',tickets:[[1,2]],unit:100};const result={url:'https://www.keiba.go.jp/result',confirmed:true,completeKinds:['wide'],paybacks:[],scratched:[2]};assert.equal(C.settlement(p,result).refund,100);assert.throws(()=>C.settlement({...p,unit:150},result));const r={confirmed:true,evidence:'original',track:'大井',confirmedAt:'2026-12-01T12:00:00Z',start:'2026-12-01T13:00:00Z',axis:1,opponents:[2],plan:p,result};const m=C.metrics([r]);assert.equal(m.maxLosing,0);assert.equal(m.fullyRefundedRaces,1);assert.equal(m.roi,100);});
