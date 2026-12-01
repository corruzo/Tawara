/* Accessible mobile navigation enhancements. */
"use strict";
(() => {
 const body=document.body;
 const toggle=document.querySelector("[data-mobile-nav-toggle]");
 const sidebar=document.getElementById("primary-sidebar");
 const backdrop=document.querySelector("[data-mobile-nav-close]");
 if(!toggle||!sidebar||!backdrop)return;
 const close=()=>{body.classList.remove("mobile-nav-open");toggle.setAttribute("aria-expanded","false");toggle.setAttribute("aria-label","Abrir menú");};
 const open=()=>{body.classList.add("mobile-nav-open");toggle.setAttribute("aria-expanded","true");toggle.setAttribute("aria-label","Cerrar menú");};
 toggle.addEventListener("click",()=>body.classList.contains("mobile-nav-open")?close():open());
 backdrop.addEventListener("click",close);
 sidebar.addEventListener("click",event=>{if(event.target.closest("a"))close();});
 document.addEventListener("keydown",event=>{if(event.key==="Escape")close();});
 window.addEventListener("resize",()=>{if(window.matchMedia("(min-width: 721px)").matches)close();},{passive:true});
})();
