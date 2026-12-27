from decimal import Decimal, localcontext

from django.db.models import Sum
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from finanzas.models import Movimiento
from cambio.bcv import referencias_panel
from finanzas.services import resumen_saldos, tasa_vigente, totales_periodo, totales_por_caja
from organizaciones.models import Ejercicio, Membresia, Organizacion

from .auditoria import registrar
from .middleware import CLAVE_SESION
from .models import RegistroAuditoria


def service_worker(request):
    """Sirve el service worker en la raíz del sitio (no en /static/) para que
    su scope por defecto cubra todo el origen."""
    return render(request, "core/sw.js", content_type="application/javascript")


def sin_conexion(request):
    """Página de respaldo que el service worker muestra cuando no hay red."""
    return render(request, "core/sin_conexion.html")


def instalar(request):
    """Cómo poner Arca en la pantalla de inicio (en iPhone no hay aviso automático)."""
    return render(request, "core/instalar.html")


def salud(request):
    """Health check de la plataforma. Sin base de datos ni sesión a propósito."""
    return HttpResponse("ok", content_type="text/plain")


def _valorar(usd, ves, referencia):
    """Convertir únicamente el tramo ajeno a la moneda de destino."""
    with localcontext() as ctx:
        ctx.prec = 50
        return usd + ves / referencia.valor, ves + usd * referencia.valor


def _saldos_panel(organizacion, dolar, euro):
    # Sin tasa, el servicio separa los saldos nativos sin convertir cada cuenta.
    saldos = resumen_saldos(organizacion)
    saldos["convertible"] = bool(dolar or euro)
    for grupo in [saldos, *saldos["cajas"]]:
        usd, ves = grupo["usd"], grupo["ves"]
        if dolar:
            grupo["usd"], grupo["ves"] = _valorar(usd, ves, dolar)
        if euro:
            grupo["eur_usd"], grupo["eur_ves"] = _valorar(usd, ves, euro)
    return saldos


def _referencia_mes(organizacion, inicio, hoy, vistas, euro):
    """Los equivalentes históricos permanecen en usd/ves. EUR parte del importe original."""
    filas = Movimiento.objects.ordinarios().filter(
        organizacion=organizacion, estado=Movimiento.Estado.CONFIRMADO, fecha__range=(inicio, hoy)
    ).values("caja_id", "tipo", "moneda").annotate(total=Sum("monto"))
    importes = {}
    for fila in filas:
        for caja in (None, fila["caja_id"]):
            clave = (caja, fila["tipo"], fila["moneda"])
            importes[clave] = importes.get(clave, Decimal(0)) + fila["total"]
    for vista in vistas:
        caja = vista["caja"].pk if vista["caja"] else None
        for tipo, valores in vista["mes"].items():
            usd = importes.get((caja, tipo, "USD"), Decimal(0))
            ves = importes.get((caja, tipo, "VES"), Decimal(0))
            valores["eur_usd"], valores["eur_ves"] = _valorar(usd, ves, euro)


def _parte(importe, total):
    return f"{min(importe / abs(total) * 100, Decimal(100)):.1f}" if total and importe > 0 else "0"


@login_required
def inicio(request):
    """Panel principal: fondos disponibles (en Bs. o USD), lo que entró y
    salió en el mes y los últimos movimientos. Los saldos solo los ve quien
    puede ver el libro completo."""
    organizacion = request.organizacion
    if organizacion is None:
        if request.user.is_superuser:
            return redirect("plataforma:lista")
        propias = Membresia.objects.filter(user=request.user, activa=True)
        if propias.filter(Organizacion.q_vigente("organizacion__")).exists():
            return redirect("organizaciones:seleccionar")
        # Sin ninguna organización vigente: se distingue «suspendida» de «sin acceso».
        suspendida = propias.select_related("organizacion").first()
        return render(request, "core/sin_organizacion.html", {"suspendida": suspendida.organizacion if suspendida else None})

    hoy = timezone.localdate()
    referencias = referencias_panel(hoy)
    por_moneda = dict(referencias)
    usd, euro = por_moneda["USD"], por_moneda["EUR"]
    tasa, tasa_exacta = tasa_vigente(organizacion)
    # La preferencia local se conserva. Un anuncio del BCV solo valora el panel.
    if usd and usd.fecha > hoy and (not tasa or (not tasa_exacta and not tasa.organizacion_id)):
        tasa, tasa_exacta = usd, False
    membresia = request.membresia
    ve_saldos = membresia.tiene_permiso("puede_ver_movimientos")  # director y administradores incluidos

    contexto = {
        "ejercicio_activo": Ejercicio.objects.filter(organizacion=organizacion, activo=True).first(),
        "tasa": tasa,
        "tasa_exacta": tasa_exacta,
        "referencias_bcv": referencias,
        "fecha_bcv": hoy,
        "total_miembros": Membresia.objects.filter(organizacion=organizacion, activa=True).count(),
        "ve_saldos": ve_saldos,
        "moneda_inicial": organizacion.moneda_base,
    }
    if ve_saldos:
        contexto["euro_panel"] = euro
        saldos = _saldos_panel(organizacion, tasa, euro)
        inicio_mes = hoy.replace(day=1)
        recientes = (
            Movimiento.objects.filter(organizacion=organizacion)
            .exclude(estado=Movimiento.Estado.ANULADO)
            .select_related("concepto", "concepto__padre", "cuenta", "miembro", "miembro__user")
        )
        contexto["saldos"] = saldos
        contexto["mes"] = totales_periodo(organizacion, inicio_mes, hoy)
        contexto["ultimos"] = recientes[:8]
        # El panel se arma por «vistas»: el total y, si hay más de una caja,
        # una por caja (cada caja es un fondo aparte). Se cambia de una a otra
        # con las pestañas, sin recargar.
        vistas = [{
            "clave": "todas", "nombre": "Todas las cajas", "caja": None, "usd": saldos["usd"], "ves": saldos["ves"],
            "mes": contexto["mes"], "bloques": saldos["cajas"], "ultimos": contexto["ultimos"],
        }]
        if len(saldos["cajas"]) > 1:
            del_mes = totales_por_caja(organizacion, inicio_mes, hoy)
            total = abs(saldos["usd"]) if saldos["convertible"] else 0
            for bloque in saldos["cajas"]:
                bloque["mes"] = del_mes.get(bloque["caja"].pk) or {
                    tipo: {"ves": 0, "usd": 0} for tipo in ("ingreso", "egreso")}
                bloque["parte"] = _parte(bloque["usd"], total)
                if euro:
                    bloque["parte_eur"] = _parte(bloque["eur_usd"], saldos["eur_usd"])
                vistas.append({
                    "clave": f"caja-{bloque['caja'].pk}", "nombre": bloque["caja"].nombre, "caja": bloque["caja"],
                    "usd": bloque["usd"], "ves": bloque["ves"], "mes": bloque["mes"], "bloques": [bloque],
                    "ultimos": recientes.filter(caja=bloque["caja"])[:8],
                })
            contexto["por_caja"] = saldos["cajas"]
        if euro:
            for vista in vistas:
                grupo = vista["bloques"][0] if vista["caja"] else saldos
                vista.update(eur_usd=grupo["eur_usd"], eur_ves=grupo["eur_ves"])
            _referencia_mes(organizacion, inicio_mes, hoy, vistas, euro)
        contexto["vistas"] = vistas
        if membresia.puede_administrar:
            contexto["por_aprobar"] = Movimiento.objects.filter(
                organizacion=organizacion, estado=Movimiento.Estado.REGISTRADO
            ).count()
        if membresia.tiene_permiso("supervisar"):
            from finanzas.ajustes import pendientes
            fondos = list(pendientes(organizacion=organizacion).select_related("cuenta"))
            contexto["anticipos_pendientes"] = len(fondos)
            resumen = {}
            for a in fondos:
                valores = resumen.setdefault(a.moneda, [0, 0])
                valores[0] += a.por_justificar
                valores[1] += a.por_devolver
            contexto["fondos_por_moneda"] = resumen
    if membresia.tiene_permiso("ver_inventario"):
        from inventario.services import resumen as resumen_inventario
        contexto["por_reponer"] = resumen_inventario(organizacion)[1]["bajo_minimo"]
    return render(request, "core/dashboard.html", contexto)


class CambiarClaveView(auth_views.PasswordChangeView):
    """Igual que la de Django, pero apaga `debe_cambiar_clave` y lo anota."""

    success_url = reverse_lazy("inicio")

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        usuario = self.request.user
        if usuario.debe_cambiar_clave:
            usuario.debe_cambiar_clave = False
            usuario.save(update_fields=["debe_cambiar_clave"])
        registrar(self.request, RegistroAuditoria.Accion.CAMBIAR_CLAVE, modelo="Usuario",
                  objeto_id=usuario.pk, descripcion=usuario.get_username())
        messages.success(self.request, "Contraseña actualizada.")
        return respuesta


# --- Entrada -----------------------------------------------------------------
# Cada organización entra por su enlace (/<slug>/), con sus propios usuarios.
# La dirección principal queda para las cuentas de plataforma.

COOKIE_ORGANIZACION = "arca_organizacion"


class EntrarPrincipal(auth_views.LoginView):
    """Login de la dirección principal: cuentas de plataforma. Si este equipo
    ya entró antes por el enlace de una organización, se le lleva a ese login
    (así la app instalada y «cerrar sesión» vuelven al lugar correcto)."""

    redirect_authenticated_user = True

    def dispatch(self, request, *args, **kwargs):
        slug = None if getattr(request, "origen", "").endswith("arcadeo.app") else request.COOKIES.get(COOKIE_ORGANIZACION)
        if (request.method == "GET" and slug and "plataforma" not in request.GET
                and not request.user.is_authenticated and Organizacion.objects.filter(slug=slug).exists()):
            return redirect("entrada_organizacion", slug=slug)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["login_plataforma"] = True
        return ctx


class EntradaOrganizacion(auth_views.LoginView):
    def dispatch(self, request, *args, **kwargs):
        self.organizacion = get_object_or_404(Organizacion, slug=kwargs["slug"])
        if not self.organizacion.esta_vigente:
            return render(request, "registration/suspendida.html", {"organizacion_marca": self.organizacion}, status=403)
        request.organizacion_login = self.organizacion     # el backend busca el usuario dentro de esta organización
        if request.user.is_authenticated:
            if request.user.organizacion_cuenta_id == self.organizacion.pk:
                request.session[CLAVE_SESION] = self.organizacion.pk
            return redirect("inicio")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["organizacion_marca"] = self.organizacion
        return ctx

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        self.request.session[CLAVE_SESION] = self.organizacion.pk
        respuesta.set_cookie(COOKIE_ORGANIZACION, self.organizacion.slug, max_age=60 * 60 * 24 * 365,
                             samesite="Lax", secure=self.request.is_secure(), httponly=True)
        return respuesta

    def get_success_url(self):
        return "/"


def manifest_organizacion(request, slug):
    """Manifiesto de instalación propio de cada organización (A-50).

    En iPhone la app instalada no comparte las cookies de Safari: si abriera en
    «/», caería en la entrada de la plataforma, donde las cuentas de una
    organización no existen. Con este manifiesto el ícono abre en /<enlace>/."""
    import json

    from django.templatetags.static import static

    organizacion = get_object_or_404(Organizacion, slug=slug)
    iconos = [
        {"src": static(f"img/{nombre}.png"), "sizes": tam, "type": "image/png", "purpose": uso}
        for nombre, tam, uso in (("icon-192", "192x192", "any"), ("icon-512", "512x512", "any"),
                                 ("icon-maskable-192", "192x192", "maskable"), ("icon-maskable-512", "512x512", "maskable"))
    ]
    datos = {
        "id": f"/{slug}/", "name": f"ARCA · {organizacion.nombre}", "short_name": organizacion.nombre[:24],
        "description": f"Ingresos, egresos e inventario de {organizacion.nombre}",
        "start_url": f"/{slug}/", "scope": "/", "display": "standalone",
        "background_color": "#f6f3ec", "theme_color": "#1c1b1a", "orientation": "portrait-primary",
        "lang": "es-VE", "icons": iconos,
    }
    return HttpResponse(json.dumps(datos, ensure_ascii=False), content_type="application/manifest+json")


def ir_a_organizacion(request):
    """Desde la entrada principal: escribir el enlace de la organización y ir a
    su entrada. Sirve en la app instalada, que no tiene barra de direcciones."""
    import re

    texto = (request.GET.get("enlace") or "").strip().lower()
    texto = re.sub(r"^https?://", "", texto)
    partes = [p for p in texto.split("/") if p and "." not in p]   # quita el dominio si lo pegaron entero
    slug = partes[0] if partes else ""
    if slug and Organizacion.objects.filter(slug=slug).exists():
        return redirect("entrada_organizacion", slug=slug)
    messages.error(request, "No existe una organización con ese enlace. Pídeselo a tu director")
    return redirect(f"{reverse('login')}?plataforma")


def entrada_organizacion(request, slug):
    if slug != slug.lower():
        raise Http404
    return EntradaOrganizacion.as_view()(request, slug=slug)
