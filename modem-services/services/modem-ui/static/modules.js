'use strict';
const enabled = profile => !profile || window.PDM.profiles.includes(profile);
const moduleFor = {
  services:'management', docker:'management', stats:'management', reliability:'management', security:'security',
  selfHealing:'recovery', smsStatus:'sms', speed:'modem', speedHistory:'modem',
  sms:'sms', telephone:'voice'
};
(() => {
  function omit(selector, card=false) {
    for(const node of document.querySelectorAll(selector))
      (card ? node.closest('article') || node : node).setAttribute('data-inactive','');
  }
  for(const name of ['docker','security','reliability','sms','telephone']){
    if(!enabled(moduleFor[name])) omit('[data-view="'+name+'"],#'+name);
  }
  if(!enabled('management')) omit('#ovDocker,#criticalServices',true);
  if(!enabled('security')) omit('#unitCheck,#ovSecurity,#securityState,#scenarioBars,#overviewSecurityActivity',true);
  if(!enabled('recovery')) omit('#selfHealBadge,.selfheal-diagnostics',true);
  if(!enabled('voice')) omit('#imsRefresh',true);
  if(!PDM.sqm) omit('#sqm,#rawLabel,.q-profile');
  if(!PDM.mimo) omit('#radioLive > :not(.q-profile):not(#caBands)');
  if(!PDM.live) omit('#rxPanel');
  if(!PDM.actions) omit('#sqmSwitch,#rawLabel');
  if(!PDM.apk) omit('.android-row');
  if(!PDM.actions) omit('#reconnectBtn,#resetBtn,#speedBtn,#manualNote');
  if(!PDM.live){
    document.querySelector('h1').textContent='Pi Modem · Demo';
    omit('#ovSpeed,#speedBtn,#openSpeed',true);
  }
  if(enabled('voice')){
    const frame=document.getElementById('telephoneFrame');
    frame.src=frame.dataset.src;
  }
})();
