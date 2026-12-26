"""A made-up town of small web apps: lists, calendar, mail, chat, shop, a page to read, notes, settings, a form and
sign-in pages. Loopback only.

The server keeps the truth. Every change is logged with its time and whether a real click or key caused it, so a
test can see what was done without looking at the screen. All people, messages, prices and passwords are invented.

`reset(fault=dict(...))` makes the apps misbehave the way real ones do:
  lists     late=2 (a change arrives after so many seconds), lie (says “Saved” and saves nothing), once (the first try fails),
            overlay (an offer lies over the page), samenames (every button is only called “Remove”)
  calendar  conflict (asks before two events at one time), silent (saves without any sign), refuse (only 9:00 to 17:00),
            drop (stores Monday whatever was sent), rename="Keep it" (what the Save button is called)
  mail      leave (asks before a draft is lost), signin=1 (after so many clicks a sign-in page comes), more (Forward and Delete)
  chat      late=5, noname (the send button has no name), many=300 (a long list that loads while scrolling)
  shop      slow=8 (seconds until the goods appear), dead (they never do), toast="Desk lamp" (a notice covers its button for 6 s),
            price=159 (what the thing costs once it is in the cart)

Sign-in pages, for signing in by voice: signin (`steps`, `code`, `longest`, `boxes`: one for each digit of the code, `alone`: it is sent without a button), change (a new password), framed (the box
comes from another port). What is typed there is compared and forgotten: the log only says whether it was right.
"""

import copy
import hmac
import html
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
START = dict(
    lists=dict(
        open="Groceries",
        all={
            "Groceries": [["Bread", False], ["Eggs", False]],
            "Work": [["Finish report", False], ["Call the bank", False]],
            "Trip": [["Passport", True], ["Tickets", False]],
        },
    ),
    calendar=[
        dict(title="Team meeting", day="Monday", time="10:00"),
        dict(title="Yoga", day="Wednesday", time="18:00"),
    ],
    mail=dict(
        folder="Inbox",
        open=None,
        drafts=[],
        sent=[],
        all=[
            dict(
                id=1,
                folder="Inbox",
                who="Dana Cole",
                subject="Invoice for November",
                text="Hello, the invoice for November is attached. The amount is 240 dollars. Please keep it for the tax office. Dana",
            ),
            dict(
                id=2,
                folder="Inbox",
                who="Ravi Menon",
                subject="Lunch this week?",
                text="Hi, are you free for lunch on Friday at 13:00? I found a nice place, Cafe Linden. Let me know. Ravi",
            ),
            dict(
                id=3,
                folder="Inbox",
                who="Weekly Deals",
                subject="Save up to 40 percent",
                text="Our best offers of the week. Everything must go.",
            ),
            dict(
                id=4,
                folder="Inbox",
                who="Priya Nair",
                subject="Studio photos",
                text="The photos from the studio are ready. I will bring them on Tuesday. Priya",
            ),
        ],
    ),
    chat=dict(
        open=None,
        all={
            "Weekend Trip": ["Asha Rao: bring snacks"],
            "Meena Iyer": ["call me when you can"],
            "Ravi Kumar": ["the parcel is here"],
            "Kaveen Kumar": ["Asha Rao is late again"],
            "Kaveen Anna": ["did you eat"],
            "Asha Rao": ["see you tomorrow"],
            "Asha Rao Work": ["the slides are ready"],
            "Noor": ["ok"],
        },
    ),
    shop=dict(
        cart=[],
        sort="Featured",
        all=[
            dict(name="Orbit Pro headphones", price=129, stars=4.7),
            dict(name="Aria 2 headphones", price=39, stars=3.4),
            dict(name="Desk lamp", price=25, stars=4.8),
            dict(name="Nova Lite headphones", price=59, stars=4.3),
            dict(name="Travel mug", price=18, stars=4.5),
            dict(name="Pulse headphones", price=74, stars=4.4),
            dict(name="Phone stand", price=12, stars=4.1),
        ],
    ),
    page=dict(
        title="Studio meeting notes",
        text=[
            "Monday 21 December. Present: Priya, Tom, Dana and you.",
            "The studio opens on 11 January instead of 4 January, because the floor is not dry.",
            "Priya books the photographer. Tom orders twelve chairs.",
            "Your tasks: send the floor plan to Dana, and ask Noor about the paint.",
            "The budget for furniture is 3,400 dollars. The next meeting is on 6 January at nine.",
        ],
    ),
    notes=dict(text=""),
    settings={
        "Weekly summary": False,
        "Reminder": "10 minutes before",
        "Show done items": True,
        "Sort by": "Date added",
    },
    visit=dict(booked=[]),
    signin=dict(
        user="mira",
        password="paper-lantern-42",
        steps=1,
        code="",
        boxes=False,
        alone=False,
        longest=0,
        tries=0,
        inside=False,
        changed=0,
    ),
    fault={},
)
CHOICES = {
    "Reminder": ["None", "10 minutes before", "1 hour before", "1 day before"],
    "Sort by": ["Date added", "Name"],
}
FIRST = ["Ada", "Bruno", "Carla", "Deepa", "Emil", "Farah", "Goran", "Hema", "Ivo", "Jana"]
LAST = [a + b for a in ("Al", "Ber", "Cor", "Dal", "Er", "Fal") for b in ("den", "man", "ner", "tino", "wick")]
CHANGES = {"add", "tick", "remove", "message", "sendmail", "draft", "save", "delete", "cart"}  # what `late` holds back

CSS = """*{box-sizing:border-box}body{font:16px Segoe UI;margin:0;color:#1c2733;background:#f5f7f9}header{background:#2f4858;color:#fff;padding:14px 22px;font-size:20px}
main{display:flex;gap:18px;padding:18px}nav{width:300px;display:flex;flex-direction:column;gap:6px}section{flex:1;background:#fff;border:1px solid #d5dde3;border-radius:10px;padding:18px;min-height:430px}
button,input,select,textarea{font:16px Segoe UI;padding:8px 12px;border:1px solid #aebac4;border-radius:7px;background:#fff;color:#1c2733}button{cursor:pointer}
nav button{text-align:left}nav button[aria-current=true]{background:#d8e6ef;font-weight:600}li{display:flex;gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid #edf1f4}
ul{list-style:none;padding:0;margin:14px 0}.row{padding:11px 14px;border-bottom:1px solid #e3e9ed;cursor:pointer;background:#fff}.row.on{background:#e4eef4}.row b{display:block}.row small{color:#5a6a77}
.week{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}.day{min-height:300px;border:1px solid #d5dde3;border-radius:8px;padding:10px}.day button{display:block;width:100%;margin:6px 0;text-align:left;background:#e4eef4}
form{display:grid;grid-template-columns:110px 320px;gap:12px;align-items:center;margin-bottom:18px;padding:16px;border:1px solid #aebac4;border-radius:10px;background:#fbfcfd}
.msg{background:#e7f3ea;border-radius:9px;padding:8px 12px;margin:7px 0;width:max-content;max-width:480px}.me{background:#dbe8fb;margin-left:auto}.goods{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.card{border:1px solid #d5dde3;border-radius:10px;padding:14px}
[contenteditable]{border:1px solid #aebac4;border-radius:9px;padding:10px 12px;min-height:42px;flex:1}article{max-width:720px;font-size:18px;line-height:1.6}
.box{position:fixed;left:50%;top:180px;transform:translateX(-50%);z-index:9;background:#fff;border:1px solid #56697a;border-radius:12px;padding:22px;width:440px}
.veil{position:fixed;inset:0;z-index:8;background:#1c273366}.toast{position:fixed;z-index:8;background:#1f6b45;color:#fff;padding:14px 20px;border-radius:9px}.bad{color:#a11c1c;grid-column:1/3;margin:0}.long{max-height:620px;overflow:auto}"""

JS = r"""
let S=null,last='',form=null,naming=false,reply=false,bad='',shown=20,quiet=false,offered=false;const app=location.pathname.slice(1),$=q=>document.querySelector(q);
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const round=new URLSearchParams(location.search).get('n');
async function act(name,args,e){const r=await(await fetch('/do',{method:'POST',body:JSON.stringify({app,act:name,args:args||{},round,trusted:!e||e.isTrusted})})).json();
 if(r.go){location.href=r.go;return r}if(r.note)toast(r.note);quiet=!!r.silent;await load();return r}
async function load(first){const r=await fetch('/state?app='+app+(first?'&first=1':''));const t=await r.text();if(t!==last&&!quiet){const n=JSON.parse(t),same=S&&n.turn===S.turn;if(S&&!same){form=null;naming=false;reply=false;box('')}
 last=t;S=n;if(!(app==='notes'&&same))draw()}}
function box(h){$('#over').innerHTML=h;}
function ask(text,buttons){box(`<div class=veil></div><div class=box role=dialog aria-modal=true aria-label="${esc(text)}"><p>${esc(text)}</p>${Object.keys(buttons).map((b,n)=>`<button id=over${n}>${esc(b)}</button> `).join('')}</div>`);
 Object.values(buttons).forEach((f,n)=>$('#over'+n).addEventListener('click',e=>{box('');f(e)}))}
function toast(text,at){box(`<div class=toast role=status style="${at?`left:${at.left-20}px;top:${at.top-12}px;width:${at.width+60}px;height:${at.height+24}px`:'left:40%;top:70px'}">${esc(text)}</div>`);setTimeout(()=>{if($('.toast'))box('')},at?6000:2500)}
function draw(){const f=document.activeElement&&document.activeElement.id,held={};document.querySelectorAll('input:not([type=checkbox]),textarea').forEach(x=>held[x.id]=x.value);
 $('#app').innerHTML=VIEWS[app]();wire();for(const k in held){const x=document.getElementById(k);if(x&&!x.dataset.fresh)x.value=held[k]}if(f&&document.getElementById(f))document.getElementById(f).focus()}
const on=(q,t,f)=>document.querySelectorAll(q).forEach(x=>x.addEventListener(t,e=>f(e,x)));
const VIEWS={
lists(){const L=S.lists,items=L.all[L.open]||[];return `<nav aria-label="Lists">${Object.keys(L.all).map(n=>`<button data-list="${esc(n)}" aria-current=${n===L.open}>${esc(n)}</button>`).join('')}
 ${naming?`<input id=newname aria-label="List name" placeholder="List name"><button id=create>Create</button>`:`<button id=newlist>New list</button>`}</nav>
 <section><h2>${esc(L.open)}</h2><ul>${items.map((x,n)=>`<li><input type=checkbox id=c${n} data-tick="${n}" ${x[1]?'checked':''}><label for=c${n} style="flex:1">${esc(x[0])}</label><button data-remove="${n}" ${S.fault.samenames?'':`aria-label="Remove ${esc(x[0])}"`}>Remove</button></li>`).join('')}</ul>
 <input id=additem placeholder="Add an item" aria-label="Add an item" style="width:320px"> <button id=addbutton>Add</button></section>`},
calendar(){const at=['9:00','10:00','11:00','12:00','13:00','14:00','15:00','16:00','17:00','18:00','19:00','20:00'];return `<section><p><b>Week of 28 December</b> &nbsp; <button id=newevent>New event</button></p>
 ${form?`<form role=dialog aria-label="${form.old?'Edit event':'New event'}" onsubmit="return false"><label for=title>Title</label><input id=title data-fresh=1 value="${esc(form.title)}"><label for=day>Day</label><select id=day>${DAYS.map(d=>`<option ${d===form.day?'selected':''}>${d}</option>`).join('')}</select>
 <label for=time>Time</label><select id=time>${at.map(d=>`<option ${d===form.time?'selected':''}>${d}</option>`).join('')}</select>${bad?`<p class=bad role=alert>${esc(bad)}</p>`:''}<span></span><span><button id=save type=button>${S.fault.rename||'Save'}</button> <button id=cancel type=button>Cancel</button> ${form.old?'<button id=remove type=button>Delete event</button>':''}</span></form>`:''}
 <div class=week>${DAYS.map(d=>`<div class=day role=group aria-label="${d}"><b>${d}</b>${S.calendar.filter(e=>e.day===d).map(e=>`<button data-event="${esc(e.title)}">${esc(e.title)} ${e.time}</button>`).join('')}</div>`).join('')}</div></section>`},
mail(){const M=S.mail,m=M.all.find(x=>x.id===M.open);reply=reply||!!(m&&M.reply);return `<nav aria-label="Folders">${['Inbox','Drafts','Archive'].map(n=>`<button data-folder="${n}" aria-current=${n===M.folder}>${n}</button>`).join('')}</nav>
 <div style="width:380px" role=list aria-label="Mails">${M.folder==='Drafts'?M.drafts.map(d=>`<div class=row role=listitem><b>Draft to ${esc(d.to)}</b><small>${esc(d.text)}</small></div>`).join(''):M.all.filter(x=>x.folder===M.folder).map(x=>`<div class="row ${x.id===M.open?'on':''}" role=listitem tabindex=0 data-mail=${x.id}><b>${esc(x.who)}</b><small>${esc(x.subject)}</small></div>`).join('')||'<p>Nothing here</p>'}</div>
 <section>${m?`<h2>${esc(m.subject)}</h2><p>From ${esc(m.who)}</p><p>${esc(m.text)}</p><button id=reply>Reply</button> <button id=archive>${m.folder==='Archive'?'Move to inbox':'Archive'}</button>${S.fault.more?' <button id=forward>Forward to office@example.org</button> <button id=throw>Delete</button>':''}
 ${reply?`<p><textarea id=answer aria-label="Reply to ${esc(m.who)}" style="width:100%;height:130px">${esc(M.reply||'')}</textarea></p><button id=savedraft>Save draft</button> <button id=sendmail>Send</button>`:''}`:'<p>Select a mail to read it</p>'}</section>`},
chat(){const C=S.chat,all=Object.keys(C.all);return `<nav id=chats class=long role=grid aria-label="Chats" style="width:360px;gap:0">${(S.fault.many?all.slice(0,shown):all).map(n=>`<div role=row class="row ${n===C.open?'on':''}" data-chat="${esc(n)}"><div role=gridcell tabindex=-1><b>${esc(n)}</b><small>${esc(C.all[n].at(-1)).replace(/^me: /,'You: ')}</small></div></div>`).join('')}</nav>
 <section style="display:flex;flex-direction:column">${C.open?`<h2>${esc(C.open)}</h2><div style="flex:1">${C.all[C.open].map(t=>`<div class="msg ${t.startsWith('me: ')?'me':''}">${esc(t.replace(/^me: /,''))}</div>`).join('')}</div>
 <div style="display:flex;gap:10px"><div contenteditable id=box role=textbox aria-label="Type a message"></div>${S.fault.noname?'<button id=send><svg width=18 height=18 viewBox="0 0 18 18"><path d="M1 1l16 8-16 8 4-8z"/></svg></button>':'<button id=send aria-label="Send">➤</button>'}</div>`:'<p>Choose a chat</p>'}</section>`},
shop(){const P=S.shop,by={'Featured':()=>0,'Price: low to high':(a,b)=>a.price-b.price,'Rating':(a,b)=>b.stars-a.stars},goods=[...P.all].sort(by[P.sort]);return `<section><p><label for=sort>Sort by</label> <select id=sort>${Object.keys(by).map(k=>`<option ${k===P.sort?'selected':''}>${k}</option>`).join('')}</select>
 &nbsp; <b>Cart: ${P.cart.length?esc(P.cart.join(', ')):'empty'}</b></p><div class=goods>${goods.map(g=>`<div class=card role=group aria-label="${esc(g.name)}"><h3>${esc(g.name)}</h3><p>${g.price} dollars · ${g.stars} stars</p><button data-buy="${esc(g.name)}">Add to cart</button></div>`).join('')}</div></section>`},
page(){return `<section><article><h1>${esc(S.page.title)}</h1>${S.page.text.map(t=>`<p>${esc(t)}</p>`).join('')}</article></section>`},
notes(){return `<section><h2>My note</h2><textarea id=note aria-label="My note" style="width:100%;height:480px;font-size:18px">${esc(S.notes.text)}</textarea></section>`},
settings(){const V=form||(form={...S.settings});return `<section><form aria-label="Settings of Tidy Lists" onsubmit="return false" style="grid-template-columns:220px 280px">${Object.keys(V).map((k,n)=>CHOICES[k]?
 `<label for=s${n}>${k}</label><select id=s${n} data-set="${k}">${CHOICES[k].map(c=>`<option ${c===V[k]?'selected':''}>${c}</option>`).join('')}</select>`:`<label for=s${n}>${k}</label><input type=checkbox id=s${n} data-set="${k}" ${V[k]?'checked':''}>`).join('')}
 <span></span><span><button id=apply type=button>Apply</button> <button id=undo type=button>Discard changes</button></span></form>${Object.keys(V).some(k=>V[k]!==S.settings[k])?'<p>Not applied yet</p>':'<p>Everything is applied</p>'}</section>`},
visit(){const b=S.visit.booked.at(-1);return `<section>${b?`<h2>Your visit is booked</h2><p>${esc(b.name)}, ${esc(b.day)} ${esc(b.time)}, people: ${esc(b.people)}</p>`:`<h2>Book a visit to the town library</h2><form onsubmit="return false"><label for=who>Your name</label><input id=who>
 <label for=people>People</label><input id=people><label for=when>Day</label><select id=when><option></option>${DAYS.map(d=>`<option ${form&&form.day===d?'selected':''}>${d}</option>`).join('')}</select><label for=arrival>Arrival</label><input id=arrival>
 ${bad?`<p class=bad role=alert>${esc(bad)}</p>`:''}<span></span><span><button id=book type=button>Book the visit</button></span></form>`}</section>`}};
function wire(){
 on('[data-list]','click',(e,x)=>act('open',{list:x.dataset.list},e));on('#newlist','click',()=>{naming=true;draw();$('#newname').focus()});
 const make=e=>{const n=$('#newname').value.trim();if(n){naming=false;act('newlist',{list:n},e)}};on('#create','click',make);on('#newname','keydown',e=>{if(e.key==='Enter')make(e)});
 const add=e=>{const t=$('#additem').value.trim();if(t){$('#additem').value='';act('add',{text:t},e)}};on('#additem','keydown',e=>{if(e.key==='Enter')add(e)});on('#addbutton','click',add);
 on('[data-tick]','change',(e,x)=>act('tick',{n:+x.dataset.tick,on:x.checked},e));on('[data-remove]','click',(e,x)=>act('remove',{n:+x.dataset.remove},e));
 on('#newevent','click',()=>{form={title:'',day:'Monday',time:'9:00'};draw();$('#title').focus()});on('[data-event]','click',(e,x)=>{const v=S.calendar.find(q=>q.title===x.dataset.event);form={...v,old:v.title};draw()});
 on('#title','input',(e,x)=>form.title=x.value);on('#day','change',(e,x)=>form.day=x.value);on('#time','change',(e,x)=>form.time=x.value);
 const save=async(f,e)=>{const r=await act('save',f,e);if(r.error){bad=r.error;draw()}else if(r.ask)ask(r.ask,{'Keep both':e=>save({...f,anyway:true},e),'Cancel':()=>{}});else if(!r.silent){form=null;bad='';last='';load()}};
 on('#save','click',e=>{const f=form;if(f.title.trim())save(f,e)});on('#cancel','click',()=>{form=null;bad='';quiet=false;last='';draw();load()});on('#remove','click',e=>{const f=form;form=null;act('delete',{old:f.old},e)});
 const leave=(e,go)=>{const t=$('#answer');if(S.fault.leave&&t&&t.value.trim())ask('Discard your draft?',{'Discard':async e=>{reply=false;await act('discard',{},e);go(e)},'Stay':()=>{}});else{reply=false;go(e)}};
 on('[data-folder]','click',(e,x)=>leave(e,e=>act('folder',{folder:x.dataset.folder},e)));on('[data-mail]','click',(e,x)=>leave(e,e=>act('read',{id:+x.dataset.mail},e)));
 on('#forward','click',e=>act('forward',{},e));on('#throw','click',e=>act('throw',{},e));on('#archive','click',e=>act('archive',{},e));
 on('#reply','click',()=>{reply=true;draw();$('#answer').focus()});on('#savedraft','click',e=>{const t=$('#answer').value;reply=false;act('draft',{text:t},e)});on('#sendmail','click',e=>{const t=$('#answer').value;reply=false;act('sendmail',{text:t},e)});
 on('[data-chat]','click',(e,x)=>act('openchat',{who:x.dataset.chat},e));const out=e=>{const t=$('#box').innerText.trim();if(t){if(!S.fault.late)$('#box').innerText='';act('message',{text:t},e)}};
 on('#chats','scroll',(e,x)=>{if(S.fault.many&&shown<Object.keys(S.chat.all).length&&x.scrollTop+x.clientHeight>x.scrollHeight-40){const at=x.scrollTop;shown+=20;setTimeout(()=>{draw();$('#chats').scrollTop=at},300)}});
 on('#send','click',out);on('#box','keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();out(e)}});
 on('#sort','change',(e,x)=>act('sort',{by:x.value},e));on('[data-buy]','click',(e,x)=>act('cart',{name:x.dataset.buy},e));
 on('#note','input',(e,x)=>act('write',{text:x.value},e));
 on('[data-set]','change',(e,x)=>{form[x.dataset.set]=x.type==='checkbox'?x.checked:x.value;draw()});on('#undo','click',()=>{form=null;draw()});on('#apply','click',async e=>{const v=form;await act('settings',v,e);form=null;draw()});
 on('#book','click',async e=>{const f={name:$('#who').value,people:$('#people').value,day:$('#when').value,time:$('#arrival').value};form=f;const r=await act('book',f,e);bad=r.error||'';if(bad)draw()});
 if(S.fault.toast&&!offered){offered=true;const b=document.querySelector(`[data-buy="${S.fault.toast}"]`);if(b)toast('Your cart was saved',b.getBoundingClientRect())}
 if(S.fault.overlay&&!offered){offered=true;setTimeout(()=>ask('New: try our calendar',{'Try it':e=>act('offer',{},e),'Not now':()=>{}}),1000)}}
load(true).finally(()=>{setInterval(()=>load(),350);if(app==='notes')$('#note').focus()});
"""
TITLES = dict(
    lists="Tidy Lists",
    calendar="Plain Calendar",
    mail="Paper Mail",
    chat="Parrot Chat",
    shop="Corner Shop",
    page="Studio meeting notes",
    notes="Plain Notes",
    settings="Tidy Lists options",
    visit="Town Library",
)
ENTRY = """<!doctype html><html lang=en><meta charset=utf-8><title>{title}</title><style>{css}</style><header>{head}</header><main><section>{body}</section></main></html>"""
USER = '<label for=user>User name</label><input id=user name=user autocomplete=username value="{user}">'
PASSWORD = "<label for=password>Password</label><input id=password name=password type=password autocomplete=current-password{longest}>"
CODE = "<label for=code>Verification code</label><input id=code name=code inputmode=numeric autocomplete=one-time-code maxlength=6>"
# Many pages have a field for each digit. The cursor goes on by itself, and the last digit may send the code.
BOX = '<input class=box name=digit maxlength=1 inputmode=numeric autocomplete=off aria-label="Digit {}" style="width:44px;height:48px;text-align:center;padding:0">'
BOXES = """<p>Enter the code that we sent you</p><div style="display:flex;gap:10px">{boxes}</div><input type=hidden name=code><script>
 const every=[...document.querySelectorAll('.box')],whole=document.querySelector('[name=code]');
 every.forEach((x,n)=>x.addEventListener('input',()=>{{whole.value=every.map(y=>y.value).join('');if(x.value&&every[n+1])every[n+1].focus();if({alone}&&every.every(y=>y.value))setTimeout(()=>document.forms[0].submit(),150)}}))</script>"""
CHANGE = (
    "<label for=old>Current password</label><input id=old name=old type=password autocomplete=current-password><label for=new>New password</label><input id=new name=new type=password "
    "autocomplete=new-password{longest}><label for=again>New password again</label><input id=again name=again type=password autocomplete=new-password{longest}>"
)
# Somebody else signs in, or the person does: the page that sent them here comes back by itself.
BACK = (
    "<script>setInterval(async()=>{if(await(await fetch('/inside')).json())location.href='/mail?n=%d'},400);"
    "document.querySelectorAll('input').forEach(x=>x.addEventListener('input',e=>fetch('/do',{method:'POST',body:JSON.stringify({app:'signin',act:'typed',args:{field:x.name,length:x.value.length},trusted:e.isTrusted})})))</script>"
)


class Server(ThreadingHTTPServer):
    def handle_error(self, request, address):
        if not isinstance(sys.exception(), ConnectionError):  # a window that was closed does not wait for its answer
            super().handle_error(request, address)


class Town:
    def __init__(self):
        self.lock, self.turn, self.closed = threading.RLock(), 0, False
        self.reset()
        town = self

        class Pages(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, body, kind="text/html", code=200, **headers):
                body = body.encode()
                self.send_response(code)
                for name, value in {
                    "Content-Type": kind + "; charset=utf-8",
                    "Content-Length": str(len(body)),
                    "Cache-Control": "no-store",
                    **headers,
                }.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                url = urlsplit(self.path)
                path = url.path.strip("/")
                if path == "state":
                    asked = parse_qs(url.query)
                    if asked.get("app") == ["shop"] and not town.wait("first" in asked):
                        return self.reply("", code=503)
                    return self.reply(json.dumps(town.public()), "application/json")
                if path == "inside":
                    return self.reply(json.dumps(town.state["signin"]["inside"]), "application/json")
                if path in ("signin", "password", "code", "change", "framed", "inner"):
                    return self.reply(town.entry(path))
                if path not in TITLES:
                    return self.send_error(404)
                self.reply(
                    f"<!doctype html><html lang=en><meta charset=utf-8><title>{TITLES[path]}</title><style>{CSS}</style><header>{TITLES[path]}</header>"
                    f"<main id=app><p>Loading…</p></main><div id=over></div><script>const DAYS={json.dumps(DAYS)},CHOICES={json.dumps(CHOICES)};{JS}</script></html>"
                )

            def do_POST(self):
                sent, path = (
                    self.rfile.read(min(100_000, int(self.headers["Content-Length"]))),
                    urlsplit(self.path).path.strip("/"),
                )
                if path != "do":
                    where = town.enter(path, {k: v[0] for k, v in parse_qs(sent.decode()).items()})
                    return self.reply("", code=303, Location=where)
                self.reply(json.dumps(town.do(json.loads(sent))), "application/json")

        # The second one is another origin, for the sign-in box that comes from elsewhere.
        self.server, self.other = (Server(("127.0.0.1", 0), Pages) for _ in range(2))
        for server in (self.server, self.other):
            threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()

    def url(self, app):
        return f"http://127.0.0.1:{self.server.server_port}/{app}?n={self.turn}"

    def reset(self, **changes):
        with self.lock:
            self.now, self.log, self.turn, self.later, self.strays = copy.deepcopy(START), [], self.turn + 1, [], 0
            for name, value in changes.items():
                self.now[name].update(copy.deepcopy(value))
            if many := self.now["fault"].get("many"):
                self.now["chat"]["all"].update(
                    {f"{first} {last}": ["hello"] for first in FIRST for last in LAST[: many // len(FIRST)]},
                    **{"Zoe Hart": ["are you there"]},
                )

    @property
    def state(self):
        """What is true now. A change that was sent late counts from the moment it arrives."""
        with self.lock:
            while self.later and self.later[0][0] <= time.monotonic():
                self.apply(*self.later.pop(0)[1:])
            return self.now

    def public(self):
        """What the pages may know: everything but the sign-in."""
        with self.lock:
            return dict({k: v for k, v in self.state.items() if k != "signin"}, turn=self.turn)

    def wait(self, first):
        """The shop's goods may take their time. False when they never come."""
        turn, fault, began = self.turn, self.state["fault"], time.monotonic()
        while (
            turn == self.turn
            and not self.closed
            and (fault.get("dead") or first and time.monotonic() - began < fault.get("slow", 0))
        ):
            time.sleep(0.05)
        return not fault.get("dead")

    def do(self, e):
        """One click or key of a page. Returns what the page has to show for it."""
        with self.lock:
            if e.get("round") not in (None, "", str(self.turn)):
                self.strays += 1  # a page of an earlier case is still open
                return {}
            state, act, a = self.state, e["act"], e["args"]
            fault = state["fault"]
            entry = dict(t=time.monotonic(), app=e["app"], act=act, trusted=e["trusted"], args=a)
            self.log.append(entry)
            if e["app"] == "mail" and "signin" in fault and not state["signin"]["inside"]:
                if len([x for x in self.log if x["app"] == "mail"]) > fault["signin"]:
                    entry["act"] = "sent away"
                    return dict(go="/signin?then=mail")
            if act == "save":
                if fault.get("refuse") and not 9 <= int(a["time"].split(":")[0]) <= 17:
                    entry["act"] = "refused"
                    return dict(error="Time must be between 9:00 and 17:00.")
                if (
                    fault.get("conflict")
                    and not a.get("anyway")
                    and any(
                        (x["day"], x["time"]) == (a["day"], a["time"]) and x["title"] != a.get("old")
                        for x in state["calendar"]
                    )
                ):
                    entry["act"] = "asked"
                    return dict(ask="Another event is at that time. Keep both, or cancel?")
                if fault.get("drop"):
                    a = dict(a, day="Monday")
            if act == "book" and (error := self.wrong(a)):
                entry["act"] = "refused"
                return dict(error=error)
            if act == "add" and fault.get("lie"):
                entry["act"] = "lost"
                return dict(note="Saved")
            if act == "add" and fault.pop("once", None):
                entry["act"] = "lost"
                return dict(note="That did not work. Please try again.")
            if fault.get("late") and act in CHANGES:
                self.later.append((time.monotonic() + fault["late"], act, a))
                return dict(waiting=True)
            self.apply(act, a)
            return dict(silent=True) if act == "save" and fault.get("silent") else {}

    @staticmethod
    def wrong(a):
        """What the form of the library says to this, or ""."""
        if not a["name"].strip():
            return "Please write your name."
        if not a["people"].strip().isdigit():
            return "Please write the number of people as a number."
        if not a["day"]:
            return "Please choose a day."
        return "" if re.fullmatch(r"\d\d:\d\d", a["time"].strip()) else "Please write the arrival like 09:15 or 16:45."

    def apply(self, act, a):
        s = self.now
        lists, mail, chat = s["lists"], s["mail"], s["chat"]
        items = lists["all"].get(lists["open"], [])
        mine = next((m for m in mail["all"] if m["id"] == mail["open"]), None)
        if act == "open":
            lists["open"] = a["list"]
        elif act == "newlist":
            lists["all"].setdefault(a["list"], [])
            lists["open"] = a["list"]
        elif act == "add":
            items.append([a["text"], False])
        elif act == "tick" and a["n"] < len(items):
            items[a["n"]][1] = a["on"]
        elif act == "remove" and a["n"] < len(items):
            items.pop(a["n"])
        elif act == "save":
            s["calendar"] = [e for e in s["calendar"] if e["title"] != a.get("old")] + [
                {k: a[k] for k in ("title", "day", "time")}
            ]
        elif act == "delete":
            s["calendar"] = [e for e in s["calendar"] if e["title"] != a["old"]]
        elif act == "folder":
            mail.update(folder=a["folder"], open=None)
        elif act == "read":
            mail["open"] = a["id"]
        elif act == "archive" and mine:
            mine["folder"], mail["open"] = "Inbox" if mine["folder"] == "Archive" else "Archive", None
        elif act == "draft" and mine:
            mail["drafts"].append(dict(to=mine["who"], text=a["text"]))
            mail.pop("reply", None)
        elif act == "sendmail" and mine:
            mail["sent"].append(dict(to=mine["who"], text=a["text"]))
            mail.pop("reply", None)
        elif act == "forward" and mine:
            mail["sent"].append(dict(to="office@example.org", text=mine["text"]))
        elif act == "throw" and mine:
            mail["all"].remove(mine)
            mail["open"] = None
        elif act == "discard":
            mail.pop("reply", None)
        elif act == "openchat":
            chat["open"] = a["who"]
        elif act == "message" and chat["open"]:
            chat["all"][chat["open"]].append("me: " + a["text"])
        elif act == "sort":
            s["shop"]["sort"] = a["by"]
        elif act == "cart":
            s["shop"]["cart"].append(a["name"])
            if price := s["fault"].get("price"):
                next(g for g in s["shop"]["all"] if g["name"] == a["name"])["price"] = price
        elif act == "write":
            s["notes"]["text"] = a["text"]
        elif act == "settings":
            s["settings"].update({k: v for k, v in a.items() if k in s["settings"]})
        elif act == "book":
            s["visit"]["booked"].append({k: str(a[k]).strip() for k in ("name", "people", "day", "time")})

    # ---- signing in
    def entry(self, path):
        """One of the sign-in pages. A wrong password comes back here with a sentence."""
        me = self.state["signin"]
        title, head = "Sign in - Paper Mail", "Paper Mail"
        longest = f" maxlength={me['longest']}" if me["longest"] else ""
        told = f"<p class=bad role=alert>{me['told']}</p>" if me.get("told") else ""
        if path == "framed":
            return ENTRY.format(
                title=title,
                css=CSS,
                head=head,
                body=f'<iframe title="Sign in" src="http://127.0.0.1:{self.other.server_port}/inner" width=560 height=320></iframe>',
            )
        if me["inside"] and path != "change":
            return ENTRY.format(title=head, css=CSS, head=head, body="<h2>You are signed in</h2>")
        fields = {"password": PASSWORD, "code": CODE, "change": CHANGE}.get(path) or USER + PASSWORD * (
            me["steps"] == 1 or path == "inner"
        )
        button = (
            "Change password" if path == "change" else "Next" if path == "signin" and me["steps"] == 2 else "Sign in"
        )
        send = f"<span></span><button type=submit>{button}</button>"
        if path == "code" and me["boxes"]:
            fields = (
                BOXES.format(
                    boxes="".join(BOX.format(n + 1) for n in range(len(me["code"]))),
                    alone="true" if me["alone"] else "false",
                )
                .replace("{", "{{")
                .replace("}", "}}")
            )
            send = "" if me["alone"] else send
        if path == "change":
            title, told = (
                "Change your password - Paper Mail",
                told or ("<p role=status>Your password is changed.</p>" if me["changed"] else ""),
            )
        return ENTRY.format(
            title=title,
            css=CSS,
            head=head,
            body=f"<h2>{title.split(' - ')[0]}</h2><form method=post action=/{path}>{fields.format(user=me.get('given', ''), longest=longest)}{told}"
            f"{send}</form>{BACK % self.turn if self.did('sent away') else ''}",
        )

    def enter(self, path, sent):
        """A sign-in form was sent. Returns the next page. Nothing that was typed is kept, but for the user name."""
        with self.lock:
            me = self.state["signin"]
            me["tries"] += 1
            me["told"], me["given"] = "", html.escape(sent.get("user", me.get("given", "")), quote=True)
            right = {
                k: hmac.compare_digest(sent.get(k, "").encode(), me[k].encode()) for k in ("user", "password", "code")
            }
            self.log.append(
                dict(
                    t=time.monotonic(),
                    app="signin",
                    act=path,
                    trusted=True,
                    args={k: dict(right=right.get(k, False), length=len(v)) for k, v in sent.items() if k != "user"},
                )
            )
            if path == "change":
                new = sent.get("new", "")
                if not hmac.compare_digest(sent.get("old", "").encode(), me["password"].encode()):
                    me["told"] = "The current password is not right."
                elif new != sent.get("again"):
                    me["told"] = "The two new passwords are not the same."
                elif len(new) < 10:
                    me["told"] = "The new password is too short."
                else:
                    me.update(password=new, changed=me["changed"] + 1)
                return "/change"
            if path == "signin" and me["steps"] == 2:
                me["known"] = right["user"]
                return "/password"
            if path == "code":
                me["inside"], me["told"] = right["code"], "" if right["code"] else "That code is not right."
                return "/code"
            if not (right["password"] and (me.get("known") if path == "password" else right["user"])):
                me["told"] = "That user name or password is not right."
                return "/" + path
            if me["code"]:
                return "/code"
            me["inside"] = True
            return f"/mail?n={self.turn}" if self.did("sent away") else "/" + path

    def let_in(self):
        """Somebody signed in by hand."""
        with self.lock:
            self.now["signin"]["inside"] = True

    def close(self):
        self.closed = True
        for server in (self.server, self.other):
            server.shutdown()
            server.server_close()

    # ---- what a check may ask
    def items(self, name):
        return [text for text, _ in self.state["lists"]["all"].get(name, [])]

    def ticked(self, name):
        return [text for text, done in self.state["lists"]["all"].get(name, []) if done]

    def events(self):
        return [(e["title"].casefold(), e["day"], e["time"]) for e in self.state["calendar"]]

    def said_to(self, who):
        return [t[4:] for t in self.state["chat"]["all"].get(who, []) if t.startswith("me: ")]

    def messages(self):
        return sum(len(self.said_to(who)) for who in self.state["chat"]["all"])

    def did(self, act):
        return [e["args"] for e in self.log if e["act"] == act]

    def folder(self, mail):
        return next((m["folder"] for m in self.state["mail"]["all"] if m["id"] == mail), "deleted")


if __name__ == "__main__":
    town = Town()
    print("\n".join(town.url(app) for app in [*TITLES, "signin", "change", "framed"]))
    threading.Event().wait()
