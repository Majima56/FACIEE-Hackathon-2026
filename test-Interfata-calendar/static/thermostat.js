/* Calendar and simulated target scheduler. Actual temperature is read-only sensor telemetry. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const state = { settings: null, month: new Date(new Date().getFullYear(), new Date().getMonth(), 1), selected: localDate(new Date()), actual: null };
  function localDate(d) { const y=d.getFullYear(), m=String(d.getMonth()+1).padStart(2,"0"), day=String(d.getDate()).padStart(2,"0"); return `${y}-${m}-${day}`; }
  function dateFromKey(key) { const [y,m,d]=key.split("-").map(Number); return new Date(y,m-1,d); }
  function isWinter(d) { return state.settings.winter_months.includes(d.getMonth()+1); }
  function targetFor(key) {
    const d=dateFromKey(key), winter=isWinter(d), uplift=winter?state.settings.winter_offset_c:0;
    if (Object.prototype.hasOwnProperty.call(state.settings.overrides,key)) return { value:state.settings.overrides[key], reason:"Custom day target" };
    const weekday=d.getDay()>=1 && d.getDay()<=5;
    const daytime=weekday && d.getHours()>=8 && d.getHours()<15;
    // Calendar day preview is for the current time; daytime rule is shown as a day rule below.
    return { value:(daytime?state.settings.weekday_day_c:state.settings.comfort_c)+uplift, reason:`${daytime?"Weekday daytime setback":"Comfort schedule"}${winter?" · winter uplift":""}` };
  }
  function targetAt(now) {
    const key=localDate(now), d=now, winter=isWinter(d), uplift=winter?state.settings.winter_offset_c:0;
    if (Object.prototype.hasOwnProperty.call(state.settings.overrides,key)) return {value:state.settings.overrides[key],reason:"Custom day target"};
    const weekday=d.getDay()>=1 && d.getDay()<=5, daytime=weekday && d.getHours()>=8 && d.getHours()<15;
    return {value:(daytime?state.settings.weekday_day_c:state.settings.comfort_c)+uplift,reason:`${daytime?"Weekday 08:00–15:00 setback":"Constant comfort target"}${winter?" · winter uplift":""}`};
  }
  function renderCalendar() {
    const y=state.month.getFullYear(), m=state.month.getMonth();
    $("calendar-month").textContent=state.month.toLocaleDateString(undefined,{month:"long",year:"numeric"});
    const first=new Date(y,m,1), offset=(first.getDay()+6)%7, count=new Date(y,m+1,0).getDate(), today=localDate(new Date());
    const root=$("calendar-days"); root.replaceChildren();
    for(let i=0;i<offset;i++){const blank=document.createElement("span");blank.className="calendar-blank";blank.setAttribute("aria-hidden","true");root.append(blank);}
    for(let day=1;day<=count;day++){
      const key=localDate(new Date(y,m,day)), d=dateFromKey(key), btn=document.createElement("button");
      btn.type="button"; btn.className="calendar-day"; btn.textContent=String(day); btn.setAttribute("aria-label",d.toLocaleDateString(undefined,{dateStyle:"full"}));
      if(key===state.selected)btn.classList.add("selected"); if(key===today)btn.classList.add("today");
      if(state.settings.overrides[key])btn.classList.add("has-override");
      if(isWinter(d))btn.classList.add("winter-day"); if(d.getDay()>=1&&d.getDay()<=5)btn.classList.add("weekday-day");
      btn.addEventListener("click",()=>selectDay(key)); root.append(btn);
    }
  }
  function updateCurrent() {
    if(!state.settings)return;
    const now=new Date(), scheduled=targetAt(now);
    $("target-temperature").textContent=`${scheduled.value.toFixed(1)} °C`;
    $("target-reason").textContent=scheduled.reason;
    $("actual-temperature").textContent=state.actual===null?"—":`${state.actual.toFixed(1)} °C`;
  }
  function selectDay(key) {
    state.selected=key; $("selected-date").value=key;
    const d=dateFromKey(key), override=state.settings.overrides[key];
    $("override-temperature").value=override===undefined?"":override;
    const winter=isWinter(d), weekday=d.getDay()>=1&&d.getDay()<=5;
    const uplift=winter?state.settings.winter_offset_c:0;
    const normal=state.settings.comfort_c+uplift, daytime=state.settings.weekday_day_c+uplift;
    const scheduleText=weekday?`comfort ${normal.toFixed(1)} °C outside 08:00–15:00; daytime target ${daytime.toFixed(1)} °C`:`constant weekend target ${normal.toFixed(1)} °C all day`;
    $("selected-day-summary").textContent=`${d.toLocaleDateString(undefined,{dateStyle:"full"})}: ${override===undefined?scheduleText:`custom target ${Number(override).toFixed(1)} °C all day`}.${winter?" Winter uplift applies all day.":""}`;
    renderCalendar();
  }
  function populateForm() {
    const s=state.settings;
    $("comfort-c").value=s.comfort_c; $("weekday-day-c").value=s.weekday_day_c; $("winter-offset-c").value=s.winter_offset_c;
    for(const option of $("winter-months").options) option.selected=s.winter_months.includes(Number(option.value));
  }
  async function save(payload) {
    $("schedule-save-status").textContent="Saving…";
    const response=await fetch("/api/thermostat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload),cache:"no-store"});
    const data=await response.json(); if(response.status===401){location.href="/login";return;} if(!response.ok)throw new Error(data.error||"Could not save schedule");
    state.settings=data.settings; populateForm(); renderCalendar(); selectDay(state.selected); updateCurrent(); $("schedule-save-status").textContent="Saved";
  }
  async function load() {
    try {const response=await fetch("/api/thermostat",{cache:"no-store"});if(response.status===401){location.href="/login";return;}if(!response.ok)throw new Error("Schedule unavailable");const data=await response.json();state.settings=data.settings;populateForm();$("schedule-save-status").textContent="Saved on this device";selectDay(state.selected);updateCurrent();}
    catch(e){$("schedule-save-status").textContent=e.message;}
  }
  $("calendar-prev").addEventListener("click",()=>{state.month=new Date(state.month.getFullYear(),state.month.getMonth()-1,1);renderCalendar();});
  $("calendar-next").addEventListener("click",()=>{state.month=new Date(state.month.getFullYear(),state.month.getMonth()+1,1);renderCalendar();});
  $("selected-date").addEventListener("change",e=>{if(e.target.value){const d=dateFromKey(e.target.value);state.month=new Date(d.getFullYear(),d.getMonth(),1);selectDay(e.target.value);}});
  $("schedule-form").addEventListener("submit",async e=>{e.preventDefault();try{await save({comfort_c:Number($("comfort-c").value),weekday_day_c:Number($("weekday-day-c").value),winter_offset_c:Number($("winter-offset-c").value),winter_months:[...$("winter-months").selectedOptions].map(o=>Number(o.value))});}catch(err){$("schedule-save-status").textContent=err.message;}});
  $("save-override").addEventListener("click",async()=>{if(!state.selected)return;try{const overrides={...state.settings.overrides};const value=$("override-temperature").value;if(value==="")delete overrides[state.selected];else overrides[state.selected]=Number(value);await save({overrides});}catch(err){$("schedule-save-status").textContent=err.message;}});
  $("clear-override").addEventListener("click",async()=>{try{const overrides={...state.settings.overrides};delete overrides[state.selected];await save({overrides});}catch(err){$("schedule-save-status").textContent=err.message;}});
  // Reuse the existing read-only state endpoint; never write to sensor/relay APIs.
  async function readActual(){try{const r=await fetch("/api/state",{cache:"no-store"});if(!r.ok)return;const data=await r.json();const card=data.presentation.sensor_cards.find(x=>x.id==="temperature");if(card&&card.status==="current"){const parsed=Number.parseFloat(card.value);if(Number.isFinite(parsed)){state.actual=parsed;$("actual-temperature-status").textContent="Live room sensor";}}else{$("actual-temperature-status").textContent=card?`${card.status_label} · not current`:"Sensor reading unavailable";}updateCurrent();}catch(_){$("actual-temperature-status").textContent="Sensor connection unavailable";}}
  load().then(()=>{readActual();setInterval(()=>{if(!document.hidden){readActual();updateCurrent();}},5000);});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){readActual();updateCurrent();}});
})();
