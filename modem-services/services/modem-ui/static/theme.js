'use strict';
(()=>{
 let theme='light';
 try{if(localStorage.getItem('pi-modem-theme')==='dark')theme='dark'}catch{}
 document.documentElement.dataset.theme=theme;
})();
