// Solo en el selector de administración. El código nunca se persiste en el cliente.
(() => {
  "use strict";
  const casas = document.querySelector("#casas");
  if (!casas) return;
  async function solicitar(url, datos) {
    const respuesta = await fetch(url, {
      credentials: "include", redirect: "error", cache: "no-store", referrerPolicy: "no-referrer",
      ...datos,
    });
    if (!respuesta.ok) throw new Error("Acceso denegado");
    return respuesta;
  }
  casas.addEventListener("click", async (evento) => {
    const slug = evento.target.dataset.casa;
    if (!slug || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) return;
    const host = slug + ".arcadeo.app";
    const origen = "https://" + host;
    const canje = origen + casas.dataset.canje;
    const aviso = document.querySelector("[role=status]");
    casas.inert = true;
    aviso.textContent = "Verificando acceso…";
    try {
      const {reto} = await (await solicitar(canje)).json();
      const {codigo} = await (await solicitar(location.pathname, {
        method: "POST",
        headers: {"X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value},
        body: new URLSearchParams({destino: host, reto}),
      })).json();
      await solicitar(canje, {method: "POST", body: new URLSearchParams({codigo})});
      location.replace(origen + "/");
    } catch {
      aviso.textContent = "No se pudo iniciar la inspección. Comprueba la sesión, el segundo factor y que no haya otra cuenta abierta en la casa.";
      casas.inert = false;
    }
  });
})();
