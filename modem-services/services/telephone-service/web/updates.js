'use strict';
class PhoneUpdates {
  constructor(build,reload){
    this.build=/^[a-f0-9]{64}$/.test(build||'')?build:null;
    this.reload=reload;this.pending=null;this.reloading=false;
    try{this.storage=window.sessionStorage;}catch{this.storage=null;}
  }
  restore(){
    try{
      const value=JSON.parse(this.storage?.getItem('telephone.update.draft')||'null');
      this.storage?.removeItem('telephone.update.draft');
      return value&&Date.now()-value.at>=0&&Date.now()-value.at<600000?value.draft:null;
    }catch{return null;}
  }
  observe(build,safe,draft){
    if(!this.build||!/^[a-f0-9]{64}$/.test(build||'')||this.reloading)return false;
    this.pending=build===this.build?null:build;
    if(!this.pending||!safe)return false;
    try{
      if(this.storage)this.storage.setItem('telephone.update.draft',JSON.stringify({at:Date.now(),draft}));
      else if(draft.number||draft.search||draft.alerts)return false;
    }catch{return false;}
    this.reloading=true;this.reload();return true;
  }
}
