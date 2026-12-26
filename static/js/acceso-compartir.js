(() => {
  const panel = document.querySelector("[data-acceso]");
  const aviso = panel.querySelector('[role="status"]');
  const mensaje = panel.querySelector("#mensaje-acceso");
  panel.querySelector("[data-whatsapp]").addEventListener("click", () => {
    window.open("https://wa.me/?text=" + encodeURIComponent(mensaje.value),
                "_blank", "noopener,noreferrer");
  });
  panel.querySelectorAll("[data-copiar]").forEach(boton => {
    boton.addEventListener("click", async () => {
      const campo = panel.querySelector("#" + boton.dataset.copiar);
      try {
        await navigator.clipboard.writeText(campo === mensaje ? mensaje.value : campo.textContent);
        aviso.textContent = campo === mensaje ? "Datos copiados sin contraseña." : "Contraseña temporal copiada.";
      } catch {
        aviso.textContent = "No se pudo copiar. Selecciona el texto y cópialo manualmente.";
      }
    });
  });
})();
