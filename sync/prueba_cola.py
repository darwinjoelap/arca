"""Prueba manual automatizada de IndexedDB con Chromium en un perfil desechable.

Ejecutar con python -m sync.prueba_cola RUTA_AL_NAVEGADOR. Solo usa loopback.
"""
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PAGINA = b"""
<!doctype html><body data-usuario="1" data-organizacion="10" data-membresia="100">
<script src="/cola.js"></script>
<script>
(async () => {
  const cola = window.ArcaOffline, sesion = document.body.dataset;
  const fila = {uuid_cliente:"prueba", _usuario:"1", _organizacion:"10", _membresia:"100"};
  const comprobar = ok => { if (!ok) throw Error(); };
  await cola.agregarPendiente(fila);
  sesion.membresia = "200";
  comprobar((await cola.contarPendientes()) === 0);
  await cola.eliminarPendiente("prueba");
  sesion.membresia = "100";
  comprobar((await cola.contarPendientes()) === 1);
  for (const [usuario, organizacion] of [["2","10"], ["1","20"], ["",""]]) {
    Object.assign(sesion, {usuario, organizacion});
    comprobar((await cola.contarPendientes()) === 0);
    await cola.marcar("prueba","error","prueba");
    await cola.eliminarPendiente("prueba");
    const intento = {...fila, _usuario:usuario, _organizacion:organizacion};
    comprobar(await cola.agregarPendiente(intento).then(() => false, () => true));
  }
  Object.assign(sesion, {usuario:"1", organizacion:"10"});
  const [registro] = await cola.listarPendientes();
  comprobar(registro._estado === "pendiente" && registro._usuario === "1");
  const enviar = window.fetch;
  for (const [status, resultado, quedan] of [[200,"otro",1],[200,"creado",1],[409,null,1],[201,"creado",0]]) {
    window.fetch = async () => ({status, json:async () => ({resultado})});
    await cola.sincronizarCola();
    comprobar((await cola.contarPendientes()) === quedan);
  }
  await enviar("/correcto");
})().catch(() => navigator.sendBeacon("/fallo"));
</script>
"""


class Prueba(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path in ("/correcto", "/fallo"):
            self.server.resultado = self.path
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/cola.js":
            ruta = Path(__file__).resolve().parents[1] / "static/js/offline-sync-core.js"
            contenido, tipo = ruta.read_bytes(), "text/javascript"
        elif self.path == "/":
            contenido, tipo = PAGINA, "text/html"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.end_headers()
        self.wfile.write(contenido)

    do_POST = do_GET


def ejecutar(navegador):
    from time import monotonic

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as perfil, HTTPServer(("127.0.0.1", 0), Prueba) as sitio:
        sitio.resultado = None
        sitio.timeout = 0.5
        opciones = [navegador, "--headless", "--no-first-run", "--disable-background-networking", "--disable-sync",
                    "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    "--user-data-dir=" + perfil, f"http://127.0.0.1:{sitio.server_port}/"]
        navegador = subprocess.Popen(opciones, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            limite = monotonic() + 25
            while sitio.resultado is None and monotonic() < limite:
                sitio.handle_request()
            if sitio.resultado != "/correcto":
                raise SystemExit("Falló la comprobación de la cola o se agotó el tiempo.")
            print("IndexedDB · aislamiento, colisión y acuse de recibo verificados")
        finally:
            navegador.terminate()
            navegador.wait(timeout=10)


if __name__ == "__main__":
    ejecutar(sys.argv[1])
