// English UI for the Pages build. Translate display strings, never field values,
// message bodies, contact names, data keys, log content or application state.
(() => {
  const dictionary = new Map(__ENGLISH__);
  const escape = s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  const phrases = [...dictionary.keys()].sort((a,b)=>b.length-a.length).map(escape);
  const pattern = new RegExp('(?<![\\p{L}_])(?:'+phrases.join('|')+')(?![\\p{L}_])','gu');
  const translate = value => dictionary.get(value) ?? value
    .replace(pattern, s=>dictionary.get(s))
    .replace(/(\d+)g\b/g,'$1d')
    .replace(/\bfa\b/g,'ago')
    .replace(/(\d) di (\d)/g,'$1 of $2')
    .replace(/(\d) su (\d)/g,'$1 of $2')
    .replace(/\b1 events\b/g,'1 event')
    .replace(/\b1 messages\b/g,'1 message')
    .replace(/\b([2-4]) layer\b/g,'$1 layers')
    .replace(/(\d)% a 4\b/g,'$1% at 4')
    .replace(/(\d) alert\b/g,'$1 alerts');
  const attrs = ['title','placeholder','aria-label','aria-description','alt'];
  function localize(node) {
    if(node.nodeType===3){
      const value=node.data;
      const parent=node.parentElement;
      if(!parent||!value.trim()||!/[A-Za-z]/.test(value))return;
      if(parent.closest('script,style,pre,code,textarea,#smsThreadTitle,.select-number,#callerName,#telephoneBarName,svg:not([role])'))return;
      if(parent.closest('.sms-thread,.sms-msg') && !parent.matches('.thread-count,.sms-thread>small,.sms-msg small'))return;
      const result=translate(value);
      if(result!==value)node.data=result;
    }else if(node.nodeType===1){
      for(const key of attrs){
        const value=node.getAttribute(key);
        if(!value)continue;
        const result=translate(value);
        if(result!==value)node.setAttribute(key,result);
      }
    }
  }
  function visit(root){
    localize(root);
    if(root.nodeType!==1)return;
    const walk=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);
    while(walk.nextNode())localize(walk.currentNode);
  }
  new MutationObserver(changes=>{
    for(const c of changes){
      if(c.type==='childList')for(const node of c.addedNodes)visit(node);
      else localize(c.target);
    }
  }).observe(document.documentElement,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:attrs});
  const confirm = window.confirm.bind(window);
  window.confirm = text => confirm('Demo · '+translate(text));
})();
