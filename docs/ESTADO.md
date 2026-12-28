# Estado del proyecto

## Estabilización · Compartir datos de acceso

Cambio local sobre `ef55244`. Las altas de Dirección, titulares, equipo regional y miembros con acceso usan la misma confirmación. También se reutiliza al emitir una nueva clave temporal. La ficha muestra el nombre registrado, usuario, cargo, casa o región y enlace. Las casas usan su propio subdominio y ruta de entrada. Los usuarios regionales entran por el dominio raíz.

**Compartir por WhatsApp** abre el selector con el mensaje preparado. Comprobar el destinatario antes de enviarlo. **Copiar datos de acceso** toma el mismo mensaje. Ambos incluyen datos identificativos, por lo que deben compartirse solo con su destinatario. La contraseña temporal se muestra por separado y tiene su propio botón de copia. Entregarla por otro canal seguro y evitar conservarla en el portapapeles. No cambian MFA, permisos ni el cambio de contraseña obligatorio.

Chrome local con datos sintéticos, apertura de WhatsApp y portapapeles simulados a 1280, 390 y 360 px. Pendiente comprobar en Android e iPhone físicos la apertura del selector, cancelación sin envío, copias separadas y acceso correcto. Mantener la validación remota del SHA como requisito previo al despliegue.

Validación local del flujo de CI en PostgreSQL 18.6 desechable. Pasaron las 472 pruebas, incluidas las comprobaciones ampliadas de alta local, de casa y de titular. Sin migraciones nuevas. `pip check`, comprobación Django y migraciones correctas. Persisten las advertencias HSTS de subdominios y precarga en la configuración de despliegue local.

## Inspección administrativa entre dominios · cierre local

Implementación completada en `feature/arcadeo-launch` sobre `8989ebb62d123bf69e65230a8596fa8115ae7fae`. En modo cerrado, solo el superusuario activo de plataforma ID 1 con MFA vigente puede iniciar la [inspección de una casa](MANTENIMIENTO.md). El código se consume una sola vez en un máximo de 60 segundos. Cada pase de lectura dura hasta cinco minutos y se revoca al cerrar la sesión central. Sin migraciones nuevas.

La última ejecución local en PostgreSQL 18.6 aislado terminó con **472 pruebas aprobadas y 0 fallidas**, incluidas las 24 específicas de mantenimiento e inspección. Chrome 159 local completó el recorrido HTTPS con TOTP y casas ficticias. Se verificaron cookies separadas, consulta del libro, bloqueo de sincronización y revocación central. Las consultas conservaron saldos, movimientos y membresías. Solo se registraron accesos técnicos.

### Continuación · 26 de diciembre de 2026

Candidato funcional `86aa973935a306342506ddb720e7a915f21b4e57`. La preparación documental no cambia la aplicación. La publicación de la rama y el CI del SHA resultante son independientes de la integración y del despliegue. Comprobar el resultado en Actions para el SHA exacto.

**Estado observado en lectura.** Web y tareas mantienen la versión `8989ebb`. Web está en `verificacion` y tareas en `cerrado`. Las casas siguen en pausa. La verificación administrativa de plataforma y la inspección temporal de casas son modos distintos. El candidato solo admite esta última en `cerrado`. Sin prueba real de inspección en Railway.

**Próximo paso**. Seguir el [procedimiento de inspección](PLAN_LANZAMIENTO.md#validacion-inspeccion) con autorización expresa. Confirmar la inscripción MFA y la recuperación del ID 1 antes de cualquier cambio de modo. Mantener la pausa, las colas pendientes y el acceso anterior. No intervenir Trinitarias ni homologar Arenales. La reapertura requiere una decisión independiente.

Los apartados que siguen son antecedentes fechados. No reutilizar sus autorizaciones ni sus configuraciones como estado actual.

## Día 7E.7 · Lanzamiento controlado en pausa restringida · 24 de diciembre de 2026

El propietario autorizó integrar y desplegar el candidato `8989ebb62d123bf69e65230a8596fa8115ae7fae`. El avance directo dejó `main`, `origin/main` y `feature/arcadeo-launch` en ese mismo SHA. CI remoto de `main`, [ejecución 51504764835](https://github.com/darwinjoelap/arca/actions/runs/51504764835), finalizó correctamente con **457 pruebas aprobadas**. GitHub Actions de validación no desplegó servicios. Railway se controló manualmente para mantener el acceso cerrado.

### Estado al cierre del 24 de diciembre

- En el corte, web y tareas ejecutaban el mismo candidato. PostgreSQL permaneció en línea.

- `ARCA_MANTENIMIENTO=cerrado` sigue configurado en web y tareas. Salud, comprobación de PostgreSQL en admin y recursos estáticos responden según lo verificado. Las rutas de navegación, acceso, casa, cuentas personales y sincronización permanecen bloqueadas con 503 y `Retry-After: 120`, también desde el dominio Railway anterior.
- Ambos disparadores automáticos de Railway, web y tareas, permanecen desactivados durante la ventana. Los servicios anteriores fueron sustituidos por los despliegues del candidato. Hay un cambio local de configuración pendiente de documentar en Railway para poder restaurar los disparadores luego de la reapertura autorizada.
- Se verificaron 17 migraciones durante el arranque. El respaldo cifrado del corte fue descifrado por Pinentry y restaurado en PostgreSQL 18 aislado. El ensayo local completó las mismas migraciones y la simulación de vinculación conservadora de Arenales. Los datos de producción posteriores al arranque coinciden con el resultado migrado para usuarios, membresías, libros institucional y personal, presupuestos e inventario. Solo difiere el historial técnico de `django_migrations` por la ejecución real.
- PITR estaba activo. La comprobación de configuración de MFA no acredita la inscripción del operador ni la custodia de los mecanismos de recuperación.

- Los cuatro registros DNS se importaron en Cloudflare como DNS-only. Railway verificó la titularidad de `arcadeo.app` y `*.arcadeo.app`; `admin.arcadeo.app`, `arenales.arcadeo.app` y un subdominio de prueba respondieron por HTTPS con certificado válido. La última observación disponible de la raíz mostró su certificado válido. No se completó la prueba funcional de administración ni se abrió la aplicación.

Se mantuvo la pausa. El acta y el respaldo cifrado del corte se custodian fuera del repositorio. Quedaron pendientes la validación de acceso restringido, la homologación, el piloto físico y la autorización de reapertura.

## Cierre del 23 de diciembre de 2026 · Esperar una nueva ventana

El propietario autorizó PITR junto con las copias automáticas de volumen diarias, semanales y mensuales y aceptó su facturación incremental adicional. La autorización incluye la restauración independiente y la retirada del clon temporal tras identificarlo y verificarlo. **No iniciar otra interrupción hoy.** La próxima jornada debe comenzar con la confirmación de la nueva ventana y de la sincronización de todos los dispositivos. No hace falta volver a solicitar la aprobación económica si se conserva el alcance autorizado.

Se restableció la versión anterior y se concilió la restauración aislada del corte. PITR y el clon seguían pendientes en ese momento. Se registraron los dominios sin publicar DNS y se conservó el dominio anterior.

Continuar con el [procedimiento de la próxima jornada](DIA_7E_6.md#proxima-ventana). Conservar el candidato `8989ebb62d123bf69e65230a8596fa8115ae7fae` sin integrar ni desplegar. DNS y homologación de Arenales requieren autorización independiente.

## Día 7E.6 · Candidato publicado, intervención pendiente

Continuar desde [el acta de 7E.6](DIA_7E_6.md). El SHA `8989ebb62d123bf69e65230a8596fa8115ae7fae` está publicado exclusivamente en feature/arcadeo-launch, con [457 pruebas en CI](https://github.com/darwinjoelap/arca/actions/runs/51353638204) y 457 locales en PostgreSQL 18. Sin migraciones nuevas. Main sigue en bd0a102. La [barrera de mantenimiento](MANTENIMIENTO.md) se ensayó en local y aún no se encuentra en el servicio vigente.

Siguiente decisión del propietario: autorizar por separado la protección PITR de la base existente con costo, pausa, respaldo recuperable, reinicio y un clon temporal, y las dos altas de Railway para obtener los registros DNS. Confirmar hora, colas de todas las casas y custodia de la frase mediante Pinentry. Para esa intervención mantener la versión vigente y detener los escritores mediante infraestructura. PITR sigue apagado. Sin intervención de producción, publicación DNS, integración, despliegue del candidato ni homologación.

## Cierre de 7E.5 · Próxima jornada

Jornada cerrada el 22 de diciembre de 2026. Conservar `feature/arcadeo-launch` en `9145457dfaef3a81735c78a78f765e798ba56533`, con 448 pruebas aprobadas en CI. La [documentación de 7E.5](DIA_7E_5.md) queda guardada localmente, fuera del candidato.

**Primer paso al retomar.** Solicitar y esperar la autorización expresa del propietario para preparar la infraestructura. Debe cubrir la activación de PITR con sus costos y reinicio controlado, el ensayo de recuperación independiente, el alta de la raíz y el comodín en Railway para obtener los valores DNS y la preparación y ensayo del mantenimiento restringido en todos los orígenes, incluido el dominio anterior.

PITR sigue desactivado y la barrera de acceso restringido sigue sin ensayarse. Presentar los resultados y los registros DNS exactos antes de solicitar la segunda autorización para el corte. La publicación DNS, la integración en main, el despliegue del candidato, las migraciones de producción, la homologación real de Arenales y la reapertura quedan fuera de la primera autorización.

## Día 7E.5 · Preparación previa a la intervención

Consultar el [acta de 7E.5](DIA_7E_5.md) y A-93 a A-95. El candidato 9145457 y main bd0a102 coinciden con sus referencias remotas. CI de referencia de 448 pruebas. No se repitió la suite. Comprobación dirigida de Pillow satisfactoria bajo la excepción condicionada.

Railway Pro, PostgreSQL 18.7 compatible con PITR pero desactivado. Sin respaldo periódico de volumen. Último artefacto visible de Actions del 22 de diciembre de 2026 a las 15:04 UTC. Web solo tiene el dominio anterior. La aprobación de DNS directo y homologación conservadora es funcional. Faltan autorización de infraestructura, valores DNS emitidos, recuperación posterior acreditada, ensayo de mantenimiento y piloto restringido, dispositivos, MFA y evidencia de corte. Ninguna intervención ejecutada.

## Día 7E.4 · Preparación local pendiente de autorización

El candidato y su CI se conservan. El [procedimiento de 7E.4](DIA_7E_4.md) registra recuperación selectiva en PostgreSQL 18.6 aislado con dos casas ficticias, movimientos posteriores y un ajuste firmado. Coincidieron las 50 tablas y 325 filas. El reintento insertó cero filas. En otro clúster se simuló y revirtió la vinculación conservadora de Arenales a Venezuela sobre la copia cifrada de 7A. Se confirmó la reversión. No hubo homologación real.

Continuar únicamente con decisiones del propietario y autorizaciones de la lista de 7E.4. Pillow 13.0.0 sigue pendiente. Se propone Cloudflare solo DNS con HTTPS directo de Railway, sujeto a aprobación. Faltan controles del corte, protección de operaciones posteriores, infraestructura, MFA y piloto físico. Sin cambios en producción.

## Día 7E.3 · Rama publicada y CI remoto aprobado

El 22 de diciembre de 2026 se comprobó `feature/arcadeo-launch` en `9145457dfaef3a81735c78a78f765e798ba56533`. La última referencia local es de 448 pruebas de 7E.2. No se repitió la suite local. Antes del envío GitHub solo mostraba `main` en `bd0a102e79d3652aafd6e714725973d093c13909`, igual a la rama principal local. El candidato tiene 13 commits y 196 archivos de diferencia. En los objetos nuevos y las 45 capturas de prueba no se detectaron secretos reales, copias de datos, informes privados ni correspondencias con las fichas nominales de control.

Railway mostró únicamente producción, con dos disparadores de `darwinjoelap/arca`, ambos en `main` para web y tareas. PostgreSQL no seguía una rama. Previsualizaciones por PR desactivadas, sin cambios preparados, webhooks ni automatizaciones visibles. Los dos nombres de entorno de GitHub corresponden al mismo proyecto de Railway. El anterior figura inactivo. Los despliegues de los tres servicios mantuvieron sus identificadores y estado SUCCESS. GitHub no mostró webhooks de repositorio, PR abiertos ni flujos remotos de despliegue. El respaldo sigue programado o manual.

El propietario comprobó en la configuración del repositorio que Railway App era la única aplicación instalada. Se volvieron a verificar los disparadores, el origen y las ramas. Se creó únicamente `feature/arcadeo-launch` en GitHub, con el SHA indicado, sin forzar, sin etiquetas y sin PR. Se comprobaron ambas referencias remotas y la ausencia de despliegues del candidato. Al terminar el CI se conservaron los identificadores de despliegue de los tres servicios y el SHA de producción.

[GitHub Actions · ejecución 51226688215](https://github.com/darwinjoelap/arca/actions/runs/51226688215) terminó con éxito al primer intento para ese mismo SHA. Se usó PostgreSQL 18. Pasaron instalación, pip check, comprobaciones de Django, coherencia de modelos, migraciones desde cero y **448 pruebas en 62,600 segundos**. Persisten los avisos HSTS W005 y W021. La compilación de Python y collectstatic se verificaron por separado en una copia temporal del commit, con 191 archivos copiados, 547 procesados y manifiesto generado. El flujo remoto no ejecuta pip-audit. Permanece abierto el aviso de Pillow registrado en el plan.

Continuar con el [plan operativo](PLAN_LANZAMIENTO.md). Las evidencias privadas se conservan fuera de Git. No se autorizó integrar en main ni desplegar. No hubo cambios de infraestructura, DNS, datos reales ni homologación.

## Día 7E.2 · Antecedentes

Rama `feature/arcadeo-launch`, commit local «ARCA · Día 7E.2 · Autorización local y conciliación de ajustes de cierre», hijo de `d63dc9817bbf6d4582b203b10a29ad1ac63c89f6`. Rigen A-90 a A-92. Aprobación activa en el candidato local, con firma individual o doble según cargo. Consultar [ajustes de cierre](AJUSTES_CIERRE.md) antes de intervenir. No se publicó ni se alteró producción, la infraestructura o la homologación.

**448 pruebas aprobadas, 0 fallidas** sobre PostgreSQL 18.6 aislado. Se añadieron 15 pruebas a la referencia de 433 y se actualizó la expectativa previa sobre excesos. Django y `pip check` conformes. Sin migraciones pendientes ni cambios de modelo por generar. Se probaron PDF, Excel y QR. Persisten W005 y W021 de HSTS en la verificación local de despliegue.

Respaldo verificado de 7A restaurado con GnuPG en una instancia temporal. Tras las 13 migraciones anteriores se comprobaron por separado `core.0014`, `finanzas.0006`, `finanzas.0007` y la nueva `finanzas.0008_autorizacion_ajustes`. Sin cambios en columnas preexistentes, saldos, permisos, presupuestos o movimientos. De 146 a 156 restricciones FK y CHECK validadas. Evidencia privada fuera del repositorio. La reversión con firmas quedó bloqueada en un ensayo independiente con datos ficticios.

**Lanzamiento pendiente.** Revisar el aviso de Pillow, los casos contables protegidos y la lista de salida de 7C. Repetir respaldo y conciliación del corte. La copia utilizada carecía de anticipos y partidas, cubiertos en pruebas sintéticas. No habilitar excesos ni compensar devoluciones de reintegros sin regla específica. Detenerse hasta nueva autorización del propietario.

## Día 7E.1 · Antecedentes

Rama `feature/arcadeo-launch`, commit local «ARCA · Día 7E.1 · Protección de cierres y ajustes documentados», hijo de `4f0676bd8f9e0d7227b5233a4dfa0c5fbd3eb283`. Referencia previa de 416 pruebas. Resultado nuevo de **433 aprobadas, 0 fallidas** en PostgreSQL 18.6 aislado, incluidas 17 regresiones nuevas. Sin publicación, cambios de infraestructura, pruebas con datos reales ni homologación.

A-86 se aplica en servicios y PostgreSQL. Se conserva el cierre y se puede tramitar la solicitud desde el vale. **La aprobación de ajustes queda deshabilitada.** Solo se ensayó la contabilización con datos ficticios. El propietario debe resolver las tres decisiones de [ajustes de cierre](AJUSTES_CIERRE.md) antes de habilitar efectos financieros. Con un único director, conservar la solicitud pendiente.

Se validaron Django, dependencias con `pip check`, coherencia de modelos y migraciones desde cero y desde el esquema de 7D. El ensayo sintético conservó ejercicios, cuentas, movimientos, anticipos, presupuestos y partidas, con saldo de 90 USD antes y después. Reversión y reaplicación sin ajustes verificadas. Con una solicitud, la reversión de finanzas.0007 quedó bloqueada y el registro se conservó. Persisten las advertencias HSTS W005 y W021 de la comprobación local de despliegue. Antes de publicar siguen pendientes el ensayo con copia autorizada, las decisiones contables y los controles de 7C y 7D. A-85 y A-87 a A-89 permanecen vigentes.

## Día 7D · Antecedentes

Retomar en `feature/arcadeo-launch` desde el commit local «ARCA · Día 7D · Decisiones sobre cargos, homologación y cierres», hijo de `7598e50`. Solo documentación. La referencia sigue siendo de 416 pruebas del día 7C.

Vigentes [A-85 a A-89](DECISIONES.md). La región inicial es Venezuela. Plataforma podrá registrar al titular después del despliegue y la residencia se verificará por separado. La identidad del titular no bloquea el despliegue. Quedan pendientes la aprobación de la [propuesta contable](AJUSTES_CIERRE.md), la implementación de la protección de cierres, la revisión privada de fichas y los demás controles de salida de 7C.

Comprobación puntual de formularios, servicios y modelos. El alta actual exige director y usuario. Subdirección y Secretaría son opcionales y el director puede nombrarlas posteriormente. La base limita la dirección a una por casa. No se requiere crear miembros ficticios. Si se quisiera admitir altas sin director, el flujo actual sería incompatible. No se cambió el código.

La edición de una ficha sin usuario rechaza un tipo regional que requiera acceso. En Arenales conservar esa ficha pendiente con su configuración personal e historial. No generar credenciales ni asignar cargos automáticamente. El nombramiento y la habilitación de acceso son trámites independientes.

## Antecedentes del día 7C

Aprobadas [A-85 y A-86](DECISIONES.md). La región inicial será Venezuela, exclusivamente territorio venezolano. Los ejercicios cerrados son inmutables. Antes de implementar, revisar la [propuesta contable](AJUSTES_CIERRE.md). La protección completa sigue pendiente y bloquea el lanzamiento. Confirmar las fichas individuales en la hoja privada fuera de Git sin inferir la identidad del titular. Sin homologación ejecutada. Pillow 13.0.0 sigue fijada y pendiente de revisión antes del lanzamiento. La referencia de 416 pruebas corresponde a 7C.

## Día 7C · Auditoría y punto de continuación

Retomar en `feature/arcadeo-launch`, desde el commit local **ARCA · Día 7C · Integridad financiera, privacidad y validación del candidato**, hijo de `b87f352a11ddac0ea65d1c3b5937b4822108d65a`. Recuperar el SHA exacto con `git log -1 --format=%H --fixed-strings --grep="Día 7C · Integridad financiera" feature/arcadeo-launch`. La rama principal permanece en `bd0a102e79d3652aafd6e714725973d093c13909`.

**Detenido para aprobación del propietario.** Leer [auditoría y controles de salida](DIA_7C.md). La referencia fue de 397 pruebas. Pasaron las 416 finales en PostgreSQL 18 aislado. El ensayo de la copia cifrada de 7A incluyó `organizaciones.0009` y `regiones.0006` sin diferencias contables ni permisos individuales nuevos. No se agregaron migraciones. Se validó la simulación de correspondencias únicamente con fichas ficticias. Los diagnósticos y saldos reales permanecen fuera de Git.

La revisión posterior del propietario figura al inicio del documento. Sigue pendiente la homologación. Resolver el aviso de Pillow y completar las verificaciones externas. Cada publicación, integración, cambio de infraestructura y despliegue necesita autorización expresa. No se modificó producción.

## Día 7B complementario · Privacidad y administración regional

### Punto de continuación

Retomar en `feature/arcadeo-launch` desde el commit local **ARCA · Recuperación del día 7B complementario — privacidad y administración regional**, hijo directo de `bdf935e9d0decca717a795a49dfe78b9c87494e7` (7A). Para obtener el SHA exacto de recuperación aunque la rama avance, ejecutar `git log -1 --format=%H --fixed-strings --grep="Recuperación del día 7B complementario" feature/arcadeo-launch`. La rama principal se mantiene en `bd0a102e79d3652aafd6e714725973d093c13909`.

El cierre incluye la revisión del diff y el commit local. El informe conjunto recoge la validación previa al commit. No se publicó la rama, no se alteró la infraestructura y no se modificaron datos reales. La última suite local aprobó las 397 pruebas.

**Próximo paso al reanudar con el propietario.** Revisar la matriz de permisos y resolver las decisiones pendientes de Arenales a partir del informe privado. Confirmar región, titular, residencia y correspondencias individuales. Tratar el nombramiento de la subdirección y la lectura de cuentas ajenas como decisiones independientes. Preservar las cinco configuraciones de cuenta personal y dejar sin asignar el tipo heredado 6. La homologación sigue pendiente de autorización expresa.

Antes de publicar se requiere autorización independiente. Quedan pendientes el ensayo de las dos migraciones con una copia actual autorizada, la validación remota del SHA candidato y los controles de recuperación, MFA, dominios y dispositivos de [DIA_7B.md](DIA_7B.md).

### Trabajo verificado

- Plataforma conserva el observador y la gestión de regiones. La ficha de cada región permite cambiar la denominación del titular. En Usuarios y permisos se consultan los accesos y se administra la titularidad con reautenticación y revocación de sesiones.
- El titular gestiona su equipo, cargos y excepciones individuales en nueve grupos. La residencia se mantiene independiente. Las decisiones A-82 a A-84 definen las autorizaciones, el alcance histórico y las operaciones reservadas.
- El director controla la lectura local de cuentas ajenas por persona. La supervisión regional autorizada y la de plataforma son independientes. La nueva descarga regional genera estado de cuenta o resumen por casa. La sincronización conserva su ámbito institucional.
- Migraciones `organizaciones.0009` y `regiones.0006`. En PostgreSQL 18 desechable se aplicaron desde cero y desde el esquema de 7A con datos ficticios. Se mantuvieron un perfil anterior con permisos, su acceso y el interruptor previo de la casa. Solo se crearon los dos perfiles ausentes, sin permisos. La copia real y el respaldo de 7A quedaron intactos.
- Línea base de 367 pruebas aprobadas. Suite final de 397 aprobadas con 30 adicionales. Se actualizaron expectativas y formularios anteriores para exigir permisos específicos y reautenticación. Sin migraciones pendientes ni cambios de modelo sin migración. `pip check` correcto. `check --deploy` mantiene W005 y W021 de HSTS. El fallo simulado de bitácora debe impedir la consulta o la concesión.
- Navegador local con perfiles ficticios y tres tamaños de ventana. Directorio, búsqueda, herencia de cargo, selección individual e interruptor local comprobados. La verificación física de PWA y la validación remota siguen pendientes.

Revisar el [informe conjunto y la matriz](CIERRE_7B_COMPLEMENTARIO.md) y el [procedimiento de publicación y recuperación](DIA_7B.md). El punto de recuperación se conserva en local. El lanzamiento sigue pendiente de aprobación.

## Día 7A · 18 de diciembre de 2026

Recuperación del día 6 complementario en ea998de. Referencia local, remota y desplegada bd0a102. No se publicó la rama ni se modificó producción. El único workflow solicitado fue el [respaldo manual 50382354523](https://github.com/darwinjoelap/arca/actions/runs/50382354523), correcto. El artefacto 17264952329 se creó el 18/12/2026 a las 20:31:22 UTC, con vencimiento el 17/01/2027 a las 20:31:22 UTC.

- ZIP de 56.458 bytes verificado frente al SHA-256 de GitHub `9016f266a8c9ad4b1af6b2c8862471f43fc8e522b7e15d488309a5a57ebad362`. SHA-256 del GPG extraído `d8a52ba23a704e0142a5c8c16df6ebad3fd93441e45e9029d8a159dfbeb268c9`. GnuPG con Pinentry local, pg_restore transaccional en clúster PostgreSQL 18 con SCRAM de loopback y directorio temporal retirado. El artefacto anterior 17232936917 se conserva. No se dispone de su frase y la nueva no sustituye la anterior para datos ya cifrados.
- Ensayo sintético desde el código bd0a102 y ensayo real. Once migraciones aplicadas en cada copia. Comparación de conteos y huellas de las columnas originales de 27 tablas de negocio sin diferencias, sin referencias cruzadas detectadas entre tablas con organización, sin índices inválidos ni restricciones FK sin validar. Saldos de cuentas y membresías verificados antes y después y contrastados con los servicios del candidato. Inventario con datos cubierto por el ensayo sintético. No se ejecutó ninguna asignación regional. La propuesta nominal y los recuentos privados permanecen fuera de Git.
- 357 pruebas iniciales en 26,464 s. 367 finales en 29,951 s sobre PostgreSQL 18 desechable. Diez nuevas pruebas de residencia, corrección concurrente, navegación de cargos, segundo factor, reautenticación, expiración y paginación. Sin migraciones nuevas en 7A. Django check y migraciones correctos. Persisten security.W005, security.W021 y una comprobación silenciada. Aviso de staticfiles en pruebas y escenarios simulados de fallo BCV y conexión PostgreSQL. pip check correcto y pip-audit sin vulnerabilidades conocidas en requirements.txt fijado, sin resolver dependencias adicionales. Pendiente endurecer integridad de paquetes con hashes.
- Directorio paginado de 30 fichas. En el ensayo local, 20 consultas SQL con 250 y 5.000 fichas. Con cuatro clientes las 16 lecturas fueron correctas. Exportación sintética de 5.000 filas mediante los generadores regionales en 1,163 s para Excel y 2,966 s para PDF. Verificación de 5.000 valores numéricos en Excel y delimitadores del PDF. No son garantías de rendimiento de producción ni validación visual de todas las páginas.
- Chrome local con dos orígenes simulados. Login, manifiesto, registro de worker, desconexión, envío, reintento sin duplicidad y conservación de la cola de otro usuario. Quedan las pruebas físicas y la transición por HTTPS real.
- Railway informó web y PostgreSQL en línea y tareas correcto, sin fallos informados en 24 horas. Web y tareas vinculados a main. GET de /salud/ sobre arca.up.railway.app respondió 200. El proceso no acredita por sí solo la conectividad SQL. Los registros de tareas muestran tasa BCV nueva el 17/12 a las 21:04 UTC e igual a las 23:04 UTC y el 18/12 a las 11:02 UTC, con fecha efectiva 18/12. Ningún dominio personalizado activo en web durante la comprobación.
- [Plan y reversión del día 7B](DIA_7B.md). No autorizar el corte hasta resolver los puntos abiertos. A-72 sigue vigente. La restauración no habilita eliminaciones reales.


## Día 6 complementario · Identidad y tipos de miembro

Punto de recuperación local 050b8fb. En PostgreSQL 18 desechable pasaron las 340 pruebas iniciales en 25,719 s y las 357 finales en 32,968 s. Django check sin incidencias nuevas y una comprobación silenciada. Sin cambios de esquema pendientes. Continúan security.W005, security.W021, aviso de staticfiles y simulaciones de fallos BCV y PostgreSQL. Sin dependencias nuevas.

En Miembros del centro regional se consultan distribución, residentes, historial, traslados e ingresos confirmados. El responsable publica perfiles y vincula identidades verificadas. Véanse A-77 a A-79. Chrome local con datos ficticios verificó la búsqueda y el ancho en escritorio, tablet y móvil. Hay seis [capturas](capturas-dia6-identidad/). Tras los tres resultados correctos, WSGI registró una conexión cerrada por Chrome al terminar.

Migraciones regiones.0005, organizaciones.0007 y 0008. En el ensayo desde el esquema previo se detectó y corrigió la creación de un índice con eventos de restricciones pendientes. Repetido con éxito con un tipo ficticio Residente, una membresía sin usuario y permiso local de reportes. El diagnóstico identificó la coincidencia y la diferencia de permisos. Se conservaron la referencia original y sus permisos sin crear cargos retroactivos.

Pendientes de validación del propietario la homologación real de Arenales y las residencias. No se consultaron datos reales. Los perfiles heredados siguen disponibles para traslados entre fichas heredadas hasta su revisión. Revisar la escala del directorio, que todavía carga el conjunto filtrado completo, y definir corrección de vínculos. Se puede avanzar a verificación del día 7. Continúan los bloqueos de lanzamiento del día 6.


Se trabaja por fases, como en Edumia: una fase se cierra aquí antes de abrir la siguiente.

## Día 6 · Seguridad y continuidad · 18 de diciembre de 2026

- Commit de recuperación del día 5 d0b7efe. Línea base de 317 pruebas en 40,120 s. Resultado final de 340 aprobadas en 41,685 s sobre PostgreSQL 18 desechable. Se corrigieron el conteo de redirecciones como login y la identificación del entorno bajo override_settings. Migración regiones.0004_respaldo_factor_trasladomiembro. Dependencias existentes, pip check correcto y sin migraciones pendientes. Persisten security.W005, security.W021, un chequeo silenciado de configuración, aviso staticfiles y la prueba BCV sin red. No se incorporaron dependencias.
- En GitHub Actions se consultó [ejecución 50310290979](https://github.com/darwinjoelap/arca/actions/runs/50310290979), exitosa para bd0a102. Artefacto 17232936917 disponible de 56.460 bytes, creado 2026-12-18 13:59:31 UTC y con caducidad 2027-01-17 13:59:30 UTC. Retención configurada de 30 días. Digest comunicado por GitHub 073266622bb6dfddb5e7ead9803aa3017aaa1893dbf3ac4bf7fd6430cca57f81. Pendiente verificación independiente del archivo y frase del propietario mediante pinentry. No se descifró ni restauró la copia real.
- Ensayo sintético con pg_dump custom, GPG AES256, descifrado y comparación binaria exacta, pg_restore transaccional en otra base vacía del clúster temporal. La primera ejecución falló al iniciar gpg-agent y se corrigió la ruta local. Se partió de regiones.0003. Dos organizaciones (una sin región), dos usuarios, dos membresías, dos movimientos, dos presupuestos y dos artículos se conservaron tras aplicar 0004. Mismo número de tablas antes de migrar, FK validadas y movimientos cotejados con cuentas, ejercicios e importes.
- Chrome local en dos orígenes loopback con hosts simulados. Inicio de sesión, manifiesto por casa, instalación del service worker, API IndexedDB, desconexión, sincronización con un movimiento, UUID repetido sin duplicación y conservación de un pendiente de usuario distinto. Chrome no indicó errores de instalabilidad. Sin instalar la aplicación en el sistema ni probar dispositivos físicos.
- Ensayo local con 60 casas, 6.000 movimientos y 400 transferencias. Detalle de movimientos pasó de 3.576.868 bytes y 1,980 s a 43.258 bytes y 0,290 s, con 27 consultas tras paginar. Bandeja de 129.768 bytes y 0,304 s a 20.463 bytes y 0,104 s con 18 consultas. Directorio administrativo paginado en 30 casas, 15 consultas y 0,058 s. Excel completo en 5,517 s y 26 consultas. Mediciones individuales sin concurrencia de carga. No extrapolar a producción.
- Monitor, MFA y traslado de miembros implementados localmente. Sin cambios de infraestructura. Quedan por verificar respaldo real, activación de MFA, proxy, dominios, cron y dispositivos. No autorizar lanzamiento hasta cumplir la lista del día 7.

## Día 5 · Administración general y regional · 18 de diciembre de 2026

- Recuperación local del día 4 en 6bddaae. Referencia de 298 pruebas repetida. Suite final en PostgreSQL 18 temporal con 317 pruebas aprobadas en 39,767 s. Se corrigieron un bloqueo FOR UPDATE sobre relación opcional, el orden de autorización de un alta privilegiada y las fechas de dos ejercicios de prueba.
- Nuevas migraciones core.0013_usuario_version_sesion, organizaciones.0006_organizacion_suspendida_region y regiones.0003_intentos. Aplicadas desde cero, sin migraciones pendientes. pip check y check correctos. Persisten security.W005, security.W021, un chequeo silenciado en configuración, aviso de staticfiles ausente y BCV sin red durante prueba. Normalización CRLF a LF en Windows.
- Consola general en /regional/administracion/0/ del host admin y regional en /regional/administracion/<id>/ del host central. Enlaces a administración de regiones, accesos y suscripciones. Altas, cambio de director, pausa regional, histórico administrativo de la consola y revisión de baja. Solo bajas ficticias dentro de las pruebas. Sin operaciones de infraestructura.
- [Capturas del día 5](capturas-dia5/). Chrome local sobre servidor de pruebas en loopback con host simulado, sesiones de prueba y datos ficticios. En 1440 × 1050, 820 × 1180 y 390 × 844 se abrió el alta, se filtró por Arenales y se entró en la ficha desde ambos perfiles. Se abrió la revisión regional sin enviarla. Sin desbordamiento horizontal detectado. No valida DNS, certificados ni cookies de producción.
- Pendientes MFA, verificación automática del respaldo, traslados de miembros y cuentas personales, monitorización, validación en infraestructura y comprobación de restricciones de red. El acceso a la consola no habilita acciones en el observador.

## Cierre del día 4 · ARCA · 18 de diciembre de 2026

- Referencia repetida de 284 pruebas. Suite final de 298 pruebas aprobadas en 34,557 s sobre PostgreSQL 18 temporal. Incluye dos confirmaciones concurrentes con conexiones independientes, una sola acreditación, USD y VES, ejercicios cerrados, devolución, reversión, cortes mensuales, selección parcial, permisos, históricos y comparación libre.
- Nueva migración finanzas.0005_transferencia_eventotransferencia_and_more, solo estructuras nuevas. Aplicada desde cero. Sin cambios de modelos pendientes. Dependencias y check correctos. Persisten security.W005 y security.W021 en check --deploy, un chequeo silenciado previamente, aviso staticfiles y prueba BCV sin red.
- /libro/transferencias/ desde Traslados para director y administrador local. Eventos separados con bitácora, cuenta destino elegida en la recepción, rechazo sin acreditar y devolución confirmada en origen. La reversión genera un envío inverso completo. Saldo local, arqueos, libro de cuenta y fondos regionales incorporan eventos. No se cambiaron movimientos anteriores.
- /regional/analisis/ incluye estado de casas para usuarios autorizados, transferencias al corte, alertas, gráfico mensual y dos intervalos libres con PDF y Excel. Sin reactivar el observador suspendido. Las capturas anteriores corresponden al primer corte. Queda validación interactiva del cierre, escala y administración A-63 a A-65. Sin despliegue.

## Primer corte del día 4 de ARCA · 18 de diciembre de 2026

- Punto de recuperación local del día 3 en 8f478cf. Línea base de 273 pruebas. Al cierre, 284 aprobadas en 30,376 s con PostgreSQL 18 temporal. Dependencias correctas, migración desde cero, check, migrate --check y makemigrations --check --dry-run correctos. Sin migraciones nuevas.
- Persisten security.W005 y security.W021 en check --deploy, un chequeo silenciado por la configuración, aviso de staticfiles ausente y mensaje BCV sin red en pruebas. En Windows Git avisa de normalización CRLF a LF. No se alteró el despliegue.
- /regional/analisis/ con región explícita, estado por casa, gráfico de ingresos y egresos, meses, diferencias mensuales, conceptos, ejecución por partida, anticipos, alertas y detalle según permisos. PDF y Excel por informe. Se comprobó que dos casas no aumentan el número de consultas frente a una en el caso de prueba.
- [Capturas de Chrome](capturas-dia4/) sobre HTML del cliente de pruebas Django, recursos locales y datos ficticios, con marco de 390 px para móvil. Falta navegación interactiva integral, carga a escala y paginación del detalle.
- Las decisiones que estaban pendientes en este corte se resolvieron en A-59 a A-65.

## Día 3 de ARCA · 18 de diciembre de 2026

- [x] Recuperación local del día 2 en dd7a4f9. Línea base de 259 pruebas en PostgreSQL 18 aislado. Resultado final de 273 aprobadas en 15,782 s, 14 nuevas, cero fallos. Migración regiones.0002 aplicada en aislamiento y sin cambios pendientes. Persisten W005, W021, auth.W004 silenciada y el aviso de staticfiles local.
- [x] Panel por región con casas vigentes e inactivas, usuarios, flujos, saldo nativo y anticipos. Las consultas se agrupan por casa. El directorio conserva filtros y muestra nueve casas por página. El resumen financiero excluye casas inactivas.
- [x] Observador HTML, filtros por sección, paginación y estado de ingresos y egresos en pantalla, PDF y Excel. El soporte también consulta cuentas personales mediante el registro técnico privado. No se crearon permisos de escritura ni membresías para observar.
- [x] Formularios regionales de usuarios, tipos y catálogo. Desde /organizacion/catalogo/ el director puede crear o vincular un concepto y ver su historial. Para elegir montos se conserva el editor local de presupuestos en borrador.
- [x] Historial de vigencias por concepto y fecha. Se verificaron clasificación retroactiva, ausencia de duplicados y conservación de los registros originales. Las asociaciones previas sin fecha toman la fecha local al aplicar la migración. Revisar este criterio antes de migrar datos reales.
- [x] Chrome local con datos ficticios en PostgreSQL temporal. Panel, directorio, observador, usuarios, tipos, catálogo regional y reportes en 1440 × 990, 820 × 1180 y 390 × 844. Se verificó búsqueda y regreso a la selección. En móvil se sustituyó la tabla de movimientos por fichas. [Capturas del día 3](capturas-dia3/).
- [ ] Día 4. Completar conciliación de partidas, ejecución consolidada, comparaciones, tendencias, alertas y exportaciones entre casas. La clasificación temporal está disponible como servicio. No se muestran resultados simulados.
- [ ] Continuar pruebas de autenticación real, flujos de credenciales y adopción local en navegador. Las capturas usan sesión de prueba y no validan DNS o TLS.

## Día 2 de ARCA · 18 de diciembre de 2026

- [x] Punto de recuperación local 6a5c697. La línea base volvió a aprobar 234 pruebas en PostgreSQL 18.
- [x] Resultado final en PostgreSQL 18 aislado, 259 aprobadas (234 existentes y 25 nuevas) en 15,279 s. Se comprobó que una asociación regional no cambia la partida ni el estado de un presupuesto aprobado. Sin migraciones pendientes. En la primera ejecución ampliada se corrigió la prueba de auditoría para distinguir el evento global de login de las consultas observadoras.
- [x] Migración aditiva regiones.0001 y organizaciones.0005. Se probó una organización creada en organizaciones.0004, conservando nombre, enlace y región nula al actualizar. No se asignaron organizaciones reales.
- [x] Administración de regiones desde Django Admin y asignación inicial explícita. Altas y suscripciones desde plataforma. Cuentas regionales nuevas, tipos y permisos independientes. No hay transferencia automática entre regiones.
- [x] Observador por origen con registro privado de soporte. Consulta JSON por sección y estado de ingresos y egresos por casa en PDF o Excel. Comparación por intervalo como servicio interno.
- [x] Catálogo opcional con referencia monetaria y selección por casa. Asociación local por POST en /organizacion/catalogo/<concepto_id>/<partida_id>/ sin crear conceptos.
- [x] Se retiraron de Admin las consultas financieras, presupuestos, bitácora y edición directa de membresías, tipos locales y ejercicios. Los usuarios gestionados en Admin se limitan a plataforma. Se mantienen la tasa global y la configuración de organizaciones. La recuperación por correo está bloqueada.
- [x] pip-audit por identificador distinto y paquete dio 74 identificadores en 91 entradas iniciales (certifi 1, Django 15, Pillow 55, soupsieve 3). No se equiparan avisos con vulnerabilidades explotables en la aplicación. Revisar especialmente peticiones TLS, procesamiento de imágenes y selección de HTML del BCV. Django 5.2.20 y certifi 2026.10.18 dejaron 58 identificadores. Se validaron Pillow 13.0.0 y soupsieve 4.0 en un entorno separado con 234 pruebas antes de incorporarlos. pip check y auditoría final de las versiones fijadas sin hallazgos.
- [ ] Antes del lanzamiento, probar en navegadores reales y revisar orígenes de confianza. PWA, caché de recursos, IndexedDB, almacenamiento local y sesión pertenecen al origen. En cada dispositivo conservar la instalación anterior, revisar y sincronizar pendientes con la identidad original, comprobar confirmación y cola vacía, instalar la nueva PWA desde la casa y verificar el manifiesto. No borrar datos ni redirigir automáticamente.
- [ ] Evaluar limitación compartida de intentos por identidad y origen con expiración y protección contra bloqueo abusivo. Priorizar MFA para plataforma y responsables con recuperación verificada. No están activadas estas medidas. Continúan W005 y W021, auth.W004 silenciada, aviso local de staticfiles y BCV simulado sin red.
- [ ] Completar directorio, interfaz de adopción, ejecución, alertas, estadísticas, acceso multirregional administrable, recuperación regional y monitorización real de servicio y respaldos. No activar DNS ni HTTPS desde esta rama.

## Hecho — Fase 0 (infraestructura) y Fase 1 (organizaciones y acceso)

- [x] Proyecto Django 5.2 con settings `base` / `local` / `production` / `test` y `Procfile` para Railway
- [x] Usuario propio (`core.Usuario`) desde la primera migración
- [x] App `organizaciones`: `Organizacion`, `TipoMiembro`, `Membresia`, `Ejercicio` y el abstracto `ModeloDeOrganizacion`
- [x] Organización activa por petición (`core/middleware.py`) y control de acceso por permiso (`core/mixins.py`)
- [x] Director = dueño (`Membresia.es_dueno`), uno solo por organización; administradores nombrados por él
- [x] Interruptor `director_ve_cuentas_personales`, solo en el panel de plataforma, con registro en bitácora
- [x] Pantallas del director: datos, tipos de miembro, miembros, ejercicios, bitácora
- [x] Clave temporal obligatoria de cambiar al primer ingreso
- [x] App `cambio` (tasa global, la carga el superadmin) con sus pruebas de Edumia
- [x] Paleta carbón / latón / marfil, logo e iconos de PWA; Bootstrap, iconos y htmx servidos desde `static/vendor/`
- [x] 53 pruebas, incluidas las de aislamiento entre organizaciones

## Línea base del 17 de diciembre de 2026

- [x] main local limpio, GitHub y despliegues web y tareas coinciden en bd0a102. Rama local feature/arcadeo-launch.
- [x] Python 3.13.7 en .venv. Versiones iguales a requirements.txt y pip check sin conflictos.
- [x] PostgreSQL 18 temporal en loopback, independiente de producción. Se corrigió la inicialización local usando un archivo efímero de contraseña en lugar de --pwfile=-. Django creó y eliminó test_arca_d1. Clúster detenido al terminar.
- [x] makemigrations --check --dry-run sin cambios. migrate desde cero y migrate --check correctos en la base aislada. No se inspeccionó el esquema de producción.
- [x] 234 de 234 pruebas aprobadas en 30,167 s, sin errores ni omisiones. Aviso de directorio staticfiles ausente y mensaje de BCV sin red durante la suite. No acreditan el estado del cron real.
- [x] check sin incidencias visibles, una silenciada. check --deploy con ajustes de producción y variables locales informó security.W005 y security.W021. Evaluar HSTS para subdominios y precarga tras validar HTTPS de todos los dominios.
- [x] CI preparada en .github/workflows/validacion.yml. Pendiente primera ejecución remota.
- [ ] Revisar 91 entradas de pip-audit -r requirements.txt --no-deps --disable-pip, con duplicados, en certifi 2026.7.22, Django 5.2.17, Pillow 11.0.0 y soupsieve 2.10. Validar aplicabilidad y compatibilidad de parches el día 2. No se actualizaron paquetes.
- [x] A-07 y A-37 revisadas el día 2 por autorización del propietario. Consultar A-52 a A-56.
- [ ] Railway responde 200 en /salud/ sin consultar la base. En la auditoría arcadeo.app no resolvía y web no tenía dominio personalizado. Revisar la referencia fija en core/views.py y preservar los pendientes offline del origen anterior.

Ver [plan de lanzamiento](PLAN_LANZAMIENTO.md). Las cifras siguientes corresponden a hitos históricos.

## Hitos iniciales

- [x] Pruebas contra PostgreSQL: las 53 pasan (2026-10-05).
- [x] Git inicializado y servicios desplegados en Railway.

## Hecho — Fase 3, parte 1 (libro de caja)

- [x] App `finanzas`: `Caja`, `Cuenta`, `Concepto` (dos niveles) y `Movimiento`
- [x] Registro de ingresos y egresos, con concepto de la lista o libre, miembro o tercero, y referencia
- [x] Vale correlativo por caja y ejercicio; protección contra doble envío
- [x] Aprobación opcional de egresos y anulación con motivo
- [x] Panel: fondos disponibles con «Ver en USD / Ver en Bs.», ingresos y egresos del mes, saldo por cuenta y últimos movimientos
- [x] Lista de movimientos con filtros
- [x] Traslados entre cuentas (misma moneda o cambio de divisas), solo director y administradores
- [x] 93 pruebas en total, incluido el aislamiento del libro y de los traslados

## Hecho — Fase 3, parte 2 (captura offline)

- [x] Ingresos y egresos se pueden registrar sin conexión con la app ya abierta (como Edumia)
- [x] Banda fija de «Sin conexión» y aviso en el formulario cada vez que algo queda guardado en el teléfono
- [x] Envío automático al volver la señal, al reabrir la app y, en Android, en segundo plano (Background Sync)
- [x] Contador de pendientes en la barra superior, con panel para revisar, reintentar o descartar
- [x] Un pendiente que el servidor rechaza queda marcado con su motivo: no se pierde ni se reintenta en bucle
- [x] Sesión cerrada, otro usuario u otra organización en el mismo teléfono: el pendiente se conserva
- [x] 102 pruebas en total; el flujo completo se probó además en un navegador real (cortar y devolver la red)

Pendiente de verificar el flujo en un teléfono de verdad
(Android y iPhone). Aquí se probó con Chromium simulando un teléfono, sin service worker.

## Hecho — Fase 4 (presupuestos) y Fase 6 (reportes)

- [x] Presupuesto por caja y ejercicio, con monto mensual por concepto, en una moneda
- [x] Una sola pantalla para cargar todos los montos, con totales al mes y al año mientras se escribe
- [x] Aprobar (bloquea), reabrir (queda en bitácora) y eliminar borradores
- [x] Ejecución: presupuestado contra real del mes y acumulado, variación y barra de ejecución por partida
- [x] Reportes: estado de ingresos y egresos, variación contra el período anterior, flujo mensual, por miembro,
      libro de caja o banco con saldo corrido, libro diario y presupuesto contra real
- [x] Cada reporte en pantalla, Excel (con números de verdad) y PDF (encabezado, pie con página y líneas de firma)
- [x] Comprobante de ingreso o egreso en PDF, desde el detalle del movimiento
- [x] Panel de análisis: indicadores, gráfico mensual, en qué se va el dinero, de dónde viene y quién aporta
- [x] Cada archivo emitido queda en la bitácora
- [x] 126 pruebas en total

## Hecho — Fase 5 (miembros y cuenta personal)

- [x] Miembros sin usuario: gente de la comunidad que aporta o recibe y no entra a Arca; «Dar acceso» después
- [x] Permiso «Ver reportes» por tipo de miembro, separado de «Ver movimientos»
- [x] Sección «Personal» para todos, director incluido: «Mi resumen» (lo que aporté y recibí de la organización)
- [x] Cuotas de miembros: aporte mensual esperado, pagado, pendiente y último pago
- [x] Asignaciones: egreso de la organización que entra a la cuenta personal del miembro
- [x] «Mi cuenta»: ingresos y gastos propios, conceptos propios, saldo, gráfico mensual y en qué se gasta
- [x] El director ve las cuentas personales solo si el soporte activa el interruptor; cada consulta queda en la bitácora
- [x] Aviso de presupuesto al registrar un egreso: cuánto queda de la partida del mes y si se pasa (A-34)
- [x] Conceptos nuevos desde el presupuesto: se escriben en la última fila y pasan al catálogo de Conceptos
- [x] Panel de plataforma (/plataforma/): alta de organizaciones, plan, vencimiento, límite de usuarios, suspensión
- [x] Claves temporales generadas por el sistema y mostradas una sola vez (superadmin y director)
- [x] Enlace propio por organización (/enlace/) con usuarios propios; la dirección principal es de la plataforma
- [x] Panel principal con una tarjeta por caja (disponible, ingresos y egresos del mes) y filtro por caja en Movimientos
- [x] Panel con pestañas por caja (Todas · cada caja), transiciones y estilos de interacción unificados
- [x] 176 pruebas hasta aquí

## Hecho — Fase 7 (inventario)

- [x] Catálogo de artículos: bienes y consumibles, con categoría, unidad, código, valor, responsable y estado
- [x] Ubicaciones y categorías definidas por la organización
- [x] Entradas, salidas y cambios de ubicación, con motivo e historial; se anulan con motivo
- [x] Existencia por ubicación y total; aviso de consumibles por reponer; valor de lo que hay en $ y Bs.
- [x] Permiso «Gestionar inventario» por tipo de miembro; todo queda en la bitácora
- [x] Reportes de inventario en pantalla, Excel y PDF: valorizado, por ubicación (hoja de conteo), por reponer y movimientos
- [x] 191 pruebas hasta aquí

## Hecho — Fase 8 (cierre, parte 1)

- [x] Arqueo de cuentas: sistema contra contado, historial y ajuste de la diferencia con un clic
- [x] Anticipos por rendir: entrega, rendición por concepto, devolución o reposición, anulación
- [x] 196 pruebas hasta aquí

## Hecho — Preparación para producción

- [x] Configuración histórica, sustituida por A-51: arranque, health check y reinicio; el dominio de Railway se acepta solo
- [x] `asegurar_superadmin`: crea la cuenta de plataforma en el primer arranque
- [x] Respaldo diario cifrado por GitHub Actions (`.github/workflows/respaldo.yml`), 30 días
- [x] Guía paso a paso en `docs/DESPLIEGUE.md`, con restauración
- [x] 197 pruebas en total

## Hecho — Fase 2 (tasa e identidad) y datos en Excel

- [x] Tasa BCV automática: `cambio/bcv.py` lee el dólar y la «Fecha Valor» de la página del BCV y guarda la tasa con esa fecha (A-44). Comando `actualizar_tasa_bcv`, envoltorio `tareas_programadas`, `railway.cron.json` para el servicio Cron y botón «Consultar BCV ahora» en `/cambio/tasas/`
- [x] Datos en Excel, solo el director (Configuración → Datos en Excel): descargar todo en un libro (13 hojas) y cargar desde una plantilla con revisión previa (A-45, A-46)
- [x] Panel: avisos de anticipos por rendir y de consumibles en el mínimo
- [x] Cuotas: Excel y PDF desde la misma pantalla
- [x] Fuentes Inter y Manrope en `static/vendor/fuentes/` (ya no se pide nada a Google)
- [x] Pantalla `/instalar/` con los pasos de iPhone, Android y computadora (menú del usuario)
- [x] `/sw.js` ya no se pide en cada página
- [x] Tasa propia por organización (A-47): Configuración → Tasa de cambio; el director la carga, corrige o elimina
- [x] Reportes personales (A-48): Mi cuenta y Mi resumen en Excel/PDF; «Cuentas personales» para el director con supervisión
- [x] Supervisión total (A-49): permiso de solo lectura de todo, para vicarios
- [x] Instalación por organización (A-50): el ícono abre en el enlace de la organización; arregla la entrada en iPhone
- [x] 234 pruebas

Servicio tareas configurado en Railway. Falta validar en registros recientes la consulta real al BCV.

## Hecho — Railway sin «Config as Code» (A-51)

- [x] docs/DESPLIEGUE.md con los ajustes del panel (servicios `web` y `tareas`)
- [x] Ajustes copiados al panel, `railway.json` y `railway.cron.json` borrados (commit 9f17bf0)
- [x] Despliegue de `web` en verde con la configuración del panel
- [ ] Confirmar en el log de `tareas` que la siguiente corrida siga diciendo `Tasa BCV …`

## Lo que NO está todavía

- Abrir la app desde cero sin señal: no se puede (A-20).
- Sin conexión solo funcionan ingreso y egreso de la organización: ni traslados ni la cuenta personal.
- Asignar dinero a un miembro sin acceso: no se puede, porque no tiene cuenta personal. Se registra como egreso normal a su nombre.
- Cuotas: sin aviso de morosidad.
- Anticipos: máximo 8 gastos por rendición, todos con la fecha de la rendición y en la moneda de la cuenta; el miembro no rinde por su cuenta, lo hace el director.
- Arqueo: no pide el desglose por billetes ni tiene reporte en PDF.
- Editar un movimiento de la organización: no existe a propósito (A-18).
- El aviso de presupuesto no aparece sin conexión, ni cuenta los egresos que esperan aprobación.
- Presupuesto anual con montos distintos por mes; flujo de «se solicita con antelación».
- Reportes de traslados, diferencia en cambio y saldos a una fecha pasada. Gráficos dentro de los PDF.
- Inventario: sin registro sin conexión, sin fotos, sin conteo físico guiado y sin enlace con el egreso de la compra. Un artículo por cantidad no distingue unidades individuales (40 sillas son una fila, no 40 fichas).
- Carga desde Excel: no trae traslados, presupuesto, cuotas ni anticipos; los movimientos entran confirmados y necesitan una tasa de su fecha o anterior (para historia vieja, la plataforma carga antes esas tasas a mano).
- Tasa: si el BCV cambia su página, la consulta falla y avisa en el log del Cron; no hay alerta por correo.
- Transferencia de dirección pendiente de un flujo controlado al restringir la edición de membresías en Admin.
- Recuperar la contraseña por correo: ya no se ofrece; la restablece el director (o la plataforma, la del director).
- La pantalla de entrada lleva el nombre de la organización, pero no su logo ni sus colores.
- Suscripción: no hay cobro, historial de pagos ni aviso automático de vencimiento; el plan es una etiqueta y lo único que limita es la fecha y el número de usuarios.
- GitHub Actions registró 35 respaldos exitosos para bd0a102. Artefacto del 17 de diciembre disponible. Falta restaurar y verificar en un entorno aislado.

## Siguiente — por decidir

Repaso visual del resto de pantallas; offline para traslados y cuenta personal; aviso de morosidad de cuotas.

## Candidato local · gestión presupuestaria regional sobre 4174aa9

Rama feature/arcadeo-launch. Presupuestos en la navegación regional, edición por caja en la casa, publicación versionada, entrega, devolución, revisión, aprobación, modificaciones y ejecución. El comparativo local usa el calendario vigente. La propuesta regional se consulta en Planificación y versiones. Ver A-98. No se ha publicado ni migrado producción.

Migración presupuestos.0002_planes_regionales aditiva. Sin reclasificación de personas ni actualización de presupuestos anteriores. Ensayos en PostgreSQL 18.6 aislado desde cero y sobre una copia lógica coherente reciente de 18.7. Se omitieron solo las instrucciones internas pg_attver incompatibles con el servidor de ensayo. Coincidieron recuentos y huellas de las 44 tablas de control antes y después, excluyendo los campos nuevos. Copia retirada. Suite local de 517 pruebas aprobadas. Chrome sin interfaz gráfica con datos sintéticos a 390, 768 y 1366 px. Capturas fuera del repositorio. Validación física y CI remoto pendientes.

Siguiente paso: revisar alcance de A-98 y obtener autorización de publicación. El diagnóstico de la ficha heredada continúa por separado y en privado. No dar acceso ni cambiar tipos como efecto de esta migración.

## Estabilización · candidato para CI sobre 40fe6e7

Pendiente de autorización de integración y despliegue. La referencia de producción comprobada sigue en 4174aa9. La rama candidata incorpora A-98 y A-99. Las fichas de Residente sin usuario muestran «Activación pendiente». Dirección puede usar «Dar acceso». Sin migración adicional de identidad. La única migración desde la versión desplegada es presupuestos.0002_planes_regionales.

PostgreSQL 18.6 aislado, base nueva y migraciones completas. Pasaron 36 pruebas específicas y 522 en la suite. Sin cambios de modelos pendientes. Ensayo sobre instantánea reciente de solo lectura, con exclusión de metadatos internos pg_attver incompatibles con 18.6. Coincidieron recuentos y huellas de 44 tablas de control tras restaurar, migrar y revertir una simulación individual con el formulario de edición. Copia retirada. PITR y archivado comprobados en lectura. No se reclasificó ninguna ficha real.

Continuar con el resultado de CI del SHA candidato, autorización de producción, copia del corte y secuencia de PLAN_LANZAMIENTO. La homologación individual va después del despliegue, con diagnóstico privado repetido y conciliación. Contraste documental parcial con edición 1.0, pendiente cotejar la edición 2.0.

## 28 de diciembre de 2026 · Distribución automática en revisión local

Base desplegada 5e0e921. El candidato de A-100 incorpora entrega al publicar, seguimiento regional y resolución local por Dirección. Sin despliegue. La migración aditiva presupuestos.0003_distribucion crea Entrega sin distribuir versiones antiguas.

PostgreSQL 18.6 aislado. Pasaron 26 pruebas específicas y 536 en la suite completa. Migración desde cero y ensayo ficticio desde 0002 sin diferencias en seis tablas existentes de presupuestos, partidas, cuentas, movimientos, membresías y usuarios. Verificados reintentos, concurrencia, reversión ante fallo, versiones, aislamiento y conservación del libro. Django check y pip check correctos. Persisten security.W005 y W021 sobre HSTS en check --deploy y el aviso local de staticfiles. Chrome sin interfaz gráfica sobre páginas renderizadas por Django con datos ficticios a 390, 768 y 1366 px. Pruebas simuladas, sin dispositivos físicos.

Revisados los tres manuales 2.1. Copias actualizadas y 15 capturas fuera del repositorio. Continuar con revisión del candidato, publicación autorizada en rama y CI remoto, luego seguir el plan de distribución. Mantener main y producción en 5e0e921 hasta autorizar un corte independiente.
