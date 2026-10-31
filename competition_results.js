// Presentation only: no requests, credential access, generation or storage.
const resultScopes = [...document.querySelectorAll('[data-focus-scope]')];
const scopedSelection = new Map();
function highlightTeam(team) {
 document.querySelectorAll('[data-rmark]').forEach(node=>node.classList.toggle('robot-linked',node.dataset.rmark===team));
 document.querySelectorAll('[data-rteam]').forEach(node=>node.classList.toggle('robot-linked',node.dataset.rteam===team));
}
function focusResultRobot(team) {
 highlightTeam(team);
 document.querySelectorAll('button[data-rteam]').forEach(node=>node.setAttribute('aria-pressed',String(node.dataset.rteam===team)));
 resultScopes.forEach(scope=>{
  const panels=[...scope.querySelectorAll(':scope > [data-focus-team]')];
  const chosen=panels.some(p=>p.dataset.focusTeam===team)?team:scopedSelection.get(scope)||panels[0]?.dataset.focusTeam;
  scopedSelection.set(scope,chosen);
  panels.forEach(panel=>panel.hidden=panel.dataset.focusTeam!==chosen);
  scope.closest('.alliance-studio')?.querySelectorAll('[data-roster]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.rteam===chosen)));
 });
}
let focusedResultTeam=document.querySelector('.hero-roster[data-ours=true] [data-rteam]')?.dataset.rteam;
if(focusedResultTeam)focusResultRobot(focusedResultTeam);
document.querySelectorAll('button[data-rteam]').forEach(button=>{
 button.addEventListener('click',()=>{
  focusedResultTeam=button.dataset.rteam;focusResultRobot(focusedResultTeam);
  if(button.hasAttribute('data-rdeep')){
   activateMode('analysis');document.querySelector('.analysis-focus-grid')?.scrollIntoView({block:'start'});
  }
 });
 for(const event of ['pointerenter','focus'])button.addEventListener(event,()=>highlightTeam(button.dataset.rteam));
 for(const event of ['pointerleave','blur'])button.addEventListener(event,()=>highlightTeam(focusedResultTeam));
});
function planState(key) {
 document.querySelectorAll('[data-rplan]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.rplan===key)));
 document.querySelectorAll('[data-rplan-panel]').forEach(panel=>panel.hidden=panel.dataset.rplanPanel!==key);
}
planState('teleop');
document.querySelectorAll('[data-rplan]').forEach(button=>button.addEventListener('click',()=>planState(button.dataset.rplan)));
function snapshotState(key) {
 document.querySelectorAll('[data-rmetric]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.rmetric===key)));
 document.querySelectorAll('[data-rmetric-panel]').forEach(panel=>panel.hidden=panel.dataset.rmetricPanel!==key);
}
snapshotState('0');
document.querySelectorAll('[data-rmetric]').forEach(button=>button.addEventListener('click',()=>snapshotState(button.dataset.rmetric)));
document.querySelectorAll('[data-rdispute-picker]').forEach(select=>{
 const update=()=>select.closest('.dispute-focus').querySelectorAll('[data-rdispute-index]').forEach(panel=>panel.hidden=panel.dataset.rdisputeIndex!==select.value);
 select.addEventListener('change',update);update();
});
document.querySelectorAll('[data-rdisputes]').forEach(button=>button.addEventListener('click',()=>{
 if(button.dataset.rdisputes){focusedResultTeam=button.dataset.rdisputes;focusResultRobot(focusedResultTeam);}
 activateMode('analysis');document.querySelector('.dispute-studio')?.scrollIntoView({block:'start'});
}));
document.querySelectorAll('[data-raudit]').forEach(button=>button.addEventListener('click',()=>{
 const audit=document.getElementById('source-audit');if(audit){audit.open=true;audit.scrollIntoView({block:'start'});audit.querySelector('summary').focus();}
}));

const compactMatchup=document.querySelector('.compact-matchup');
if(compactMatchup)compactMatchup.hidden=false;
