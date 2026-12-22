"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");

const html = fs.readFileSync(path.join(__dirname,"index.html"),"utf8").replace(/\r\n?/g,"\n");
const scripts = [...html.matchAll(/<script id="([^"]+)">([\s\S]*?)<\/script>/g)];
assert.deepEqual(scripts.map(s=>s[1]),["walkthrough-engine","walkthrough-interface"]);
const engine = scripts[0][2];
const interfaceCode = scripts[1][2];
const ctx=vm.createContext({});
vm.runInContext(engine,ctx);
const W=vm.runInContext("Walkthrough",ctx);
const call=(state,type,rest={})=>W.transition(state,{type,...rest});
const plain=(value)=>JSON.parse(JSON.stringify(value));
const start=()=>call(W.newState(),"start");
const toTeach=()=>call(call(start(),"submit",{index:1}),"next");
const toAdapt=(key)=>call(call(toTeach(),"draft",{key}),"confirm");

test("each fictional task has one independently computed valid answer",()=>{
  for(const [key,expected] of [["practice",1],["adapt",2],["solo",0]]){
    const task=W.TASKS[key];
    assert.deepEqual(plain(task.slots.map((_,i)=>W.checkSlot(task,i).correct)),plain(task.slots.map((_,i)=>i===expected)));
  }
  assert.match(W.checkSlot(W.TASKS.solo,2).reason,/20 minutes/);
  assert.match(W.checkSlot(W.TASKS.adapt,1).reason,/overlaps/);
  assert.throws(()=>W.checkSlot(W.TASKS.practice,3));
  assert.throws(()=>W.checkSlot(W.TASKS.practice,"1"));
});

test("back-to-back bookings are allowed and out-of-window and duration are checked",()=>{
  const task={start:0,end:100,minutes:20,bookings:[{start:20,end:40,label:"Booking"}],slots:[
    {start:0,end:20},{start:40,end:60},{start:19,end:39},{start:-10,end:10},{start:60,end:79}]};
  assert.deepEqual(plain(task.slots.map((_,i)=>W.checkSlot(task,i).correct)),[true,true,false,false,false]);
  assert.equal(W.formatTime(720),"12:00 PM");
  assert.equal(W.formatTime(0),"12:00 AM");
});

test("draft is not confirmed; confirm requires an explicit supported selection",()=>{
  const state=toTeach();
  assert.equal(state.confirmed,null);
  assert.throws(()=>call(state,"confirm"));
  assert.throws(()=>call(state,"draft",{key:"constructor"}));
  assert.throws(()=>call(state,"requestHint"));
  const proposed=call(state,"draft",{key:"principle"});
  assert.equal(proposed.confirmed,null);
  assert.equal(proposed.draft,"principle");
  assert.equal(state.draft,null);
  const confirmed=call(proposed,"confirm");
  assert.equal(confirmed.stage,"adapt");
  assert.equal(confirmed.confirmed,"principle");
  assert.equal(confirmed.tasks.adapt.visibleHint,null);
});

test("no unsolicited hints and fixed coaching cannot use a preference",()=>{
  const state=start();
  assert.equal(state.tasks.practice.visibleHint,null);
  const requested=call(state,"requestHint");
  assert.equal(requested.tasks.practice.visibleHint,"standard");
  assert.deepEqual(plain(requested.tasks.practice.shownHints),["standard"]);
  assert.equal(state.tasks.practice.visibleHint,null);
  assert.deepEqual(plain(call(requested,"requestHint").tasks.practice.shownHints),["standard"]);
  assert.throws(()=>call(state,"confirm"));
});

test("each confirmed coaching preference produces its own bounded hint on request",()=>{
  for(const key of Object.keys(W.RULES)){
    const state=toAdapt(key);
    const requested=call(state,"requestHint");
    assert.equal(requested.tasks.adapt.visibleHint,key);
    assert.deepEqual(plain(requested.tasks.adapt.shownHints),[key]);
    assert.notEqual(W.hintText(key,W.TASKS.adapt),W.STANDARD);
    for(const slot of W.TASKS.adapt.slots) assert.ok(!W.hintText(key,W.TASKS.adapt).includes(W.formatSlot(slot)));
  }
  assert.equal(new Set(Object.keys(W.RULES).map(key=>W.hintText(key,W.TASKS.adapt))).size,3);
  assert.throws(()=>W.hintText("unapproved",W.TASKS.adapt));
});

test("revocation removes current hint, preserves only in-page display history and restores standard coaching",()=>{
  const viewed=call(toAdapt("selfCheck"),"requestHint");
  const removed=call(viewed,"revoke");
  assert.equal(removed.confirmed,null);
  assert.equal(removed.tasks.adapt.visibleHint,null);
  assert.deepEqual(plain(removed.tasks.adapt.shownHints),["selfCheck"]);
  assert.throws(()=>call(removed,"revoke"));
  const requested=call(removed,"requestHint");
  assert.equal(requested.tasks.adapt.visibleHint,"standard");
  assert.deepEqual(plain(requested.tasks.adapt.shownHints),["selfCheck","standard"]);
  assert.equal(viewed.confirmed,"selfCheck");
});

test("skipping or declining confirmation never grants a preference",()=>{
  const state=call(call(toTeach(),"draft",{key:"step"}),"skipTeaching");
  assert.equal(state.confirmed,null);
  assert.equal(state.draft,null);
  assert.equal(call(state,"requestHint").tasks.adapt.visibleHint,"standard");
});

test("independent task has no help, score once, no premature progress, no score on skip",()=>{
  const adapted=toAdapt("step");
  assert.throws(()=>call(adapted,"next"));
  const finished=call(adapted,"submit",{index:2});
  assert.equal(finished.tasks.adapt.outcome,"correct");
  assert.throws(()=>call(finished,"submit",{index:0}));
  assert.throws(()=>call(finished,"requestHint"));
  const solo=call(finished,"next");
  assert.equal(solo.stage,"solo");
  assert.throws(()=>call(solo,"requestHint"));
  assert.throws(()=>call(solo,"revoke"));
  assert.throws(()=>call(solo,"next"));
  const skipped=call(solo,"skipTask");
  assert.equal(skipped.tasks.solo.outcome,"skipped");
  assert.equal(skipped.tasks.solo.choice,null);
  assert.equal(call(skipped,"next").stage,"done");
  assert.equal(call(solo,"submit",{index:0}).tasks.solo.outcome,"correct");
  assert.equal(call(solo,"submit",{index:1}).tasks.solo.outcome,"incorrect");
});

test("restart clears all transient state",()=>{
  const state=call(call(toAdapt("step"),"requestHint"),"submit",{index:0});
  const cleared=call(state,"reset");
  assert.deepEqual(plain(cleared),plain(W.newState()));
  assert.equal(cleared.confirmed,null);
  assert.equal(cleared.tasks.adapt.outcome,null);
});

test("standalone document has restrictive CSP and verified exact inline script hashes",()=>{
  const csp=html.match(/<meta http-equiv="Content-Security-Policy" content="([^"]+)">/)[1];
  for(const policy of ["default-src 'none'","connect-src 'none'","form-action 'none'","base-uri 'none'"])
    assert.ok(csp.includes(policy));
  for(const script of scripts){
    const hash=crypto.createHash("sha256").update(script[2],"utf8").digest("base64");
    assert.ok(csp.includes("'sha256-"+hash+"'"));
  }
  assert.ok(!html.match(/<(?:script|img|link|iframe)\b[^>]*(?:src|href)=/i));
  // Reject accidental persistence, transport or unsafe DOM insertion APIs in the scripts.
  for(const s of scripts) assert.ok(!/\b(?:fetch|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|indexedDB|cookie|innerHTML|eval)\b/.test(s[2]));
});

// Small DOM contract harness: exercises real interface event wiring without a browser.
// This is not a rendering, screen-reader, keyboard or cross-browser accessibility test.
function fakeDocument() {
  class Node {
    constructor(tag) {
      this.tagName=tag;this.children=[];this.attrs={};this.listeners={};this.dataset={};this.textContent="";
      this.classList={toggle:(name,enabled)=>{this.attrs["class:"+name]=enabled;}};
    }
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    setAttribute(k,v){this.attrs[k]=v;}
    removeAttribute(k){delete this.attrs[k];}
    addEventListener(k,fn){this.listeners[k]=fn;}
    focus(){doc.activeElement=this;}
    emit(event){
      if(this.disabled) throw Error("Cannot interact with disabled control");
      if(!this.listeners[event]) throw Error("No listener: "+event);
      this.listeners[event]();
    }
  }
  function walk(root) {return [root,...root.children.flatMap(walk)];}
  const root=new Node("root");
  const stage=new Node("main");stage.id="stage";
  const progress=new Node("ol");progress.id="progress";
  for(const step of ["practice","teach","adapt","solo"]){
    const li=new Node("li");li.dataset.step=step;progress.append(li);
  }
  const restart=new Node("button");restart.id="restart";
  root.append(restart,progress,stage);
  const doc={
    activeElement:null,
    createElement:tag=>new Node(tag),
    getElementById:id=>walk(root).find(n=>n.id===id)||null,
    stage,
    restart,
    find:(predicate)=>walk(root).find(predicate)||null,
    all:()=>walk(root),
    text:()=>walk(stage).map(n=>n.textContent).filter(Boolean).join(" ")
  };
  return doc;
}
function runUI(){
  const document=fakeDocument();
  const context=vm.createContext({document});
  vm.runInContext(engine,context);
  vm.runInContext(interfaceCode,context);
  const click=text=>{
    const button=document.find(n=>n.tagName==="button"&&n.textContent===text);
    assert.ok(button,"Missing button: "+text);
    button.emit("click");
  };
  const choose=(name,value)=>{
    const input=document.find(n=>n.tagName==="input"&&n.name===name&&n.value===value);
    assert.ok(input,"Missing radio option: "+name+":"+value);
    input.checked=true;
    input.emit("change");
  };
  return {document,click,choose};
}

test("UI wires the complete interactive flow, focuses status and retains no previous result after restart",()=>{
  const {document:doc,click,choose}=runUI();
  assert.match(doc.text(),/Can AI help us become more independent/);
  click("Quick walkthrough");
  assert.equal(doc.activeElement.id,"step-heading");
  assert.ok(doc.find(n=>n.textContent==="Check my answer"&&n.disabled));
  choose("slot","1");
  click("Show a hint");
  assert.equal(doc.activeElement.id,"hint");
  assert.match(doc.text(),/Standard coaching hint/);
  click("Check my answer");
  assert.equal(doc.activeElement.id,"answer-feedback");
  click("Teach the coach");
  assert.ok(doc.find(n=>n.textContent==="Confirm my coaching preference"&&n.disabled));
  choose("preference","selfCheck");
  click("Confirm my coaching preference");
  assert.match(doc.text(),/Help me check my own work/);
  assert.equal(doc.getElementById("hint"),null);
  click("Show a hint");
  assert.match(doc.text(),/Your confirmed coaching preference in action/);
  assert.match(doc.text(),/What the standard coach would say/);
  click("Remove preference");
  assert.equal(doc.getElementById("hint"),null);
  assert.match(doc.text(),/No coaching preference is confirmed/);
  click("Show a hint");
  assert.match(doc.text(),/Standard coaching hint/);
  choose("slot","2");
  click("Check my answer");
  click("Try a new task on my own");
  assert.ok(!doc.find(n=>n.tagName==="button"&&/hint/i.test(n.textContent)));
  click("Skip this task");
  click("See my walkthrough");
  assert.match(doc.text(),/Skipped — no score/);
  assert.match(doc.text(),/Confirmed-preference hint shown and standard hint shown/);
  assert.match(doc.text(),/does not show that one coaching approach works better/);
  click("Try a different coaching preference");
  assert.match(doc.text(),/Can AI help us become more independent/);
  assert.doesNotMatch(doc.text(),/Skipped — no score/);
});

test("UI can skip coaching preferences and finish an independent answer without any hint",()=>{
  const {document:doc,click,choose}=runUI();
  click("Quick walkthrough");
  click("Skip this task");
  click("Teach the coach");
  click("Keep standard coaching");
  assert.match(doc.text(),/No coaching preference is confirmed/);
  click("Skip this task");
  click("Try a new task on my own");
  choose("slot","0");
  click("Check my answer");
  click("See my walkthrough");
  assert.match(doc.text(),/Independent task Correct No coaching available/);
  doc.restart.emit("click");
  assert.equal(doc.restart.hidden,true);
});

test("challenge tasks each have exactly one valid plan and distinct, single-constraint distractors",()=>{
  for(const [key,expected] of [["practice",1],["adapt",2],["solo",0]]){
    const task=W.CHALLENGE_TASKS[key];
    const outcomes=plain(task.plans.map((_,i)=>W.checkSlot(task,i)));
    assert.equal(task.plans.length,4);
    assert.equal(outcomes.filter(row=>row.correct).length,1);
    assert.equal(outcomes[expected].correct,true);
    const reasons=outcomes.filter(r=>!r.correct).map(r=>r.reason);
    assert.equal(reasons.filter(r=>/must finish before/.test(r)).length,1);
    assert.equal(reasons.filter(r=>/minutes between/.test(r)).length,1);
    assert.equal(reasons.filter(r=>/overlaps with/.test(r)).length,1);
    // Check every alternative's exact activity durations and window separately.
    for(const plan of task.plans) {
      assert.equal(plan.length,task.activities.length);
      for(let i=0;i<plan.length;i++){
        assert.equal(plan[i].end-plan[i].start,task.activities[i].minutes);
        assert.ok(plan[i].start>=task.start && plan[i].end<=task.end);
      }
      const violations=[
        plan.some(slot=>task.bookings.some(b=>slot.start<b.end&&b.start<slot.end)),
        plan[1].start<plan[0].end,
        plan[1].start>=plan[0].end&&plan[1].start-plan[0].end<task.gap
      ];
      assert.equal(violations.filter(Boolean).length,outcomes[task.plans.indexOf(plan)].correct?0:1);
    }
  }
  const task=plain(W.CHALLENGE_TASKS.practice);
  task.plans[1][0].start=task.start-1;
  assert.match(W.checkSlot(task,1).reason,/outside/);
  task.plans[1][0].start=task.start;
  task.plans[1][0].end-=1;
  assert.match(W.checkSlot(task,1).reason,/exactly 20 minutes/);
});

test("challenge selection preserves explicit coaching permission and the independent gate",()=>{
  assert.throws(()=>call(W.newState(),"start",{difficulty:"unknown"}));
  const state=call(W.newState(),"start",{difficulty:"challenge"});
  assert.equal(state.difficulty,"challenge");
  assert.equal(W.taskFor(state).kind,"plan");
  const fixed=call(state,"requestHint");
  assert.equal(fixed.tasks.practice.visibleHint,"standard");
  const teach=call(call(fixed,"submit",{index:1}),"next");
  const offered=call(teach,"draft",{key:"selfCheck"});
  assert.equal(offered.confirmed,null);
  const selected=call(offered,"confirm");
  assert.equal(selected.difficulty,"challenge");
  assert.equal(selected.tasks.adapt.visibleHint,null);
  const help=call(selected,"requestHint");
  assert.match(W.hintText(help.tasks.adapt.visibleHint,W.taskFor(help)),/15 minutes/);
  const unaided=call(call(help,"submit",{index:2}),"next");
  assert.equal(W.taskFor(unaided).title,"Arrange an equipment repair");
  assert.throws(()=>call(unaided,"requestHint"));
  assert.equal(call(unaided,"submit",{index:0}).tasks.solo.outcome,"correct");
  assert.equal(call(unaided,"submit",{index:1}).tasks.solo.outcome,"incorrect");
  assert.equal(call(unaided,"reset").difficulty,"quick");
});

test("challenge coaching styles differ without revealing a complete plan",()=>{
  for(const task of Object.values(W.CHALLENGE_TASKS)){
    const codes=["standard",...Object.keys(W.RULES)];
    const hints=codes.map(code=>W.hintText(code,task));
    assert.equal(new Set(hints).size,4);
    for(const hint of hints)
      for(const plan of task.plans)
        for(const slot of plan)
          assert.ok(!hint.includes(W.formatSlot(slot)));
  }
});

test("UI exposes the optional harder route, runs all three plans and retains the original quick route",()=>{
  const {document:doc,click,choose}=runUI();
  assert.ok(doc.find(n=>n.textContent==="Quick walkthrough"));
  assert.ok(doc.find(n=>n.textContent==="Try a challenge"));
  click("Try a challenge");
  assert.match(doc.text(),/Plan a volunteer morning/);
  assert.match(doc.text(),/Requirements/);
  assert.match(doc.text(),/at least 10 minutes/);
  assert.match(doc.text(),/Which complete plan fits/);
  assert.equal(doc.all().filter(n=>n.tagName==="input"&&n.name==="slot").length,4);
  choose("slot","2");
  click("Show a hint");
  assert.match(doc.text(),/Review each proposed plan/);
  click("Check my answer");
  assert.match(doc.text(),/at least 10 minutes between them/);
  click("Teach the coach");
  choose("preference","selfCheck");
  click("Confirm my coaching preference");
  assert.match(doc.text(),/Plan a community event/);
  assert.equal(doc.getElementById("hint"),null);
  click("Show a hint");
  assert.match(doc.text(),/15 minutes between the activities/);
  choose("slot","2");
  click("Check my answer");
  assert.match(doc.text(),/Both activities fit the available time/);
  click("Try a new task on my own");
  assert.match(doc.text(),/Arrange an equipment repair/);
  assert.ok(!doc.find(n=>n.tagName==="button"&&/hint/i.test(n.textContent)));
  choose("slot","0");
  click("Check my answer");
  click("See my walkthrough");
  assert.match(doc.text(),/Challenge complete/);
  assert.match(doc.text(),/Independent task Correct No coaching available/);
  doc.restart.emit("click");
  click("Quick walkthrough");
  assert.match(doc.text(),/Make room for an appointment/);
  assert.equal(doc.all().filter(n=>n.tagName==="input"&&n.name==="slot").length,3);
});

test("feedback is gated on a displayed hint and valid explicit choices in a coached task",()=>{
  const state=start();
  for(const type of ["selectFeedback","confirmFeedback","dismissFeedback"])
    assert.throws(()=>call(state,type,{key:"why"}));
  const shown=call(state,"requestHint");
  for(const key of ["constructor","unrecognized",null]) assert.throws(()=>call(shown,"selectFeedback",{key}));
  assert.throws(()=>call(shown,"confirmFeedback"));
  assert.throws(()=>call(shown,"dismissFeedback"));
  const proposed=call(shown,"selectFeedback",{key:"why"});
  assert.equal(proposed.tasks.practice.feedbackChoice,"why");
  assert.equal(proposed.confirmed,null);
  assert.equal(shown.tasks.practice.feedbackChoice,null);
  const dismissed=call(proposed,"dismissFeedback");
  assert.equal(dismissed.confirmed,null);
  assert.equal(dismissed.tasks.practice.feedbackChoice,null);
  assert.equal(dismissed.tasks.practice.visibleHint,"standard");
  assert.throws(()=>call(dismissed,"confirmFeedback"));
});

test("confirming practice feedback changes only the next coached task, without automatically displaying a hint",()=>{
  for(const difficulty of ["quick","challenge"]){
    for(const [key,rule] of [["why","principle"],["check","selfCheck"],["step","step"],["tooMuch","step"]]){
      const shown=call(call(W.newState(),"start",{difficulty}),"requestHint");
      const proposed=call(shown,"selectFeedback",{key});
      const confirmed=call(proposed,"confirmFeedback");
      assert.equal(confirmed.confirmed,rule);
      assert.equal(confirmed.tasks.practice.visibleHint,"standard");
      assert.equal(confirmed.tasks.practice.feedbackChoice,null);
      assert.equal(call(confirmed,"requestHint").tasks.practice.visibleHint,"standard");
      const adapted=call(call(confirmed,"submit",{index:1}),"next");
      assert.equal(adapted.stage,"adapt");
      assert.equal(adapted.tasks.adapt.visibleHint,null);
      assert.equal(call(adapted,"requestHint").tasks.adapt.visibleHint,rule);
    }
  }
});

test("unconfirmed feedback is abandoned on task completion and helpful feedback grants no new rule",()=>{
  const practice=call(start(),"requestHint");
  const proposed=call(practice,"selectFeedback",{key:"why"});
  for(const type of ["submit","skipTask"]){
    const finished=call(proposed,type,{index:1});
    assert.equal(finished.confirmed,null);
    assert.equal(finished.tasks.practice.feedbackChoice,null);
    assert.equal(call(finished,"next").stage,"teach");
    for(const action of ["selectFeedback","confirmFeedback","dismissFeedback"]) assert.throws(()=>call(finished,action,{key:"why"}));
  }
  const kept=call(call(practice,"selectFeedback",{key:"helpful"}),"confirmFeedback");
  assert.equal(kept.confirmed,null);
  assert.equal(kept.tasks.practice.visibleHint,"standard");
  const adapted=call(toAdapt("selfCheck"),"requestHint");
  const still=call(call(adapted,"selectFeedback",{key:"helpful"}),"confirmFeedback");
  assert.equal(still.confirmed,"selfCheck");
  assert.equal(still.tasks.adapt.visibleHint,"selfCheck");
  assert.match(still.tasks.adapt.feedbackNotice,/No coaching preference changed/);
});

test("revising confirmed coaching requires confirmation and a new explicit request; revoke abandons proposals",()=>{
  const shown=call(toAdapt("selfCheck"),"requestHint");
  const proposal=call(shown,"selectFeedback",{key:"why"});
  assert.equal(proposal.confirmed,"selfCheck");
  assert.equal(proposal.tasks.adapt.visibleHint,"selfCheck");
  const cancelled=call(proposal,"dismissFeedback");
  assert.equal(cancelled.confirmed,"selfCheck");
  assert.equal(cancelled.tasks.adapt.visibleHint,"selfCheck");
  const revised=call(proposal,"confirmFeedback");
  assert.equal(revised.confirmed,"principle");
  assert.equal(revised.tasks.adapt.visibleHint,null);
  assert.deepEqual(plain(revised.tasks.adapt.shownHints),["selfCheck"]);
  assert.throws(()=>call(revised,"confirmFeedback"));
  const requested=call(revised,"requestHint");
  assert.equal(requested.tasks.adapt.visibleHint,"principle");
  assert.deepEqual(plain(requested.tasks.adapt.shownHints),["selfCheck","principle"]);
  const removed=call(call(requested,"selectFeedback",{key:"step"}),"revoke");
  assert.equal(removed.confirmed,null);
  assert.equal(removed.tasks.adapt.feedbackChoice,null);
  assert.equal(call(removed,"requestHint").tasks.adapt.visibleHint,"standard");
  const solo=call(call(requested,"submit",{index:2}),"next");
  for(const type of ["selectFeedback","confirmFeedback","dismissFeedback","requestHint","revoke"])
    assert.throws(()=>call(solo,type,{key:"why"}));
  assert.deepEqual(plain(call(proposal,"reset")),plain(W.newState()));
});

test("revoking a preference in practice keeps standard coaching and restores optional teaching",()=>{
  const confirmed=call(call(call(start(),"requestHint"),"selectFeedback",{key:"why"}),"confirmFeedback");
  const revoked=call(call(confirmed,"selectFeedback",{key:"check"}),"revoke");
  assert.equal(revoked.confirmed,null);
  assert.equal(revoked.tasks.practice.visibleHint,"standard");
  assert.equal(revoked.tasks.practice.feedbackChoice,null);
  assert.equal(call(call(revoked,"skipTask"),"next").stage,"teach");
});

test("UI feedback on a challenge hint can be confirmed, revised, and removed without unsolicited guidance",()=>{
  const {document:doc,click,choose}=runUI();
  click("Try a challenge");
  assert.ok(!doc.find(n=>n.name==="coach-feedback"));
  click("Show a hint");
  assert.match(doc.text(),/Was that helpful\?/);
  choose("coach-feedback","tooMuch");
  assert.match(doc.text(),/Suggested coaching rule: Give me one next step/);
  assert.ok(!doc.find(n=>n.textContent==="Remove preference"));
  click("Cancel suggestion");
  assert.match(doc.text(),/Suggestion dismissed. No preference changed/);
  choose("coach-feedback","why");
  click("Confirm for next task");
  assert.equal(doc.activeElement.id,"feedback-status");
  assert.match(doc.text(),/This practice hint is unchanged/);
  assert.match(doc.text(),/Confirmed for your next coached task/);
  assert.match(doc.text(),/Standard coaching hint/);
  choose("slot","1");
  click("Check my answer");
  assert.ok(!doc.find(n=>n.name==="coach-feedback"));
  click("Try with my coach");
  assert.equal(doc.getElementById("hint"),null);
  click("Show a hint");
  assert.match(doc.text(),/Why this hint was chosen: you confirmed “Explain the underlying idea”/);
  assert.match(doc.text(),/Individual time slots can fit/);
  choose("coach-feedback","check");
  assert.match(doc.text(),/Suggested coaching rule: Help me check my own work/);
  assert.match(doc.text(),/Individual time slots can fit/);
  click("Confirm coaching change");
  assert.equal(doc.getElementById("hint"),null);
  assert.equal(doc.activeElement.id,"feedback-status");
  click("Show a hint");
  assert.match(doc.text(),/Why this hint was chosen: you confirmed “Help me check my own work”/);
  assert.match(doc.text(),/15 minutes between the activities/);
  choose("coach-feedback","helpful");
  click("Keep current approach");
  assert.match(doc.text(),/No coaching preference changed/);
  assert.match(doc.text(),/15 minutes between the activities/);
  click("Remove preference");
  assert.equal(doc.getElementById("hint"),null);
  click("Show a hint");
  assert.match(doc.text(),/Standard coaching hint/);
  click("Skip this task");
  click("Try a new task on my own");
  assert.ok(!doc.find(n=>n.name==="coach-feedback"));
  assert.ok(!doc.find(n=>n.tagName==="button"&&/hint/i.test(n.textContent)));
  doc.restart.emit("click");
  assert.match(doc.text(),/Can AI help us become more independent/);
});
