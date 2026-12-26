(() => {
  const campo = document.querySelector('form input[type="password"][name="password"]');
  if (!campo) return;
  const grupo = document.createElement("div");
  grupo.style.cssText = "display:flex;align-items:stretch;gap:4px";
  campo.before(grupo);
  campo.style.minWidth = "0";
  campo.style.flex = "1";
  campo.spellcheck = false;
  campo.setAttribute("autocorrect", "off");
  campo.autocapitalize = "none";
  const boton = document.createElement("button");
  boton.type = "button";
  boton.setAttribute("aria-controls", campo.id);
  boton.style.cssText = "min-width:44px;min-height:44px;background:transparent;color:inherit;border:1px solid #968364;border-radius:6px;cursor:pointer";
  boton.innerHTML = '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3"/><path d="M3 3L21 21"/></svg>';
  grupo.append(campo, boton);
  function mostrar(visible) {
    campo.type = visible ? "text" : "password";
    boton.title = visible ? "Ocultar contraseña" : "Mostrar contraseña";
    boton.setAttribute("aria-label", boton.title);
    boton.querySelector("path:last-child").style.display = visible ? "" : "none";
  }
  mostrar(false);
  boton.addEventListener("click", () => mostrar(campo.type === "password"));
  campo.form.addEventListener("submit", () => mostrar(false));
  window.addEventListener("pagehide", () => mostrar(false));
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) mostrar(false);
  });
})();
