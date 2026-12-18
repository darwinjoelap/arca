# Lanzamiento comercial de ARCA en arcadeo.app

Seguimiento iniciado el 17 de diciembre de 2026. Cada casilla describe un resultado verificable. Los cambios de producción requieren autorización expresa.

## Día 1 — Estabilización y pruebas

- [x] Partir de main limpio y sincronizado en bd0a102. Crear feature/arcadeo-launch.
- [x] Verificar dependencias y registrar diagnósticos en ESTADO.md.
- [x] Aplicar las migraciones desde cero y aprobar 234 pruebas en PostgreSQL 18 aislado.
- [x] Preparar CI y guía AGENTS.md.
- [ ] Verificar la primera ejecución en GitHub Actions tras autorizar la publicación.

## Día 2 — Arquitectura jerárquica, seguridad y permisos

- [x] Introducir región opcional y accesos separados, sin asignación automática.
- [x] Preparar observador, control de host, catálogo regional y consulta por período.
- [x] Probar actualizaciones en PostgreSQL y repetir auditoría.
- [x] Confirmar alcance personal de soporte y política para asociaciones históricas.

## Día 3 — Dashboard regional y directorio visual de casas

- [x] Mostrar solo casas autorizadas, navegación por capacidades y estados de acceso.
- [x] Completar consulta paginada, gestión de tipos y usuarios, adopción local con vigencias retroactivas.
- [x] Comprobar panel, directorio y observador en Chrome con tres tamaños de ventana.
- [ ] Validar en navegador accesos, revocación, exportaciones y flujos de claves.

## Día 4 — Supervisión, comparaciones y reportes consolidados

- [x] Conciliar totales, ejecución, partidas comunes, ejercicios, históricos, alertas y tendencias.
- [x] Verificar moneda, selección duplicada y exportación PDF y Excel del consolidado.
- [ ] Ampliar pruebas de traslados locales, fondos y gráficos de tendencias.

## Día 5 — Administración y dominios

- [x] Consolas general y regional, altas, asignación inicial de región, relevo y credenciales, pausa regional separada, revisión de conservación y baja controlada sobre datos de prueba.
- [x] Validar dos regiones y tres tamaños en Chrome local. Límites de autenticación central, reautenticación en consola y revocación al suspender.
- [ ] Verificar TOTP y recuperación de A-70, revisar rutas antiguas de administración, intentos detrás del proxy y sesiones ante vencimiento natural. No habilitar bajas reales hasta probar la recuperación.
- [ ] Mantener A-65 para jornada posterior. Traslado con identidad explícita, fecha efectiva, revocación del acceso anterior, nuevo perfil y credenciales propias, historial de cuotas, asignaciones y anticipos en origen. Definir cierre documentado y cuenta a cero o débito y crédito personales vinculados. Requerir decisión ante saldo negativo, obligaciones, anticipos o moneda distinta. No generar transferencia institucional automática.

### Procedimiento previo obligatorio para una baja real

1. Interrumpir escrituras de la casa, revisar pendientes sin conexión, dependencias y A-68. Si hay duda, detener la baja.
2. Solicitar a plataforma un respaldo consistente cifrado de PostgreSQL compartido con acceso restringido, fecha, referencia e integridad verificadas. No descargarlo al repositorio ni compartirlo con la región.
3. Restaurar en un entorno aislado autorizado, verificar integridad, conteos y posibilidad de recuperación selectiva sin sobrescribir otras casas. Registrar evidencia privada y referencia. Ante fallo o falta de evidencia, bloquear operativamente la baja.
4. Repetir inventario, reautenticación y confirmación explícita. Conservar evidencia y comprobar reporte y registro técnico posterior. La aplicación solo recoge la declaración y la huella de referencia. Automatizar la comprobación de copia en día 6.

### Activación futura de dominios · requiere autorización

1. Conservar el dominio anterior y la configuración de reversión. Validar titularidad, límites del plan, puerto web, DNS vigentes y colisiones de slug. Seguir [DESPLIEGUE](DESPLIEGUE.md).
2. En Railway abrir el servicio web, Settings → Networking → Public Networking → Custom Domain. Registrar arcadeo.app, admin.arcadeo.app y *.arcadeo.app para el puerto web. Copiar destinos y verificaciones de la pantalla de cada dominio. No asignarlos al cron.
3. En Cloudflare DNS → Records introducir CNAME de @, admin y * con sus respectivos destinos y los TXT de propiedad indicados. Para wildcard agregar también el CNAME de _acme-challenge con proxy desactivado. Evitar colisiones con validaciones existentes. Activar Universal SSL y comprobar emisión y renovación en Railway. Empezar con DNS only. Si se usa proxy después, comprobar Full (strict), cabeceras y redirecciones. Ver [Railway](https://docs.railway.com/networking/domains/working-with-domains) y [Cloudflare](https://developers.cloudflare.com/dns/manage-dns-records/reference/wildcard-dns-records/).
4. Tras DNS y TLS, agregar .arcadeo.app a ALLOWED_HOSTS conservando el host anterior. Mantener cookies de sesión y CSRF solo por host y seguras. Usar formularios del mismo origen. Evitar *.arcadeo.app en CSRF_TRUSTED_ORIGINS y no otorgar confianza cruzada innecesaria. Mantener SECURE_PROXY_SSL_HEADER y redirección HTTPS de producción.
5. Probar certificados de raíz, admin y dos casas, rechazos de host ajeno y subniveles, /salud/, sesión, CSRF, manifiesto /manifest/<slug>.webmanifest y PWA por origen. Verificar que el comodín admite nuevas casas sin DNS individual. Antes de redirigir o cambiar slug, sincronizar pendientes en el origen anterior y verificar la cola por usuario y organización. Reinstalar PWA en destino. No trasladar cookies, credenciales ni tokens por URL.
6. Si falla, conservar la ruta anterior, revertir DNS y variables conforme a la copia de configuración previa y comprobar ambos servicios y PostgreSQL. No forzar HSTS de subdominios ni precarga sin validar el conjunto.

## Día 6 — Monitorización, PWA, respaldos y recuperación

- [ ] Verificar salud web, PostgreSQL, cron y última copia desde la consola. Restaurar en aislamiento.
- [ ] Sincronizar pendientes del origen anterior y verificar reinstalación en Android y iPhone antes de redirigir.

## Día 7 — Validación integral y lanzamiento controlado

- [ ] Aprobar CI y pruebas con dos regiones, múltiples roles y operación sin conexión.
- [ ] Cerrar riesgos críticos, verificar reversión y obtener autorización expresa de lanzamiento.
- [ ] Verificar versión, HTTPS, autenticación y tareas tras la publicación.
