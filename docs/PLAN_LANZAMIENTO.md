# Lanzamiento comercial de ARCA en arcadeo.app

Seguimiento iniciado el 17 de diciembre de 2026. Cada casilla describe un resultado verificable. Los cambios de producción requieren autorización expresa.

## Día 7C · Puerta de salida

- [x] Restauración aislada del respaldo de 7A, comparación por etapas y revisión de las dos migraciones de 7B.
- [x] Revisión de privilegios, privacidad, concurrencia y saldos. Simulación de homologación ficticia y reversión. 416 pruebas aprobadas.
- [x] Definir el alcance territorial de Venezuela y la inmutabilidad de ejercicios cerrados en A-85 y A-86.
- [x] Día 7E.1. Proteger cierres y validar las regresiones en PostgreSQL 18 aislado, desde cero y desde el esquema de 7D con registros ficticios.
- [x] Día 7E.2. Aprobar y ensayar las reglas de [ajustes](AJUSTES_CIERRE.md), confirmar las cuatro migraciones sobre la copia autorizada de 7A, validar las firmas, las rectificaciones, la protección personal y el bloqueo de reversión con solicitudes firmadas. 448 pruebas aprobadas.
- [ ] En el corte, revisar períodos abiertos anteriores al último cierre, saldos iniciales, arqueos, pendientes y cargos suspendidos. Llevar a cabo una recuperación selectiva con solicitudes firmadas antes de abrir. Los excesos y las salidas posteriores a un reintegro real quedan bloqueados hasta especificar su flujo.
- [ ] Dependencias. El 22 de diciembre de 2026, [PyPI](https://pypi.org/project/pillow/) y el índice de pip ofrecen Pillow 13.0.0. El [aviso del proveedor](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) identifica 13.1.0 como corregida. `pip-audit` informa CVE-2026-137940. Mantener fuera de ImageMath las imágenes no confiables y limitar el procesamiento a los recursos controlados de PDF y QR. No se encontró uso directo de ImageMath en ARCA. Repetir consulta y auditoría, validar la versión estable corregida con PDF y QR o solicitar decisión expresa antes de publicar. Riesgo pendiente de resolución.
- [ ] Revisar fichas en privado sin generar accesos. El titular y su residencia pueden registrarse después del despliegue. Revisar Pillow y verificar barreras externas antes de publicar.
- [ ] Completar [la lista de comprobación de 7C](DIA_7C.md) y el ensayo de recuperación del corte. No iniciar producción sin aprobación.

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
- [x] Implementar A-65 en día 6. Traslado con identidad explícita, fecha efectiva, revocación del acceso anterior, nuevo perfil y credenciales propias, historial de cuotas, asignaciones y anticipos en origen. Definir cierre documentado y cuenta a cero o débito y crédito personales vinculados. Requerir decisión ante saldo negativo, obligaciones, anticipos o moneda distinta. No generar transferencia institucional automática.

### Procedimiento previo obligatorio para una baja real

1. Interrumpir escrituras de la casa, revisar pendientes sin conexión, dependencias y A-68. Si hay duda, detener la baja.
2. Solicitar a plataforma un respaldo consistente cifrado de PostgreSQL compartido con acceso restringido, fecha, referencia e integridad verificadas. No descargarlo al repositorio ni compartirlo con la región.
3. Restaurar en un entorno aislado autorizado, verificar integridad, conteos y posibilidad de recuperación selectiva sin sobrescribir otras casas. Registrar evidencia privada y referencia. Ante fallo o falta de evidencia, bloquear operativamente la baja.
4. Repetir inventario, reautenticación y confirmación explícita. Conservar evidencia y comprobar reporte y registro técnico posterior. Aplicar A-72. Bajas reales deshabilitadas hasta verificación independiente.

### Activación futura de dominios · requiere autorización

1. Conservar el dominio anterior y la configuración de reversión. Validar titularidad, límites del plan, puerto web, DNS vigentes y colisiones de slug. Seguir [DESPLIEGUE](DESPLIEGUE.md).
2. En Railway abrir el servicio web, Settings → Networking → Public Networking → Custom Domain. Registrar arcadeo.app, admin.arcadeo.app y *.arcadeo.app para el puerto web. Copiar destinos y verificaciones de la pantalla de cada dominio. No asignarlos al cron.
3. En Cloudflare DNS → Records introducir CNAME de @, admin y * con sus respectivos destinos y los TXT de propiedad indicados. Para wildcard agregar también el CNAME de _acme-challenge con proxy desactivado. Evitar colisiones con validaciones existentes. Activar Universal SSL y comprobar emisión y renovación en Railway. Empezar con DNS only. Si se usa proxy después, comprobar Full (strict), cabeceras y redirecciones. Ver [Railway](https://docs.railway.com/networking/domains/working-with-domains) y [Cloudflare](https://developers.cloudflare.com/dns/manage-dns-records/reference/wildcard-dns-records/).
4. Tras DNS y TLS, agregar .arcadeo.app a ALLOWED_HOSTS conservando el host anterior. Mantener cookies de sesión y CSRF solo por host y seguras. Usar formularios del mismo origen. Evitar *.arcadeo.app en CSRF_TRUSTED_ORIGINS y no otorgar confianza cruzada innecesaria. Mantener SECURE_PROXY_SSL_HEADER y redirección HTTPS de producción.
5. Probar certificados de raíz, admin y dos casas, rechazos de host ajeno y subniveles, /salud/, sesión, CSRF, manifiesto /manifest/<slug>.webmanifest y PWA por origen. Verificar que el comodín admite nuevas casas sin DNS individual. Antes de redirigir o cambiar slug, sincronizar pendientes en el origen anterior y verificar la cola por usuario y organización. Reinstalar PWA en destino. No trasladar cookies, credenciales ni tokens por URL.
6. Si falla, conservar la ruta anterior, revertir DNS y variables conforme a la copia de configuración previa y comprobar ambos servicios y PostgreSQL. No forzar HSTS de subdominios ni precarga sin validar el conjunto.

## Día 6 — Monitorización, PWA, respaldos y recuperación

- [x] Monitor general, prueba PostgreSQL independiente, control de bajas reales, MFA, revisión de intentos y flujo regional de traslado de miembros con conciliación.
- [x] Ensayo de restauración sintético cifrado con GPG, migración desde el esquema del día 5 y validación en PostgreSQL 18 local. No acredita recuperación del respaldo de producción.
- [x] Chrome local con dos orígenes simulados, inicio de sesión, manifiesto, service worker, prueba de IndexedDB sin conexión, sincronización, repetición de UUID y conservación de pendiente de otro usuario.
- [ ] Restaurar artefacto real y validar integridad y recuperación selectiva. Incorporar evidencia autenticada al monitor. Mantener deshabilitada la baja definitiva de producción.
- [ ] Validar proxy, MFA y recuperación en preproducción, cookies de dominio, instalación real en Android e iPhone y transición de pendientes. Repetir carga con concurrencia y archivos PDF grandes.

### Guía de recuperación aislada

1. En GitHub Actions revisar Respaldo de la base y su artefacto vigente. Registrar ejecución, identificador, fecha, caducidad y SHA-256. Descargar únicamente el ZIP cifrado a una carpeta privada fuera del repositorio. Comparar la huella del ZIP antes de extraer su único .dump.gpg. Suspender si difiere.
2. Preparar una máquina o volumen desechable cifrado, sin servicios de salida, credenciales de producción ni tareas automáticas. Usar PostgreSQL 18 aislado con usuarios locales restringidos y autenticación robusta. Comprobar host, puerto, nombre y ausencia de datos previos. No usar DATABASE_URL heredada de .env.
3. El propietario introduce la frase exclusivamente en el diálogo local de GnuPG (pinentry). No enviarla por chat, línea de comandos, variables persistentes o logs. Descifrar en almacenamiento efímero privado. Comprobar la integridad GPG y el catálogo pg_restore --list. Restaurar solo en la base vacía con pg_restore --single-transaction --exit-on-error --no-owner --no-privileges. Nunca ejecutar sobre producción ni conectar la aplicación restaurada a servicios externos.
4. Verificar esquema, restricciones y relaciones, casas sin región, conteos de organizaciones, usuarios, movimientos, presupuestos e inventario, asignaciones, importes congelados y saldos. Comparar con evidencia del respaldo. Ejecutar migrate --plan, migrate --noinput, migrate --check y check con configuración aislada. Repetir controles. Comprobar acceso MFA de prueba con las claves de recuperación custodiadas cuando corresponda. Conservar solo evidencia técnica sin información privada, retirar el entorno y los temporales de forma segura.
5. Una copia disponible o una prueba de listado no equivalen a restauración. Exigir validación independiente de huella y origen antes de registrar un resultado como verificado. La aplicación no tiene permiso de descarga, escritura en GitHub ni apertura de bajas en producción.

### Activación escalonada de seguridad

- Custodiar claves Fernet independientes en gestor de secretos fuera de la base. ARCA_MFA_KEYS admite una lista separada por comas con la clave de escritura primero. Conservar las anteriores durante la rotación hasta reinscribir los factores y probar la recuperación de copias antiguas. No incluir claves en tickets, documentación ni capturas.
- Configurar inicialmente ARCA_MFA_OBLIGATORIO en falso. Inscribir desde Seguridad a cada administrador y responsable, comprobar un nuevo inicio y un código de reserva, renovar los códigos utilizados y validar un segundo administrador independiente. Solo entonces activar la obligatoriedad. La falta de clave de cifrado en cuentas inscritas bloquea el acceso. Probar recuperación y no retirar factores manualmente como atajo.
- Verificar desde preproducción la dirección del último salto de Railway y el efecto del proxy Cloudflare. Registrar solo comprobaciones sin IP personales. No confiar en redes públicas, cabeceras aportadas por el cliente ni rangos universales. Configurar ARCA_PROXIES_CONFIABLES con CIDR mínimos únicamente tras confirmar la sobrescritura de X-Real-IP. Probar redes distintas, errores, reintentos y sesiones revocadas. Consultar [cabeceras de Railway](https://docs.railway.com/networking/public-networking/specs-and-limits).

## Día 7 — Lista obligatoria para autorizar el lanzamiento

- [ ] Aprobar revisión del código, CI sobre el commit candidato, auditoría de dependencias y migración ensayada desde respaldo real. Comprobar reversión de aplicación y esquema sin pérdida de registros nuevos.
- [ ] Validar copia real descifrada, restauración y reconciliación, responsables de recuperación y objetivos de pérdida y tiempo de recuperación. Mantener bajas reales bloqueadas.
- [ ] Inscribir y comprobar MFA de todas las cuentas privilegiadas, protección y rotación de claves, códigos de recuperación, revocación de sesiones, proxy y cuotas. Revisar accesos heredados y probar delegados de otra región.
- [ ] Validar traslados personales e institucionales con datos de ensayo, perfiles de destino, obligaciones, saldos, cierres, auditoría, concurrencia y exportaciones PDF y Excel. Revisar diferencias cambiarias bloqueadas con el propietario.
- [ ] Seguir los pasos de dominios de día 5, incluidos autorización previa, TLS, cookies por host, CSRF, hosts incorrectos, continuidad en el dominio anterior, reversión y sincronización de todas las colas antiguas antes de redirigir. Probar instalación, sesión, captura y reintentos en Android e iPhone.
- [ ] Confirmar pruebas externas de disponibilidad, /salud/, /salud/postgresql/, cron BCV, alertas de respaldo y rendimiento concurrente. Dar seguimiento a HSTS antes de extenderlo a subdominios.
- [ ] Obtener autorización expresa del propietario para publicar, fusionar y desplegar. Después comprobar commit de web y tareas, HTTPS, PostgreSQL, BCV, PWA y plan de reversión.


## Control previo del día 7 · Identidad y migración

- [ ] Obtener autorización antes de revisar datos reales. Ensayar sobre copia aislada, íntegra y recuperable. Ejecutar regiones.0005 y organizaciones.0007 y 0008. La carga de datos va separada del índice por las restricciones diferidas de PostgreSQL. La migración de datos carece de reversión destructiva. Recuperar la copia previa en un entorno aislado si es necesario.
- [ ] Ejecutar `python manage.py revisar_tipos --slug <casa>` en la copia. Para una casa sin región proporcionar opcionalmente `--region <id>` como destino de comparación. Conservar el informe privado. Revisar tipos sin coincidencia, permisos, accesos, cuenta personal, administradores sin cargo definido y vigencias. Confirmar por persona y por identificador local con el propietario. No basta el nombre del tipo.
- [ ] Para Arenales queda pendiente el informe real. No aplicar reglas específicas. Tras aprobación, asignar perfiles compatibles desde la ficha de miembro, sin reemplazar usuario, credenciales ni membresía. Detenerse ante cambios de acceso o cuenta, cargos inciertos y obligaciones. Verificar antes y después conteos, referencias de movimientos, saldos por moneda, directivos e historial. Conservar los perfiles heredados.
- [ ] Confirmar todas las residencias de responsables y las opcionales de delegados. Probar el cambio de casa, la revocación del origen y la consulta autorizada desde cada dominio. Definir un procedimiento auditado de corrección de vínculos erróneos antes de su uso real.
- [ ] Mantener bloqueos previos de recuperación, seguridad, dispositivos y dominios hasta aportar evidencia.

## Estado tras 7A

Se ejecutaron diagnóstico, restauración real, conciliación, ensayo de las once migraciones, corrección auditada de residencias, paginación y pruebas locales. Los controles anteriores con casillas abiertas se cierran únicamente cuando se cumple el conjunto de sus condiciones. Revisar [el procedimiento de 7B](DIA_7B.md).

- [ ] Aprobar la región, correspondencias individuales y cualquier elevación de privilegios de Arenales. Validar residencias del equipo.
- [ ] Revisar el SHA final y confirmar de nuevo las ramas de Railway. Autorizar por separado el push para CI y el corte de producción.
- [ ] Confirmar recuperación de emergencia del administrador general, custodia de la frase nueva y claves de MFA. Comprobar proxy y límites reales. Ensayar la reversión con escrituras posteriores y fijar objetivos de recuperación.
- [ ] Validar TLS, cookies, CSRF, PWA física, sincronización de colas anteriores y monitoreo externo. Tomar y verificar un respaldo de corte actualizado.

## Día 7B complementario · Antes de publicar

- [x] Separar permisos personales locales, observación regional y plataforma. Verificar el relevo de dirección, las ocho combinaciones de consulta, HTMX, PDF, Excel y la bitácora.
- [x] Crear perfiles regionales neutros, directorio, cargos y selección individual. Verificar la sustitución concurrente, la revocación de sesiones, MFA y el aislamiento con datos de prueba.
- [x] Comprobar la migración desde regiones 0005 y organizaciones 0008 con perfiles existentes en PostgreSQL aislado. Verificar las interfaces en navegador local.
- [ ] Revisar los permisos de cada cargo heredado. Conceder expresamente miembros y transferencias cuando proceda. Revisar las casas cuyo interruptor ya esté activado, los directores y los vínculos residenciales. No homologar perfiles por nombre.
- [ ] Autorizar un candidato nuevo, repetir CI y ensayar las dos migraciones adicionales y la recuperación con una copia aislada autorizada. Antes de revertir bloquear el acceso a cuentas ajenas y al equipo en todas las instancias. El código anterior puede conceder lectura colectiva e ignorar revocaciones individuales. Conservar los cambios posteriores al corte y preferir una corrección compatible con los dos esquemas. Validar de nuevo permisos, sesiones, historial y saldos antes de reabrir.
- [ ] Mantener los controles y autorizaciones de 7A para MFA, recuperación, infraestructura, dispositivos y publicación. La política local y el alta de titulares se activan solo después de verificar en el entorno autorizado las tres entradas por dominio.
