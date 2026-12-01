"use strict";
(() => {
 const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>Array.from(r.querySelectorAll(s));
 const openModal=id=>{const d=document.getElementById(id);if(d?.showModal)d.showModal();};
 const closeModal=d=>{if(d?.open)d.close();};
 document.addEventListener("click",e=>{
  const opener=e.target.closest("[data-modal-open]");
  if(opener){e.preventDefault();openModal(opener.dataset.modalOpen);return;}
  const closer=e.target.closest("[data-modal-close]");
  if(closer){closeModal(closer.closest("dialog"));return;}
  const profile=e.target.closest("[data-profile-toggle]");
  if(profile){const menu=profile.closest("[data-profile-menu]");const panel=$(".profile-dropdown",menu);const show=panel.hidden;panel.hidden=!show;profile.setAttribute("aria-expanded",String(show));return;}
  if(!e.target.closest("[data-profile-menu]"))$$(".profile-dropdown").forEach(p=>{p.hidden=true;const t=$("[data-profile-toggle]",p.parentElement);t?.setAttribute("aria-expanded","false");});
  const pass=e.target.closest("[data-password-toggle]");
  if(pass){const input=document.getElementById(pass.dataset.passwordToggle);if(input){const show=input.type==="password";input.type=show?"text":"password";pass.textContent=show?"Ocultar":"Mostrar";pass.setAttribute("aria-pressed",String(show));}}
 });
 $$("dialog").forEach(d=>{d.addEventListener("click",e=>{if(e.target===d)closeModal(d);});});
 $$("form[data-confirm]").forEach(f=>f.addEventListener("submit",e=>{if(!window.confirm(f.dataset.confirm))e.preventDefault();}));
 document.addEventListener("keydown",e=>{if(e.key==="Escape")$$(".profile-dropdown").forEach(p=>p.hidden=true);});
 const navToggle=$("[data-mobile-nav-toggle]"),sidebar=$("#primary-sidebar"),backdrop=$("[data-mobile-nav-close]");
 if(navToggle&&sidebar&&backdrop){const close=()=>{document.body.classList.remove("mobile-nav-open");navToggle.setAttribute("aria-expanded","false");navToggle.setAttribute("aria-label","Abrir menú");};navToggle.addEventListener("click",()=>{const open=!document.body.classList.contains("mobile-nav-open");document.body.classList.toggle("mobile-nav-open",open);navToggle.setAttribute("aria-expanded",String(open));navToggle.setAttribute("aria-label",open?"Cerrar menú":"Abrir menú");});backdrop.addEventListener("click",close);sidebar.addEventListener("click",e=>{if(e.target.closest("a"))close();});window.addEventListener("resize",()=>{if(innerWidth>720)close();});}
 $$("dialog[data-modal-autopen]").forEach(d=>d.showModal());
})();
