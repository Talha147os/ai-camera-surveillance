// Run with node --test tests/web_preview.test.js. No cameras, browser or network.
const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");
const source = readFileSync(__dirname + "/../src/web/app.js","utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));

// Only the DOM operations the dashboard uses during live monitoring.
function element() {
  return {
    hidden:false, value:"", children:[], dataset:{}, options:[],
    setAttribute() {}, before() {}, add() {}, remove() {}, reset() {}, focus() {},
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    get lastChild() { return this.children.at(-1); },
    getContext() { return {drawImage:source => { this.pixel = source.pixel; }}; },
    showModal() { this.open = true; }, close() { this.open = false; }
  };
}

async function setup() {
  const nodes = {desk:{hidden:true}}, handlers = {}, requests = [], timers = new Map();
  const camera = id => ({id,name:"Test "+id,status:"Live"});
  const state = {live:true,cameras:[1,2,3].map(camera)};
  const document = {
    getElementById:id => nodes[id] ||= element(),
    querySelectorAll:() => [], createElement:element, createElementNS:element,
    createDocumentFragment:element, addEventListener:(key,fn) => handlers[key] = fn
  };
  function fetch(path,{signal}) {
    if (!path.startsWith("/api/frame/")) {
      return {ok:true,json:() => path==="/api/status" ? state : {events:[]}};
    }
    return new Promise(resolve => requests.push({path,signal,send:(seq,status=200) =>
      resolve({status,ok:status<300,headers:{get:()=>String(seq)},blob:()=>seq})}));
  }
  const sandbox = {
    document,fetch,Option:element,URLSearchParams,AbortController,AbortSignal,
    window:{scrollTo(){}},performance:{now:()=>0},
    createImageBitmap:pixel=>({pixel,width:640,height:360,close(){}}),
    setInterval(){},clearInterval(){},
    setTimeout:(fn,ms)=>{timers.set(fn,ms);return fn;},
    clearTimeout:fn=>timers.delete(fn)
  };
  const desk=vm.runInNewContext(source+
    '\n({cards,frames,route,check,focus:()=>focus})',sandbox);
  await flush();
  function tick(card,expected) {
    const fn=card.timer;
    assert.equal(timers.get(fn),expected);
    timers.delete(fn);
    fn();
  }
  return {desk,requests,nodes,handlers,document,state,tick,timers,
          cards:[...desk.cards.values()],sandbox};
}

test("focus uses the current frame, all tiles keep updating, close needs no reload",async()=>{
  const {desk,requests,cards,nodes,tick}=await setup();
  requests.forEach((r,i)=>r.send(i+1));
  await flush();
  const images=cards.map(c=>c.image);
  cards[1].button.onclick();
  assert.equal(desk.focus().image.pixel,2);
  cards.forEach(c=>tick(c,40));
  desk.frames();
  assert.equal(requests.length,6);
  requests.slice(3).forEach((r,i)=>{
    assert.equal(r.path,'/api/frame/'+(i+1)+'?after='+(i+1));
    r.send(i+4);
  });
  await flush();
  assert.equal(desk.focus().image.pixel,5);
  nodes.close.onclick();
  for(const [i,c] of cards.entries()) {
    assert.equal(c.image,images[i]);
    assert.equal(c.image.pixel,i+4);
    assert.ok(!c.image.hidden && c.msg.hidden);
  }
  cards[0].button.onclick();
  nodes.viewer.oncancel({preventDefault(){}});
  assert.equal(requests.length,6);
  assert.equal(desk.focus(),null);
});

test("no-change keeps a frame, delay clears one channel and stale replies cannot repaint",async()=>{
  const {desk,requests,cards,tick,state}=await setup();
  requests.forEach((r,i)=>r.send(i+1));
  await flush();
  cards[1].button.onclick();
  cards.forEach(c=>tick(c,40));
  requests[3].send(null,204);
  requests[5].send(6);
  tick(cards[1],2400);
  assert.ok(requests[4].signal.aborted && desk.focus().image.hidden);
  tick(cards[1],450);
  requests[6].send(7);
  await flush();
  requests[4].send(5);
  await flush();
  assert.deepEqual(cards.map(c=>c.image.pixel),[1,7,6]);
  assert.ok(cards.every(c=>!c.image.hidden));
  assert.equal(desk.focus().image.pixel,7);
  state.cameras[1].status="Stale";
  await desk.check();
  assert.ok(cards[1].image.hidden && desk.focus().image.hidden);
  assert.ok(!cards[0].image.hidden && !cards[2].image.hidden);
});

test("hidden tab, page change and expired login abort pending work and erase pixels",async()=>{
  const {desk,requests,cards,document,handlers,timers}=await setup();
  const paused=()=>assert.ok(cards.every(c=>c.image.hidden && !c.image.width && !c.pending));
  document.hidden=true;
  handlers.visibilitychange();
  paused();
  assert.ok(requests.every(r=>r.signal.aborted));
  document.hidden=false;
  handlers.visibilitychange();
  await flush();
  assert.equal(requests.length,6);
  desk.route("events");
  paused();
  desk.route("live");
  requests[6].send(7);
  await flush();
  cards[0].button.onclick();
  const modal=desk.focus().image;
  requests[7].send(null,401);
  await flush();
  requests[8].send(10);
  await flush();
  paused();
  assert.equal(modal.width,0);
  assert.equal(desk.cards.size,0);
  assert.equal(timers.size,0);
});

test("late decode closes its bitmap without painting after sign-out",async()=>{
  const {cards,sandbox,nodes,requests,timers}=await setup();
  let finish,closed=false;
  sandbox.createImageBitmap=()=>new Promise(resolve=>finish=resolve);
  requests[0].send(1);
  await flush();
  await nodes.logout.onclick();
  finish({width:640,height:360,pixel:9,close(){ closed=true; }});
  await flush();
  assert.ok(closed && cards[0].image.hidden);
  assert.equal(cards[0].image.width,0);
  assert.equal(cards[0].image.pixel,undefined);
  assert.equal(timers.size,0);
});

test("repeated switching during a pending request never restarts it",async()=>{
  const {desk,cards,nodes,requests,tick}=await setup();
  requests.forEach((r,i)=>r.send(i+1));
  await flush();
  cards.forEach(c=>tick(c,40));
  for(let i=0;i<30;i++) {
    const c=cards[i%3];
    c.button.onclick();
    assert.equal(desk.focus().image.pixel,c.image.pixel);
    nodes.close.onclick();
    assert.ok(cards.every(c=>!c.image.hidden && c.msg.hidden));
  }
  assert.equal(requests.length,6);
  assert.ok(requests.slice(3).every(r=>!r.signal.aborted));
});
