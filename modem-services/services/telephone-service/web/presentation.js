'use strict';
const TelephoneUI = (() => {
  const dateKey = stamp => new Intl.DateTimeFormat('en-CA', {timeZone:'__PI_TIMEZONE__',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(stamp * 1000));
  function dayLabel(stamp, now = Date.now() / 1000) {
    const key = dateKey(stamp);
    if (key === dateKey(now)) return 'Oggi';
    // Subtract a calendar day in Rome, including the daylight-saving boundary.
    const [year, month, day] = dateKey(now).split('-').map(Number);
    const yesterday = Date.UTC(year, month - 1, day - 1, 12) / 1000;
    if (key === dateKey(yesterday)) return 'Ieri';
    return new Intl.DateTimeFormat('it-IT', {timeZone:'__PI_TIMEZONE__',day:'numeric',month:'long',year:'numeric'}).format(new Date(stamp * 1000));
  }
  function filterHistory(entries, contacts, filter, query) {
    const q = String(query || '').trim().toLocaleLowerCase('it-IT');
    const names = new Map(contacts.map(c => [c.number,c.name]));
    return entries.filter(e => {
      if (filter === 'in' && e.direction !== 'in') return false;
      if (filter === 'out' && e.direction !== 'out') return false;
      if (filter === 'missed' && e.outcome !== 'missed') return false;
      return !q || [e.number, e.name, names.get(e.number)].some(v => String(v || '').toLocaleLowerCase('it-IT').includes(q));
    });
  }
  function quiet(settings, now = new Date()) {
    const p = settings || {};
    if (!p.quiet_enabled || p.quiet_start === p.quiet_end) return false;
    const clock = new Intl.DateTimeFormat('it-IT', {timeZone:'__PI_TIMEZONE__',hour:'2-digit',minute:'2-digit',hour12:false}).format(now);
    return p.quiet_start < p.quiet_end ? clock >= p.quiet_start && clock < p.quiet_end : clock >= p.quiet_start || clock < p.quiet_end;
  }
  function localAudioError(error) {
    return ({NotAllowedError:'Il browser ha bloccato la riproduzione della prova audio. Autorizza l’uscita audio o usa il dispositivo predefinito.',NotFoundError:'L’altoparlante scelto non è disponibile. Scegli il dispositivo predefinito.'})[error.name] || error.message || 'La prova audio non è riuscita.';
  }
  function technology(value){
    const names={lte:'4G',umts:'3G',gsm:'2G',edge:'2G',gprs:'2G','5gnr':'5G',nr5g:'5G'};
    return [...new Set(String(value||'').split(/[+, ]+/).filter(Boolean).map(v=>names[v.toLowerCase()]||v))].join(' + ');
  }
  return {dateKey,dayLabel,filterHistory,quiet,localAudioError,technology};
})();
