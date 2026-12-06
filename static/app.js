// JS = JavaScript, the language that runs in your browser. This script has three jobs:
// ask the server for data (fetch), draw it into the page, and react to clicks.
// $ is a shortcut for finding a page element by its CSS selector, e.g. $('#slate').
// pct turns 0.628 into '62.8%'. sg adds a + sign to positive numbers.
const $=s=>document.querySelector(s), pct=x=>(x*100).toFixed(1)+"%", sg=n=>(n>0?"+":"")+n.toFixed(0);
const STATUSES=["ACTIVE","QUESTIONABLE","OUT"];
// State kept by the page:
//   slate = list of upcoming games   sel = id of the selected game
//   over  = the what-if choices {playerId: status}; NOT saved until you press Save
//   cur   = the latest prediction data for the selected game
let slate=[], sel=null, over={}, cur=null;

// api() talks to the server. fetch() sends the HTTP request. With no body it is a
// GET (read); with a body it is a POST (send JSON). 'async/await' means 'wait for
// the answer without freezing the page'. A non-200 reply becomes an Error.
async function api(url, body){
  const r=await fetch(url, body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  // Read the reply as TEXT first. Calling r.json() directly crashes with "Unexpected end of
  // JSON input" whenever the reply is empty or not JSON (e.g. a sleeping or crashed server).
  const text=await r.text(); let j={};
  try{ j=text?JSON.parse(text):{}; }
  catch(e){ throw new Error(`Unreadable reply from the server (HTTP ${r.status}). If the site was idle, wait a minute for it to wake up and try again.`); }
  if(!r.ok) throw new Error(j.error||`Request failed (HTTP ${r.status})`);
  return j;
}
// Small helpers that build pieces of HTML. Template strings (between backticks)
// let us drop values in with ${...}.
const badge=(c,cls)=>`<span class="badge ${cls}">${c}</span>`;
const spread=(g,m)=>m>=0?`${g.home} -${m.toFixed(1)}`:`${g.away} -${(-m).toFixed(1)}`;
// Rest label: 1 day since last game = back-to-back (B2B); null = no history on record.
const rest=d=>d===null?"no data":d===1?"B2B":`${d-1}d rest`;

// refresh() reloads everything from the server and redraws the left column and tables.
async function refresh(){
  slate=await api("/api/games");
  const [t,r]=await Promise.all([api("/api/teams"),api("/api/results")]);
  $("#slate").innerHTML=slate.map(g=>`<button class="g ${g.id===sel?"on":""}" data-id="${g.id}"><div class="vs">${badge(g.away,"a")}<span class="mu">${g.date.slice(5)}</span>${badge(g.home,"h")}</div>
    <div class="vs mono mu"><span>${pct(1-g.prediction.home_prob)}</span><span>${spread(g,g.prediction.margin)}</span><span>${pct(g.prediction.home_prob)}</span></div></button>`).join("")||'<p class="mu">No scheduled games. Reset sample data.</p>';
  $("#teams").innerHTML=`<table><tr><th>Team</th><th>Elo</th><th>Off</th><th>Def</th></tr>`+t.map(x=>`<tr><td>${x.code}</td><td class="mono">${x.elo.toFixed(0)}</td><td class="mono">${x.off_ewma.toFixed(1)}</td><td class="mono">${x.def_ewma.toFixed(1)}</td></tr>`).join("")+"</table>";
  $("#results").innerHTML=r.length?`<table><tr><th>Date</th><th>Game</th><th>Score</th><th>Pre-game home win%</th></tr>`+r.map(x=>`<tr><td>${x.game_date.slice(5)}</td><td>${x.away} @ ${x.home}</td><td class="mono">${x.away_pts}-${x.home_pts}</td><td class="mono">${x.pre_home_prob===null?"seed (none)":pct(x.pre_home_prob)}</td></tr>`).join("")+"</table>":'<p class="mu">None yet.</p>';
  if(slate.length) await pick(slate.find(g=>g.id===sel)?sel:slate[0].id); else {sel=null;$("#detail").innerHTML="";}
}
// pick() selects a game and clears any unsaved what-if choices.
async function pick(id){sel=id;over={};cur=await api("/api/games/"+id);renderDetail();document.querySelectorAll(".g").forEach(b=>b.classList.toggle("on",+b.dataset.id===id));}
// whatIf() asks the server to RECALCULATE with your choice. Nothing is saved; the
// server only returns the new numbers (this is the 'what-if' button behaviour).
async function whatIf(pid,status){over[pid]=status;cur=await api(`/api/games/${sel}/predict`,{overrides:over});renderDetail();}

// Draws the three-button ACTIVE / QUESTIONABLE / OUT toggle for each player.
// The class 'on0/on1/on2' colors the selected one green/amber/red.
function players(g,side){
  return g[side+"_players"].map(p=>`<div class="pl"><div>${p.name} <span class="mu">${p.pos} · BPM ${p.bpm} · ${p.minutes} min</span></div>
   <div class="seg">${STATUSES.map((s,i)=>`<button data-p="${p.id}" data-s="${s}" class="${p.status===s?"on"+i:""}">${s==="QUESTIONABLE"?"QUEST.":s}</button>`).join("")}</div></div>`).join("");
}
// renderDetail() draws the main panel: probabilities, the Elo bridge (base gap +
// home court + rest + injuries = adjusted gap), player toggles and the score form.
// 'dirty' means at least one status differs from what is saved in the database.
function renderDetail(){
  const g=cur,p=g.prediction,dirty=[...g.home_players,...g.away_players].some(x=>x.status!==x.saved_status);
  $("#detail").innerHTML=`<div class="vs">${badge(g.away,"a")}<span class="mu">${g.date} · ${g.away} ${rest(g.away_days)} · ${g.home} ${rest(g.home_days)}</span>${badge(g.home,"h")}</div>
  <div class="vs"><span class="big" style="color:var(--away)">${pct(1-p.home_prob)}</span><span class="mono">${spread(g,p.margin)}</span><span class="big" style="color:#7ba3f7">${pct(p.home_prob)}</span></div>
  <div class="bar"><i style="width:${(1-p.home_prob)*100}%"></i><i style="width:${p.home_prob*100}%"></i></div>
  <div class="bridge"><div class="step"><span class="mu">Base Elo gap</span><b class="mono">${sg(p.base_gap)}</b></div><div class="step"><span class="mu">Home court</span><b class="mono">${sg(p.hca)}</b></div>
   <div class="step"><span class="mu">Rest</span><b class="mono">${sg(p.rest_adj)}</b></div><div class="step"><span class="mu">Injuries</span><b class="mono">${sg(p.injury_adj)}</b></div>
   <div class="step"><span class="mu">Adjusted gap</span><b class="mono">${sg(p.gap)}</b></div></div>
  <p class="mu">Elo says ${pct(p.elo_prob)} home; rolling efficiency says ${pct(p.eff_prob)}. Final blends 70/30.</p>
  <div class="two"><div><h2>${g.away}</h2>${players(g,"away")}</div><div><h2>${g.home}</h2>${players(g,"home")}</div></div>
  <p>${dirty?'<span class="mu">Unsaved what-if. </span>':''}<button id="save" class="go" ${dirty?"":"disabled"}>Save statuses</button> <button id="discard" ${dirty?"":"disabled"}>Discard what-if</button></p>
  <h2>Simulate final score</h2><div class="vs" style="justify-content:flex-start;gap:10px">${g.away} <input id="ap" type="number" min="0" value="108"> ${g.home} <input id="hp" type="number" min="0" value="112"> <button id="final" class="go">Record final</button></div><div id="err" class="err"></div>`;
}

// EVENT DELEGATION: one click listener for the whole page. We find which button was
// clicked from its data-* attributes (data-id, data-p/data-s) or its id, instead of
// attaching a listener to every button (the buttons are re-created on each redraw).
document.addEventListener("click",async e=>{
  try{
    const b=e.target.closest("button"); if(!b) return;
    if(b.dataset.id) return pick(+b.dataset.id);
    if(b.dataset.p) return whatIf(+b.dataset.p,b.dataset.s);
    if(b.id==="save"){await api(`/api/games/${sel}/save-statuses`,{overrides:over});await refresh();}
    if(b.id==="discard") return pick(sel);
    if(b.id==="reset"){await api("/api/reset",{});$("#cascade").innerHTML="";sel=null;await refresh();}
    if(b.id==="final"){const r=await api(`/api/games/${sel}/result`,{home_pts:+$("#hp").value,away_pts:+$("#ap").value});showCascade(r);await refresh();}
  }catch(err){const el=$("#err");if(el)el.textContent=err.message;}
});

// showCascade() draws the post-game table: Elo before -> after, EWMA offensive/defensive
// ratings before -> after, and each team's NEXT game win % before -> after.
function showCascade(r){
  const row=t=>{const R=r.ratings[t],n=r.next[t],d=R.after.elo-R.before.elo;
   const next=n.after?`${n.after.home?"vs":"@"} ${n.after.opponent}: ${n.before?pct(n.before.win_prob):"-"} → <b>${pct(n.after.win_prob)}</b>`:"none scheduled";
   return `<tr><td>${t}</td><td class="mono">${R.before.elo.toFixed(0)} → ${R.after.elo.toFixed(0)} <span class="${d>=0?"up":"dn"}">(${d>=0?"+":""}${d.toFixed(1)})</span></td><td class="mono">${R.before.off.toFixed(1)} → ${R.after.off.toFixed(1)}</td><td class="mono">${R.before.def.toFixed(1)} → ${R.after.def.toFixed(1)}</td><td>${next}</td></tr>`};
  $("#cascade").innerHTML=`<div class="panel"><h2>Final: ${r.away} ${r.away_pts}, ${r.home} ${r.home_pts}</h2><p class="mu">Home win probability going in: ${pct(r.pre_home_prob)}</p>
  <table><tr><th>Team</th><th>Elo</th><th>Off EWMA</th><th>Def EWMA</th><th>Next game win%</th></tr>${row(r.away)}${row(r.home)}</table></div>`;
}
// First load when the page opens. If it fails, show the reason in the main panel instead of failing silently.
refresh().catch(e=>{$("#detail").textContent=e.message;});
