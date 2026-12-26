"use strict";

const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const paths = {
  iris: "M9 2H5Q2 2 2 5V9M15 2H19Q22 2 22 5V9M22 15V19Q22 22 19 22H15M9 22H5Q2 22 2 19V15 M4 12Q12 2 20 12Q12 22 4 12ZM15 12A3 3 0 1 1 9 12A3 3 0 1 1 15 12",
  grid: "M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z",
  history: "M3 4V9H8M3 9A9 9 0 1 1 4 17M12 7V12L16 15",
  bars: "M3 3V21H22M8 16V11M13 16V5M18 16V8",
  tune: "M3 7H8M14 7H21M3 17H13M19 17H21M14 7A3 3 0 1 1 8 7A3 3 0 1 1 14 7M19 17A3 3 0 1 1 13 17A3 3 0 1 1 19 17",
  spark: "M10 4Q11 12 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 4ZM19 2V8M16 5H22",
  search: "M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10M15 15L21 21",
  logout: "M10 3H4V21H10M10 12H22M17 7L22 12L17 17",
  arrow: "M4 12H20M14 6L20 12L14 18",
  next: "M9 6L15 12L9 18",
  close: "M5 5L19 19M19 5L5 19",
  reload: "M21 4V10H15M3 20V14H9M21 10A9 9 0 0 0 4 7M3 14A9 9 0 0 0 20 17",
  expand: "M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15",
  camera: "M3 6H15V18H3ZM15 10L21 7V17L15 14",
  photo: "M3 4H21V20H3ZM3 16L8 11L12 15L16 11L21 16M17 8H17.1",
  alert: "M12 3L22 21H2ZM12 10V14M12 17V17.1",
  entry: "M14 3H20V21H14M2 12H15M9 6L15 12L9 18",
  person: "M16 7A4 4 0 1 1 8 7A4 4 0 1 1 16 7M4 21V19Q4 14 12 14Q20 14 20 19V21",
  car: "M3 11L6 5H18L21 11V18H3ZM3 11H21M6 18V20M18 18V20M7 14V14.1M17 14V14.1"
};
function el(tag, css, text) {
  const item = document.createElement(tag);
  if (css) item.className = css;
  if (text !== undefined) item.textContent = text;
  return item;
}
function svg(tag, attrs) {
  const item = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, val] of Object.entries(attrs)) item.setAttribute(key, val);
  return item;
}
function icon(name) {
  const item = svg("svg", {viewBox:"0 0 24 24", fill:"none", stroke:"currentColor",
    "stroke-width":"1.8", "stroke-linecap":"round", "stroke-linejoin":"round", "aria-hidden":"true"});
  item.append(svg("path", {d:paths[name]}));
  return item;
}
for (const node of all("[data-icon]")) node.append(icon(node.dataset.icon));
function button(caption, action, css) {
  const b = el("button", css, caption);
  b.type = "button";
  b.onclick = action;
  return b;
}
function empty(text, name="history") {
  const msg = el("div","empty");
  msg.append(icon(name), el("span","",text));
  return msg;
}
function cap(s) {
  return s ? s[0].toUpperCase()+s.slice(1) : "";
}
const types = {
  entry:"Entry", exit:"Exit", loiter:"Loitering", "cross+":"Crossing +", "cross-":"Crossing −",
  running:"Rapid movement", fall:"Possible fall", delivery:"Possible delivery", placed:"Object placed",
  removed:"Object removed", unusual:"Unusual presence", obstruction:"Obstruction", night:"After hours",
  offline:"Offline", recovered:"Recovered", manual:"Manual recording", continuous:"Continuous recording", snapshot:"Snapshot"
};
for (const [kind,title] of Object.entries(types)) $("kind").add(new Option(title,kind));
const fields = ["people","vehicles","animals"];
const cards = new Map();
let state = null, session = 0, page = "live", busy = false, dirty = false;
let offset = 0, focus = null, modal = 0, current = null, player = null;
const jobs = {};
const idleLimit = 15 * 60 * 1000;
let lastInput = Date.now();
let applying = false;
const online = () => !$("desk").hidden;
function warning(message="") {
  $("warning").textContent = message;
  $("warning").hidden = !message;
}
async function request(path, data) {
  const version = session;
  const opts = {credentials:"same-origin", cache:"no-store", redirect:"error"};
  if (path === "status" && typeof AbortSignal.timeout === "function") opts.signal = AbortSignal.timeout(7000);
  if (data !== undefined) {
    opts.method = "POST";
    opts.body = JSON.stringify(data);
    opts.headers = {"Content-Type":"application/json", "X-Dashboard":"1"};
  }
  let result, payload;
  try {
    result = await fetch("/api/"+path,opts);
    payload = await result.json();
  } catch {
    if (result?.status === 401 && path !== "login" && session === version) lock();
    throw Error("Viewer unavailable. Check the local server and try again.");
  }
  if (session !== version) throw Error("Session ended.");
  if (result.status === 401 && path !== "login") lock();
  if (!result.ok) throw Error(payload.error || "The request could not be completed.");
  return payload;
}
function clearFeed(card) {
  clearTimeout(card.timer);
  card.timer = null;
  card.pending?.abort();
  card.pending = null;
  card.sequence = null;
  card.image.hidden = true;
  card.image.width = 0;
}
function lock() {
  session++;
  closeViewer();
  state = null;
  dirty = false;
  $("gate").hidden = false;
  $("desk").hidden = true;
  for (const card of cards.values()) {
    clearFeed(card);
    card.button.remove();
  }
  cards.clear();
  for (const id of ["recent-items","event-items","answer","matches","details","stats-area","applied"]) $(id).replaceChildren();
  for (const id of ["filter","ask","preferences","signin"]) $(id).reset();
  for (const selector of all(".channels")) selector.replaceChildren();
  $("login-error").textContent = "";
  $("answer").className = "";
  $("media-title").textContent = $("media-context").textContent = "";
  $("stream-summary").replaceChildren();
  $("storage-alert").hidden = true;
  $("password").focus();
}
$("signin").onsubmit = async event => {
  event.preventDefault();
  const submit = event.currentTarget.querySelector("button");
  submit.disabled = true;
  $("login-error").textContent = "";
  try {
    await request("login",{password:$("password").value});
    await check();
  } catch (err) {
    $("login-error").textContent = err.message;
  } finally {
    $("password").value = "";
    submit.disabled = false;
  }
};
$("logout").onclick = async () => {
  lock();
  try { await request("logout",{}); }
  catch { $("login-error").textContent = "Could not confirm sign-out. Close the dashboard and stop the viewer."; }
};
function route(next) {
  closeViewer();
  page = next;
  warning();
  for (const section of all(".page")) section.hidden = section.id !== page;
  for (const tab of all("nav button")) {
    if (tab.dataset.page === page) tab.setAttribute("aria-current","page");
    else tab.removeAttribute("aria-current");
  }
  window.scrollTo(0,0);
  if (next === "events") events(false,0);
  if (next === "analytics") stats();
  if (next === "live") {
    events(true);
    frames();
  } else {
    for (const card of cards.values()) clearFeed(card);
  }
  if (next === "settings") settings();
}
for (const node of all("[data-page]")) node.onclick = () => route(node.dataset.page);

function makeFeed(name) {
  const picture = el("div","picture");
  const image = el("canvas");
  const msg = empty("Waiting for camera","camera");
  image.setAttribute("role","img");
  image.setAttribute("aria-label",name);
  image.hidden = true;
  picture.append(msg,image);
  return {picture,image,msg,sequence:null,pending:null,timer:null};
}
function cameraCard(cam) {
  const card = makeFeed(cam.name);
  card.button = button("",() => expand(cam.id),"panel camera");
  card.button.title = "Enlarge "+cam.name;
  const heading = el("div","row");
  const name = el("h2");
  name.append(el("span","number",String(cam.id).padStart(2,"0")),cam.name);
  card.badge = el("span","status");
  const expandIcon = el("i","expand");
  expandIcon.append(icon("expand"));
  heading.append(name,card.badge,expandIcon);
  card.caption = el("div","caption");
  card.picture.append(card.caption);
  card.button.append(heading,card.picture);
  $("recent").before(card.button);
  return card;
}
function showStatus() {
  const {cameras,live,recording,saving,storageIssue} = state;
  $("storage-alert").hidden = !storageIssue;
  const total = cameras.filter(c=>c.status==="Live").length;
  $("stream-summary").replaceChildren(el("span",total ? "dot ok":"dot"), live ? total+" of "+cameras.length+" cameras live":"History only");
  if (recording) $("stream-summary").append(el("span","dot hot"),"Recording");
  if (saving) $("stream-summary").append(el("span","dot armed"),"Event capture armed");
  for (const camera of cameras) {
    if (!cards.has(camera.id)) cards.set(camera.id,cameraCard(camera));
    const card = cards.get(camera.id);
    const active = camera.status === "Live";
    card.badge.className = active ? "status ok":"status";
    card.badge.replaceChildren(el("span",active ? "dot ok":"dot"),camera.status);
    card.caption.replaceChildren();
    if (active) {
      if (typeof camera.fps === "number") card.caption.append(el("span","",camera.fps.toFixed(1)+" FPS"));
      if (camera.ai) card.caption.append(el("span","",camera.ai));
    } else {
      unavailable(card,live ? camera.status : "Live viewer stopped");
      if (focus?.id === camera.id) unavailable(focus,camera.status);
    }
    if (focus?.id === camera.id) {
      $("media-context").textContent = [camera.status,camera.ai].filter(Boolean).join(" · ");
    }
  }
  if (!cameras.length) $("stream-summary").textContent = "History only. Start live viewing in Terminal.";
  for (const selector of all(".channels")) {
    if (selector.options.length) continue;
    selector.add(new Option("All cameras","0"));
    for (const id of [1,2,3]) selector.add(new Option(cameras.find(cam=>cam.id===id)?.name || "Channel "+id,id));
  }
  if (page==="settings") settings();
}
function unavailable(card,message) {
  clearFeed(card);
  card.msg.lastChild.textContent = message;
  card.msg.hidden = false;
}
function paint(card,source) {
  const canvas = card.image;
  if (canvas.width !== source.width) canvas.width = source.width;
  if (canvas.height !== source.height) canvas.height = source.height;
  canvas.getContext("2d",{alpha:false}).drawImage(source,0,0);
  canvas.hidden = false;
  card.msg.hidden = true;
}
// Each camera owns one request, one decode and a reusable drawing surface.
// The dialog mirrors that same frame without starting another reader.
async function loadFrame(card,id) {
  if (card.pending || card.timer !== null) return;
  const controller = new AbortController();
  card.pending = controller;
  const start = performance.now();
  const after = card.sequence === null ? "" : "?after="+card.sequence;
  function schedule(ms) {
    card.timer = setTimeout(() => {
      card.timer = null;
      frames();
    },ms);
  }
  function fail(message) {
    if (card.pending !== controller) return;
    unavailable(card,message);
    if (focus?.id === id) unavailable(focus,message);
    schedule(450);
  }
  card.timer = setTimeout(() => fail("Frame delayed"),2400);
  try {
    const result = await fetch("/api/frame/"+id+after,{
      credentials:"same-origin",cache:"no-store",redirect:"error",signal:controller.signal
    });
    if (card.pending !== controller) return;
    if (result.status === 401) return lock();
    if (result.status === 204) return; // Still live, no new frame yet.
    if (!result.ok) throw Error();
    const data = await result.blob();
    if (card.pending !== controller) return;
    const image = await createImageBitmap(data);
    try {
      if (card.pending !== controller) return;
      paint(card,image);
      if (focus?.id === id) paint(focus,image);
      card.sequence = result.headers.get("X-Frame-Id");
    } finally {
      image.close();
    }
  } catch {
    fail("Frame unavailable");
  } finally {
    if (card.pending === controller) {
      clearTimeout(card.timer);
      card.pending = null;
      // Match the desktop's 40 ms display loop at most, including fetch time.
      schedule(Math.max(0,40-(performance.now()-start)));
    }
  }
}
function frames() {
  if (document.hidden || !online() || !state?.live || page !== "live") return;
  for (const cam of state.cameras) {
    if (cam.status === "Live") loadFrame(cards.get(cam.id),cam.id);
  }
}
function expand(id) {
  if (!state) return;
  const camera = state.cameras.find(c=>c.id===id);
  showViewer(camera.name,camera.status);
  focus = {...makeFeed(camera.name),id};
  $("stage").replaceChildren(focus.picture);
  const card = cards.get(id);
  if (camera.status !== "Live") unavailable(focus,camera.status);
  else if (!card.image.hidden) paint(focus,card.image);
  else unavailable(focus,card.msg.lastChild.textContent);
}
async function check() {
  if (busy) return;
  busy = true;
  try {
    const initial = !online();
    state = await request("status");
    if (initial) {
      showStatus();
      $("gate").hidden = true;
      lastInput = Date.now();
      $("desk").hidden = false;
      route(state.live ? "live":"events");
    }
    warning();
    if (!initial) {
      showStatus();
      frames();
    }
  } catch (err) {
    if (!online()) {
      if ($("gate").hidden) {
        lock();
        if (err.message.includes("unavailable")) $("login-error").textContent = err.message;
      }
    } else {
      closeViewer();
      warning(err.message);
      $("stream-summary").textContent = "Connection interrupted";
      for (const card of cards.values()) {
        card.badge.className = "status";
        card.badge.textContent = "Unavailable";
        card.caption.replaceChildren();
      }
      state = null;
      settings();
      for (const card of cards.values()) unavailable(card,"Connection interrupted");
      if (focus) unavailable(focus,"Connection interrupted");
    }
  } finally { busy=false; }
}
function titleOf(row) {
  return (row.label==="camera"?"":cap(row.label)+" · ")+(types[row.kind] || row.kind)+(row.seconds ? " "+row.seconds+"s":"");
}
function describe(row) {
  const name = state?.cameras.find(c=>c.id===row.channel)?.name || "Channel "+row.channel;
  const zone = row.zone?.trim();
  return zone && name.trim().toLowerCase() !== zone.toLowerCase() ? name+" · "+zone : name;
}
function eventList(rows,compact=false,citations=false) {
  if (!rows.length) return empty(compact ? "No saved events yet":"No matching events");
  const list = document.createDocumentFragment();
  for (const row of rows) {
    const b = button("",()=>review(row),"event");
    const urgent = ["fall","obstruction","offline","removed","unusual"].includes(row.kind);
    const vehicle = ["car","motorcycle","bicycle","truck"].includes(row.label);
    const symbol = el("i","symbol"+(urgent?" attention":vehicle?" secondary":""));
    symbol.append(icon(urgent?"alert":vehicle?"car":row.label==="person"?"person":row.label==="camera"?"camera":"entry"));
    const copy = el("span","copy");
    const subtitle = (citations ? "#"+row.id+" · " : "")+describe(row);
    copy.append(el("span","",titleOf(row)), el("small","",subtitle));
    const assets = el("span","media");
    if (row.photo) assets.append(icon("photo"));
    if (row.clip) assets.append(icon("camera"));
    const when = el("time","",compact ? row.when.slice(5) : row.when);
    const next = el("i");
    next.append(icon("next"));
    b.append(symbol,copy,assets,when,next);
    list.append(b);
  }
  return list;
}
async function events(compact,skip=0) {
  const list = $(compact?"recent-items":"event-items");
  const token = jobs[list.id] = Symbol();
  const version = session;
  const params = new URLSearchParams({
    channel:compact?0:$("event-camera").value || 0, kind:compact?"":$("kind").value,
    q:compact?"":$("query").value.trim(), limit:compact?6:20, offset:skip
  });
  if (!compact) {
    $("prev").disabled = $("next").disabled = true;
    list.replaceChildren(empty("Loading events…"));
  }
  try {
    const result = await request("events?"+params);
    if (jobs[list.id] !== token) return;
    if (!compact) {
      offset = skip;
      $("page").textContent = "Page "+(1+offset/20);
      $("prev").disabled = !skip;
      $("next").disabled = !result.more;
    } else if (list.matches(":focus-within")) return;
    list.replaceChildren(eventList(result.events,compact));
  } catch (err) {
    if (version===session && token===jobs[list.id]) list.replaceChildren(empty(err.message,"alert"));
  }
}
$("filter").onsubmit = e => {e.preventDefault();events(false);};
$("filter").onreset = () => {if (online()) setTimeout(()=>events(false),0);};
$("event-camera").onchange = $("kind").onchange = () => events(false);
$("prev").onclick = () => events(false,Math.max(0,offset-20));
$("next").onclick = () => events(false,offset+20);
$("reload").onclick = () => events(false);

function clearMedia() {
  if (focus) clearFeed(focus);
  focus = null;
  current = null;
  clearInterval(player);
  player = null;
  $("stage").replaceChildren();
  $("toolbar").replaceChildren();
  $("analysis").replaceChildren();
}
function closeViewer() {
  modal++;
  clearMedia();
  if ($("viewer").open) $("viewer").close();
}
function showViewer(title,context) {
  closeViewer();
  $("media-title").textContent = title;
  $("media-context").textContent = context;
  $("viewer").showModal();
}
$("viewer").oncancel = e => { e.preventDefault();closeViewer(); };
$("close").onclick = closeViewer;
function review(row) {
  if (!state) {
    warning("Reconnect to the viewer to review this event.");
    return;
  }
  showViewer(titleOf(row),describe(row)+" · "+row.when+" · #"+row.id);
  const version = modal;
  const photo = button("Snapshot",()=>choose("photo"));
  const video = button("Play clip",()=>choose("clip"));
  const analyze = button("Analyze event",()=>analyzeEvent(row,analyze),"primary");
  const bar = $("toolbar");
  if (row.photo) bar.append(photo);
  if (row.clip) bar.append(video);
  bar.append(analyze);
  function choose(kind) {
    clearInterval(player);
    current = Symbol();
    const token = current;
    bar.querySelector(".player")?.remove();
    photo.setAttribute("aria-pressed",String(kind==="photo"));
    video.setAttribute("aria-pressed",String(kind==="clip"));
    $("stage").replaceChildren(empty("Loading media…","camera"));
    if (kind === "clip") {
      playClip(row,version,token);
      return;
    }
    const img = new Image();
    img.alt = "Snapshot from event "+row.id;
    img.onload = () => {if (version === modal && current===token) $("stage").replaceChildren(img);};
    img.onerror = () => {if (version === modal && current===token) $("stage").replaceChildren(empty("Snapshot unavailable","alert"));};
    img.src = "/api/photo/"+row.id;
  }
  if (row.photo) choose("photo");
  else if (row.clip) choose("clip");
  else $("stage").replaceChildren(empty("No saved media available","camera"));
}
async function playClip(row,version,token) {
  try {
    const result = await request("clip/"+row.id);
    if (version!==modal || current!==token) return;
    const frames = result.frames;
    if (!frames?.length) throw Error("Clip unavailable");
    const fps = result.fps || 4;
    const image = el("img");
    image.alt = "Clip from event "+row.id;
    const controls = el("div","player");
    const seek = el("input");
    seek.type="range";
    seek.min="0";
    seek.max=String(frames.length-1);
    seek.value="0";
    seek.setAttribute("aria-label","Seek clip");
    const timer = el("span");
    let index=0, playing=false;
    function draw() {
      image.src = "data:image/jpeg;base64,"+frames[index];
      seek.value = String(index);
      timer.textContent = (index/fps).toFixed(1)+" / "+(frames.length/fps).toFixed(1)+" s";
    }
    function pause() {
      clearInterval(player);
      playing = false;
      toggle.textContent = index === frames.length-1 ? "Replay":"Play";
    }
    function start() {
      if (index === frames.length-1) index=0;
      draw();
      playing = true;
      toggle.textContent = "Pause";
      player=setInterval(()=>{
        if (index >= frames.length-1) return pause();
        index++;
        draw();
      },1000/fps);
    }
    const toggle = button("Play",()=>playing ? pause():start());
    seek.oninput = () => {index=Number(seek.value); pause(); draw();};
    controls.append(toggle,seek,timer);
    $("toolbar").append(controls);
    $("stage").replaceChildren(image);
    start();
  } catch (err) {
    if (version===modal && current===token) $("stage").replaceChildren(empty(err.message,"alert"));
  }
}
function explanation(node,text,mode) {
  node.replaceChildren(el("span","chip",mode),el("p","",text));
}
async function analyzeEvent(row,control) {
  const version = modal;
  control.disabled=true;
  $("analysis").textContent = "Reviewing this event…";
  try {
    const result = await request("analyze",{id:row.id});
    if (version===modal) explanation($("analysis"),result.description,result.mode);
  } catch (err) {
    if (version===modal) $("analysis").textContent=err.message;
  } finally { control.disabled=false; }
}
for (const b of all(".examples button")) b.onclick = () => {
  $("question").value=b.textContent;
  $("question").focus();
};
$("ask").onsubmit = async e => {
  e.preventDefault();
  const query = $("question").value.trim();
  if (!query) return;
  const version = session;
  const submit = $("ask").querySelector("button");
  submit.disabled = true;
  $("answer").className="panel padded";
  $("answer").textContent="Searching saved events…";
  $("matches").replaceChildren();
  try {
    const response = await request("search",{query});
    if (version!==session) return;
    explanation($("answer"),response.answer,response.mode);
    const list=el("div","panel");
    list.append(eventList(response.events,false,true));
    $("matches").append(el("h2","","Related events"),list);
  } catch (err) {
    if (version===session) $("answer").textContent=err.message;
  } finally { submit.disabled=false; }
};
function metrics(entries) {
  const group=el("div","metrics");
  for (const [title,value] of entries) {
    const item=el("article","panel metric");
    item.append(el("span","",title),el("strong","",value ?? "—"));
    group.append(item);
  }
  return group;
}
function chart({bars,labels}) {
  const panel=el("div","panel padded");
  panel.append(el("h2","","Saved alerts"),el("p","","Counts by "+(bars.length===24?"local hour":"day")));
  const max=Math.max(1,...bars);
  const narrow=window.innerWidth<700;
  const width=narrow ? 480 : 1080;
  const height=narrow ? 215 : 240;
  const step=(width-58)/bars.length;
  const area=svg("svg", {viewBox:"0 0 "+width+" "+(height+72), class:"chart", role:"img",
    "aria-label":bars.map((n,i)=>labels[i]+" — "+n).join(", ")});
  function tick(x,y,label,anchor="middle") {
    const t=svg("text",{x,y,"text-anchor":anchor,fill:"#a9bcc9","font-size":narrow?16:14});
    t.textContent=label;
    area.append(t);
  }
  const divisions=Math.min(4,max);
  const scale=Math.ceil(max/divisions)*divisions;
  for (let i=0;i<=divisions;i++) {
    const y=height+24-i*height/divisions;
    area.append(svg("path",{d:"M45 "+y+"H"+width,stroke:"#30404b"}));
    tick(37,y+5,scale*i/divisions,"end");
  }
  bars.forEach((n,i)=>{
    const x=50+step*(i+.5);
    const h=height*n/scale;
    const bar=svg("rect",{x:x-step*.32,y:height+24-Math.max(h,2),width:step*.64,height:Math.max(h,2),rx:3,fill:n?"#7aefca":"#536673"});
    const tip=svg("title",{});
    tip.textContent = labels[i]+" · "+n+" alerts";
    bar.append(tip);
    area.append(bar);
    if (i%Math.ceil(bars.length/(narrow?6:14))===0) tick(x,height+52,labels[i]);
    if (n && step>48) tick(x,height+15-h,n);
  });
  panel.append(area);
  return panel;
}
async function stats() {
  const token=jobs.stats=Symbol(), version=session;
  const params=new URLSearchParams({channel:$("stats-camera").value || 0,days:$("period").value});
  try {
    const data=await request("stats?"+params);
    if (jobs.stats!==token || version!==session) return;
    $("stats-area").replaceChildren(
      metrics([["Person alerts",data.people],["Vehicle alerts",data.vehicles],["Other alerts",data.other],["Peak hour",data.peak]]),
      chart(data),el("h2","","System resources"),metrics(Object.entries(data.resources)));
  } catch(err) {
    if (jobs.stats===token && version===session) $("stats-area").replaceChildren(empty(err.message,"alert"));
  }
}
$("period").onchange=stats;
$("stats-camera").onchange=stats;

function canFilter() {
  return Boolean(state?.live && state.detection);
}
function settings() {
  const enabled = canFilter();
  for (const id of [...fields,"confidence"]) $(id).disabled = !enabled;
  $("preferences").querySelector("button").disabled = !enabled || applying;
  $("filter-help").textContent = enabled
    ? "Choose which detections to keep across all cameras."
    : "To enable these filters, start the live viewer in Terminal with --web --detect.";
  if (!enabled) $("applied").textContent = "";
  if (!state) {
    $("details").replaceChildren(el("p","","Viewer disconnected."));
    return;
  }
  if (!dirty) {
    for (const key of fields) $(key).checked=!!state.settings[key];
    $("confidence").value=state.settings.confidence;
    $("threshold").textContent=state.settings.confidence+"%";
  }
  const rows=[["Live viewer",state.live?"Running":"Stopped"],["Detection",enabled?"On":"Off"],
    ["Recording",state.recording?"Active":"Off"],["Event capture",state.saving?"Armed":"Off"],
    ["Vision model",state.model || "Not configured"],...state.cameras.map(c=>[c.name,c.ai || c.status])];
  $("details").replaceChildren(...rows.map(([name,value])=>{
    const item=el("div","detail");
    item.append(el("span","",name),el("b","",value));
    return item;
  }));
}
$("preferences").oninput=()=>{
  dirty=true;
  $("threshold").textContent=$("confidence").value+"%";
  $("applied").textContent="";
};
$("preferences").onsubmit=async event=>{
  event.preventDefault();
  if (!canFilter() || applying) return;
  applying=true;
  const version=session;
  const submit=event.currentTarget.querySelector("button");
  submit.disabled=true;
  $("applied").textContent="Applying…";
  const changes={confidence:Number($("confidence").value)};
  for (const key of fields) changes[key]=$(key).checked;
  try {
    await request("settings",changes);
    if (version!==session) return;
    dirty=false;
    if (state) state.settings=changes;
    $("applied").textContent="Changes applied.";
  } catch(err) {
    if (version===session) $("applied").textContent=err.message;
  } finally {
    applying=false;
    submit.disabled=!canFilter();
  }
};

function clock() {
  const now=new Date();
  $("time").textContent=now.toLocaleTimeString([],{hour12:false});
  $("date").textContent=now.toLocaleDateString([],{weekday:"short",month:"short",day:"numeric"});
}
// Only physical browser input extends the idle window. Polling and video do not.
function idleExpired() {
  if (!online() || Date.now()-lastInput < idleLimit) return false;
  lock();
  $("login-error").textContent = "Signed out after 15 minutes of inactivity.";
  request("logout",{}).catch(()=>{
    if (!online()) $("login-error").textContent = "Dashboard locked. Close this tab and stop the viewer to end the server session.";
  });
  return true;
}
for (const name of ["pointerdown","pointermove","keydown","wheel","touchstart"]) {
  document.addEventListener(name,e=>{
    if (e.isTrusted && !document.hidden && !idleExpired()) lastInput = Date.now();
  },{capture:true,passive:true});
}
setInterval(idleExpired,1000);
document.addEventListener("visibilitychange",()=>{
  if (idleExpired()) return;
  if (document.hidden) {
    for (const card of cards.values()) unavailable(card,"Waiting for camera");
    if (focus) unavailable(focus,"Waiting for camera");
  } else if (online()) check();
});
setInterval(()=>{if (online()&&!document.hidden) check();},2400);
setInterval(()=>{
  if (!online()||document.hidden) return;
  if (page==="live"&&!focus) events(true);
  if (page==="analytics") stats();
},8000);
setInterval(clock,1000);
clock();
check();
