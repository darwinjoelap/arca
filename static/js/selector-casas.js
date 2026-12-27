(() => {
  const normalizar = texto => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  for (const grupo of document.querySelectorAll("[data-casas]")) {
    const filtros = grupo.querySelector("[data-filtros]");
    const buscar = filtros.querySelector("input");
    const filtro = filtros.querySelector("select");
    const tarjetas = [...grupo.querySelectorAll("[data-nombre]")];
    const aviso = grupo.querySelector("[data-resultado]");
    function actualizar() {
      let visibles = 0;
      for (const tarjeta of tarjetas) {
        const radio = tarjeta.querySelector("input");
        const coincide = normalizar(tarjeta.dataset.nombre).includes(normalizar(buscar.value))
          && (!filtro.value || tarjeta.dataset.filtro.includes(filtro.value));
        tarjeta.hidden = !coincide;
        if (!coincide) radio.checked = false;
        if (coincide) visibles++;
      }
      aviso.textContent = visibles ? "" : "Sin coincidencias. Revise la búsqueda y el filtro.";
    }
    filtros.hidden = false;
    buscar.addEventListener("input", actualizar);
    filtro.addEventListener("change", actualizar);
    actualizar();
  }
})();
