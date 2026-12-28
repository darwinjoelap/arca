# Lanzamiento comercial de ARCA en arcadeo.app

Seguimiento iniciado el 17 de diciembre de 2026. Cada casilla describe un resultado verificable. Los cambios de producción requieren autorización expresa.

<a id="validacion-inspeccion"></a>
## Validación controlada de inspección administrativa

1. **Publicación de la rama.** Exigir CI correcto para el SHA exacto y comprobar que solo añade documentación y el ensayo sintético sobre `86aa973`. Confirmar que web y tareas no se desplegaron. Las listas de jornadas anteriores son históricas.
2. **Antes de integrar o desplegar.** Obtener autorización expresa. Verificar la referencia de retorno, respaldo recuperable, PITR, ausencia de cambios ajenos y despliegues automáticos. Confirmar que no hay migraciones pendientes ni cambios de cuentas en el arranque. Comprobar en privado que el ID 1 tiene MFA inscrito y recuperación disponible en verificación. Detenerse si falta un requisito.
3. **Despliegue futuro.** Conservar inicialmente web en `verificacion` y tareas en `cerrado`. Integrar únicamente el SHA aprobado y controlar el despliegue manual de web. Comprobar SHA, salud del proceso y PostgreSQL, estáticos y acceso restringido en admin. El selector de inspección debe seguir bloqueado en este modo.
4. **Ensayo real pendiente.** Solo con aprobación específica para la transición, pasar web a `cerrado`, esperar el reemplazo de réplicas y comprobar la pausa en todos los orígenes. Seguir la [guía de inspección](MANTENIMIENTO.md) desde admin.arcadeo.app con MFA reciente y una casa vigente autorizada. Comprobar aviso, libro, aislamiento de cookies y bloqueo de sincronización sin enviar operaciones reales. Cerrar la sesión central y confirmar el rechazo de una nueva consulta en la casa. Revisar la bitácora sin copiar datos privados.
5. **Salida.** Si hay acceso indebido o discrepancias, detener el ensayo y mantener la pausa. Con autorización de reversión, volver a la versión previamente verificada, sin restaurar datos ni alterar el libro. Al terminar, recuperar el modo administrativo acordado, verificar salud y bloqueo de casas. No habilitar piloto ni apertura ordinaria, modificar Trinitarias o ejecutar homologaciones en esta fase.

## Día 7E.6 · Controles antes de la intervención

- [x] Mantenimiento en servidor y reapertura por identidad y origen, probado localmente. Candidato 8989ebb publicado con 457 pruebas remotas aprobadas.
- [x] Autorizados PITR, restauración temporal y copias diarias, semanales y mensuales con facturación incremental. El primer corte terminó con producción operativa.
- [ ] En la [próxima jornada](DIA_7E_6.md#proxima-ventana), confirmar otra ventana y la sincronización antes de pausar. Renovar y verificar el respaldo, activar PITR y calendarios, conciliar y retirar el clon identificado, restablecer y verificar la versión vigente.
- [x] Raíz y comodín registrados en Railway. Valores DNS conservados fuera de Git.
- [ ] Esperar autorización independiente antes de publicar los registros DNS.
- [ ] Solo con nueva autorización, integrar la referencia validada, comprobar el CI resultante, arrancar el candidato en cerrado, validar las réplicas, MFA y permisos, conciliar Arenales y realizar el piloto físico. Aplicar [la guía de mantenimiento](MANTENIMIENTO.md) en vez de la propuesta por IP de 7E.5.

## Día 7E.5 · Pendiente de intervención autorizada

Seguir el [procedimiento 7E.5](DIA_7E_5.md) junto a las comprobaciones físicas de 7E.4.

- [x] Aprobación condicionada de Pillow y verificación dirigida de dependencias, DNS solo en Cloudflare, TLS directo en Railway y alcance conservador de Arenales.
- [ ] Autorizar por separado PITR y costos o acordar alternativa y pérdida residual. Probar recuperación posterior.
- [ ] Obtener registros emitidos por Railway y verificar las altas y certificados bajo autorización. Ensayar la pausa y el acceso restringido de reapertura en todos los orígenes.
- [ ] Confirmar dispositivos, inventario offline, ventana, acceso de emergencia y responsables. Exigir autorización definitiva, copia de corte restaurada y conciliación antes de integrar.
- [ ] Validar migración, MFA, homologación autorizada y piloto físico antes de reabrir.

## Día 7E.4 · Procedimiento pendiente de autorización

Usar la [guía de corte, validación y reversión](DIA_7E_4.md). Se completaron el ensayo sintético de recuperación selectiva y la simulación privada revertida de Arenales. La propuesta de solo DNS sustituye para evaluación la combinación previa de proxy y TLS estricto. No cambiar la configuración hasta obtener aprobación.

- [ ] Resolver Pillow, mantenimiento efectivo, recuperación posterior al corte y arquitectura TLS.
- [ ] Confirmar inventario offline, restauración actualizada y homologación mínima autorizada.
- [ ] Verificar dominios, proxy, MFA y recuperación antes de abrir el piloto. Exigir validación física para ampliar el acceso.

## Día 7E.3 · Orden operativo

1. **Verificado.** El propietario confirmó que Railway App era la única aplicación instalada. Railway sigue exclusivamente main para web y tareas. La publicación de la rama no produjo despliegues.
2. **Completado por Codex.** Publicado únicamente `feature/arcadeo-launch` en `9145457dfaef3a81735c78a78f765e798ba56533`. [GitHub Actions · ejecución 51226688215](https://github.com/darwinjoelap/arca/actions/runs/51226688215) aprobó las 448 pruebas con PostgreSQL 18, las dependencias, Django y las migraciones. Se comprobaron por separado compilación y recursos estáticos del mismo SHA. No repetir el push. Un candidato distinto requiere revalidación. El CI no incluye auditoría de vulnerabilidades.
3. **Propietario.** Resolver el riesgo de Pillow y confirmar en privado las correspondencias de Arenales. El índice volvió a ofrecer 13.0.0 durante 7E.3. No se actualizó la dependencia ni se aceptó el riesgo. Probar la PWA en Android e iPhone y verificar las colas pendientes en cada dispositivo y usuario del origen anterior.
4. **Con autorización expresa.** Preparar MFA progresiva y acceso de recuperación probado. Acordar la pausa de escrituras y tareas, obtener y verificar el respaldo actualizado del corte, ensayar migración, conciliación y recuperación selectiva. Verificar la posibilidad de recuperar operaciones posteriores. Mantener deshabilitadas las bajas reales.
5. **Con autorización independiente de integración y despliegue.** Seguir el procedimiento de 7B. Coordinar web y tareas, migrar una vez, habilitar dominios, certificados, proxy y controles por host. Homologar únicamente fichas autorizadas después de simular y conciliar. Verificar los SHA, salud, BCV, saldos, acceso, reportes, PWA y sincronización antes de retirar el dominio anterior. Si falla una comprobación crítica, pausar, preservar operaciones posteriores y recuperar en una copia aislada antes de reabrir.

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

## Presupuestos regionales · antes de integrar

- [x] Ensayo aislado de 0002 y control de las tablas preexistentes. Validación local de planificación, doble revisión concurrente, permisos, cierre, versiones y formatos.
- [ ] Confirmar el alcance de casas bajo aprobación regional, el calendario de sustitución, la correspondencia de fechas y moneda de cada plantilla y el catálogo local. Revisar presupuestos previos sin vínculos antes de solicitar modificaciones.
- [ ] Con autorización expresa publicar la rama y verificar CI del SHA exacto. Aplicar el orden de DESPLIEGUE.md. Sincronizar dispositivos, detener capturas y escritores, comprobar bloqueo antes de integrar, respaldar y restaurar el corte de forma aislada y verificar PITR y WAL.
- [ ] Integrar solo el candidato aprobado, aplicar presupuestos.0002 desde web una vez, conciliar calendarios, estados anteriores, movimientos y equivalentes. Verificar perfiles, aislamiento, exportaciones y visibilidad del plan en piloto. Reanudar tareas y acceso solo tras validar.
- [ ] Si hay fallos, conservar las escrituras posteriores y todas las versiones. Antes de volver al código anterior ensayar compatibilidad de las columnas obligatorias y bloquear edición y aprobación local. El código anterior no interpreta calendarios variables ni revisión regional. No deshacer 0002 con datos nuevos. Priorizar corrección hacia adelante con respaldo y conciliación.
- [ ] Gestionar cualquier homologación pendiente en una intervención independiente con diagnóstico y autorización individual, sin altas automáticas.

## Verificación de A-98 y A-99 antes de integrar

- [ ] Comprobar CI de la rama candidata y obtener autorización de producción. Verificar disparadores, respaldo nuevo recuperable y avance de WAL. Conciliar el corte con escrituras y tareas controladas. Conservar SHA de retorno y punto PITR.
- [ ] Preparar el artefacto y ejecutar presupuestos.0002_planes_regionales una sola vez antes de que web o tareas consulten los campos nuevos. Verificar migraciones, salud, presupuestos anteriores, permisos y conciliación. Probar con datos ficticios el circuito completo y el bloqueo de aprobación local. No realizar operaciones financieras reales de prueba.
- [ ] Si falla antes de nuevas operaciones, mantener restringido y volver a la versión compatible conservando el esquema aditivo. No permitir aprobaciones locales de expedientes regionales. Con actividad posterior, preservar versiones y operaciones, conciliar en copia aislada y corregir hacia adelante. No desmigrar ni restaurar sobre datos posteriores.
- [ ] Una vez verificada la compatibilidad, intervenir solo la ficha autorizada mediante edición individual. Comprobar de nuevo casa, región, identificador, etiqueta heredada exacta, ausencia de cargos y de usuario, cuenta e historial. Ante divergencia detener. Conciliar misma ficha, cuenta, saldos, movimientos, usuarios y demás miembros. Registrar únicamente cambio de tipo, su historial y bitácora. Sin activar acceso.

### Cambios para los manuales

Los tres ejemplares locales identifican edición 1.0 para 4174aa9. Cotejar con edición 2.0 antes de publicar erratas.

- Administración regional, páginas 9 a 11 y 16. Distinguir Análisis del panel Presupuestos en /regional/presupuestos/<region_id>/. Documentar plantillas, revisión, corrección, devolución y aprobación con reautenticación. Separar consulta, gestión de plantillas, revisión, aprobación inicial, autorización de modificaciones y exportación. La descarga requiere también reportes y permiso por formato. Comparar casas exige comparar. Una residencia pendiente no habilita vinculación con una cuenta regional.
- Directiva de casa, páginas 6 y 19. En /organizacion/configuracion/miembros/ se puede conservar Residente pendiente y el Director usar Dar acceso. En /presupuestos/<id>/plan/ usar Planificación y versiones, Guardar cambios y Enviar propuesta guardada. Solo Dirección envía. Documentar devolución, reenvío y Solicitar modificación sin desplazar el aprobado. Aprobar y Reabrir localmente corresponden al circuito sin región.
- Uso personal, página 4. El acceso a Mi resumen, Mi cuenta y Por justificar requiere credenciales activas. La ficha y la cuenta personal se conservan durante la espera.

## Distribución de presupuestos · A-100

- [x] Pruebas en PostgreSQL 18 aislado, concurrencia con dos conexiones, plantillas selectivas y posteriores, asociaciones, cajas múltiples y conservación de presupuestos. Migración desde cero y desde 0002 con datos ficticios.
- [x] Actualizar copias de los tres manuales 2.1. Administración regional, capítulos 17 y 18, publicar y seguir las entregas. Directiva, capítulos 18 y 20, abrir Plantillas recibidas, completar requisitos y repartir una sola referencia. Uso personal, capítulo 10, no cambian permisos ni fondos. La guía revisada aplica al desplegar este candidato.
- [ ] Revisar diff y aislamiento de disparadores. Publicar solo con autorización y comprobar CI del SHA exacto. Ensayar 0003 en una copia reciente autorizada y conciliar antes y después.
- [ ] Obtener autorización de despliegue y confirmar sincronización y pausa. Seguir DESPLIEGUE.md §5. Cerrar web y tareas aún en la versión anterior. Verificar copia recuperable del corte, PITR y avance de WAL antes de integrar.
- [ ] Aplicar 0003 una vez desde web. Conciliar, verificar permisos y ausencia de distribución retroactiva. Comprobar las vistas regional y local sin publicar plantillas ficticias en producción. Restaurar tareas y acceso tras los controles.
- [ ] Ante incidente, detener escrituras y preservar Entrega, versiones y operaciones posteriores. La versión previa no comprueba entregas pendientes. Mantener bloqueada la publicación si se vuelve a ella. No eliminar la tabla con entregas ni restaurar indiscriminadamente. Conciliar en copia independiente antes de recuperar.
