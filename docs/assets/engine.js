/* Deterministic browser implementation of renewmargin/model.py.
 * Inputs are deliberately bounded to the interactive UI limits.
 * No fetch, dates, randomness, or mutable global state in model functions.
 */
(function(root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RenewMargin = api;
})(typeof globalThis === 'object' ? globalThis : this, function() {
  'use strict';
  const bounds = Object.freeze({validity_days:[1,398], first_attempt:[0,398], failures:[0,30], interval_hours:[1,168], deployment_hours:[0,168], minimum_hours:[0,720]});
  const fields = Object.keys(bounds);
  function validate(s) {
    if (!s || typeof s !== 'object' || Array.isArray(s) || Object.keys(s).length !== fields.length)
      throw new Error('Un scénario doit contenir exactement les six champs attendus.');
    for(const k of fields) {
      if(!Object.prototype.hasOwnProperty.call(s,k)) throw new Error('Champ absent : '+k);
      if(k==='first_attempt' && s[k]==='two_thirds') continue;
      const [min,max]=bounds[k];
      if(!Number.isSafeInteger(s[k]) || s[k]<min || s[k]>max)
        throw new Error(k+' : entier de '+min+' à '+max+' attendu.');
    }
    return Object.fromEntries(fields.map(k=>[k,s[k]]));
  }
  function calculate(raw, overrides={}) {
    const s=validate(raw);
    const f=overrides.failures===undefined?s.failures:overrides.failures;
    if(!Number.isSafeInteger(f)||f<0||f>100) throw new Error('Stress : entier de 0 à 100 attendu.');
    const rule=overrides.first_attempt===undefined?s.first_attempt:overrides.first_attempt;
    if(rule!=='two_thirds'&&(!Number.isSafeInteger(rule)||rule<0||rule>398)) throw new Error('Départ invalide.');
    const day=rule==='two_thirds'?Math.ceil(2*s.validity_days/3):rule;
    const first=day*24, success=first+f*s.interval_hours, deployed=success+s.deployment_hours;
    const expiry=s.validity_days*24, margin=expiry-deployed, required=Math.max(1,s.minimum_hours);
    return {first_hour:first, success_hour:success, deployed_hour:deployed, expiry_hour:expiry,
      margin_hours:margin, late_hours:Math.max(0,-margin), passed:margin>=required};
  }
  function plan(raw) {
    const s=validate(raw),r=calculate(s),required=Math.max(1,s.minimum_hours);
    const deadline=r.expiry_hour-required, success=deadline-s.deployment_hours;
    const budget=success-r.first_hour, slack=budget-s.failures*s.interval_hours;
    const days=Math.ceil((s.failures*s.interval_hours+s.deployment_hours+required)/24);
    const start=r.first_hour+slack, deployment=s.deployment_hours+slack;
    return {latest_start_day:start>=0?Math.floor(start/24):null,max_failures:budget>=0?Math.floor(budget/s.interval_hours):null,
      max_deployment_hours:deployment>=0?deployment:null,shortfall_hours:Math.max(0,-slack),
      max_interval_hours:s.failures>0&&budget>=s.failures?Math.floor(budget/s.failures):null,
      min_validity_days:s.first_attempt==='two_thirds'?3*days:s.first_attempt+days,
      latest_success_hour:success>=0?success:null,latest_deployment_hour:deadline>=0?deadline:null};
  }
  function attempts(raw) {
    const s=validate(raw), r=calculate(s),p=plan(s),cut=p.max_failures,last=s.failures;
    const indices=new Set([...Array(Math.min(3,last+1)).keys()]);
    for(let i=Math.max(0,last-2);i<=last;i++) indices.add(i);
    if(cut!==null&&cut<last){indices.add(cut);indices.add(cut+1)}
    return [...indices].sort((a,b)=>a-b).map(i=>{
      const hour=r.first_hour+i*s.interval_hours,margin=r.expiry_hour-s.deployment_hours-hour;
      return {number:i+1,hour,succeeded:i===last,margin_if_success_hours:margin,would_pass:margin>=Math.max(1,s.minimum_hours)};
    });
  }
  function validatePortfolio(raw) {
    if(!raw||typeof raw!=='object'||Array.isArray(raw)||Object.keys(raw).length!==1||!Array.isArray(raw.services)||raw.services.length<1||raw.services.length>100) throw new Error('Inventaire : 1 à 100 services attendus.');
    const names=new Set();
    return raw.services.map((x,i)=>{
      if(!x||typeof x!=='object'||Array.isArray(x)||Object.keys(x).length!==2||typeof x.name!=='string'||x.name.length<1||x.name.length>80||x.name.trim()!==x.name||/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(x.name)||names.has(x.name)) throw new Error('Nom de service invalide ou dupliqué : entrée '+(i+1));
      names.add(x.name);
      return {name:x.name,scenario:validate(x.scenario)};
    });
  }
  function portfolio(raw, stress) {
    if(!Number.isSafeInteger(stress)||stress<0||stress>100) throw new Error('Le stress doit être compris entre 0 et 100.');
    return validatePortfolio(raw).map((x,i)=>{
      const s=x.scenario,base=calculate(s),alt=calculate(s,{first_attempt:"two_thirds"}),tested=calculate(s,{failures:stress}),testedAlt=calculate(s,{failures:stress,first_attempt:"two_thirds"});
      return {...x,index:i,baseline:base,two_thirds:alt,stress:tested,stress_two_thirds:testedAlt,plan:plan(s),worst_margin_hours:Math.min(base.margin_hours,tested.margin_hours),passed:base.passed&&tested.passed};
    }).sort((a,b)=>Number(a.passed)-Number(b.passed)||a.worst_margin_hours-b.worst_margin_hours||a.name.localeCompare(b.name,"fr"));
  }
  function csvCell(value) {
    let v=String(value??'');
    if(typeof value==='string'&&/^[=+\-@]/.test(v)) v="'"+v;
    return '"'+v.replace(/"/g,'""')+'"';
  }
  return Object.freeze({bounds,validate,calculate,plan,attempts,validatePortfolio,portfolio,csvCell});
});
