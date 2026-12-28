# Guía de trabajo de ARCA

## Arquitectura y decisiones

Leer docs/ESTADO.md, docs/DECISIONES.md y docs/PLAN_LANZAMIENTO.md antes de cambiar un flujo. Las decisiones A-01 a A-92 y las heredadas vigentes son la referencia. Registrar contradicciones y pedir aprobación antes de resolverlas.

Monolito Django 5.2 con Python 3.13 y PostgreSQL compartido. core resuelve identidad, permisos y bitácora. organizaciones administra membresías, ejercicios y plataforma. finanzas concentra el libro y los traslados. presupuestos, reportes, inventario y personal mantienen sus propias reglas. cambio administra tasas y sync recibe movimientos con o sin conexión. Mantener las reglas en servicios compartidos por las distintas vías de entrada.

## Aislamiento y seguridad

- Resolver la organización desde la membresía activa y vigente mediante core/middleware.py. El enlace identifica la entrada. No confiar en identificadores enviados por el cliente para otorgar acceso.
- Filtrar consultas, relaciones, formularios, informes y exportaciones por organización. Usar core/mixins.py y comprobar permisos tanto al leer como al escribir. Probar con dos organizaciones y con membresías revocadas.
- El director es único. La supervisión local general excluye las cuentas personales ajenas. Aplicar A-82 con personal/privacidad.py. Solo el director decide la consulta local. Para cada subdirector y secretario exigir además concesión individual vigente y registrar cambios y consultas. Respetar la separación del soporte según A-07 y A-37. La supervisión regional tiene su propia autorización para cuentas personales.
- No editar movimientos aprobados. Anular con motivo y registrar de nuevo. Respetar correlativos por caja y ejercicio, tasas congeladas y separación de traslados. Registrar operaciones sensibles en la bitácora.
- Preservar la idempotencia por uuid_cliente y la identidad de usuario y organización en la cola offline. Conservar pendientes al cambiar de sesión. Mantener el manifiesto por organización.
- No publicar secretos, archivos .env, volcados ni contraseñas temporales. No usar credenciales de producción para pruebas.

## Plataforma, región y organización

- Mantener una sola base. Las organizaciones sin región siguen operativas. Nunca asignarlas por defecto ni deducir una región del dominio.
- Validar el host y el usuario en regiones/middleware.py y la membresía local en core/middleware.py. Conservar las cookies por host. No enviar tokens o credenciales en enlaces.
- El administrador general puede consultar también cuentas personales. El observador vive en el origen de plataforma o región, sin membresía ficticia. Exigir en servidor observar y permiso específico. Solo GET y HEAD. Usar proyecciones de campos explícitos y registrar acceso administrativo en AccesoTecnico, sin importes ni datos personales.
- Solo el titular puede administrar los tipos y accesos delegados de su región. Solo plataforma nombra o sustituye al titular. Filtrar formularios por región. Nunca tomar del cliente el actor, la región efectiva, la condición de responsable o permisos de plataforma.
- El catálogo permite publicar referencias. Solo el director puede vincular conceptos existentes o crearlos desde el catálogo. Guardar vigencias inmutables por concepto y fecha. Para clasificar históricos usar regiones.services.clasificar sobre movimientos ya autorizados. No alterar PartidaPresupuestaria, su importe o su aprobación al vincular.
- Probar dos regiones, revocación, host incorrecto, sesiones ajenas y exportaciones por formato. Comprobar además la suite local existente y migración de casas sin asignar.

## Interfaz regional

- Reutilizar Bootstrap, iconos, tipografías y recursos estáticos locales. Revisar el centro en tres tamaños con datos de prueba aislados.
- Filtrar por permisos antes de agregar. Separar flujos del intervalo en moneda convertida y saldos actuales de cuentas en moneda original. Mantener consultas agrupadas y comprobar el coste al agregar casas.
- En móvil usar fichas etiquetadas para los movimientos. No agregar botones operativos al observador. Los enlaces de descarga exigen autorización independiente por formato.

## Análisis financiero regional

ARCA es el producto y arcadeo.app es el dominio. Mantener una sola proyección Reporte para pantalla y descargas. Comprobar permisos por sección y formato, vigencias históricas, importes congelados, cobertura presupuestaria por caja y conciliación con subconjuntos. Aplicar A-59 a A-65. Región es un ámbito administrativo sin límites geográficos rígidos. Venezuela usa USD, VES y BCV. Para inactivas admitir consulta histórica autorizada en Análisis, sin operaciones ni saldos actuales. Separar la futura administración de casas del observador y de los bloqueos de plataforma.

Usar finanzas/transferencias.py para órdenes institucionales en igual moneda. Solo el destino confirma su cuenta. El rechazo no devuelve fondos. Conservar los eventos, conciliar tránsito al corte y probar concurrencia, ejercicios cerrados y subconjuntos. No reutilizar el flujo para cuentas personales. En administración aplicar A-66 a A-70. Solo plataforma o el titular activo de su región gestionan las acciones críticas de casas. La delegación editar_casas limita los cambios a dirección y contacto. No aceptar roles, estado superior ni región efectiva del cliente regional. Usar esta_vigente y q_vigente. Mantener la pausa regional independiente de plataforma y vencimiento. Bloquear pausa voluntaria con tránsito y conservar sesiones revocadas al reactivar.

Antes de considerar una baja, revisar regiones/conservacion.py, las nuevas relaciones y el procedimiento de respaldo de PLAN_LANZAMIENTO. Nunca probar con datos reales. Bloquear ante incertidumbre, dependencia externa, un año de actividad o ejercicio anual cerrado. No confundir la referencia declarada con una copia comprobada. Mantener bloqueadas las bajas reales según A-72. Solo usar evidencia de ensayo en bases locales test_. Nunca pedir la frase de respaldo por chat ni registrar semillas, QR o códigos. Mantener MFA en todos los caminos privilegiados y validar el último proxy antes de confiar en cabeceras.

Para traslados personales usar regiones/miembros.py y A-75/A-76. Revalidar región, responsable, cuenta, cuotas y saldo al confirmar. No cambiar propietarios históricos, no reactivar la membresía anterior ni forzar diferencias de cambio. Probar carreras con dos conexiones y separación de los libros. Para liberar una versión revisar la lista del día 7.

## Validación local

Usar un entorno virtual con requirements.txt y comprobar con python -m pip check. Antes de ejecutar Django, definir en el proceso DATABASE_URL de un clúster PostgreSQL desechable local con permiso de crear bases, SECRET_KEY aleatoria, ALLOWED_HOSTS locales y DJANGO_SETTINGS_MODULE=config.settings.test. Verificar el destino sin imprimir credenciales. Los ajustes de prueba leen la misma variable que base.py y pueden heredar .env. Django crea test_<nombre>.

Reproducir los pasos de .github/workflows/validacion.yml en la base aislada. Comprobar migraciones desde cero, ejecutar toda la suite y registrar advertencias. No silenciar fallos para aprobar la integración.

## Despliegue

Seguir docs/DESPLIEGUE.md y A-51. Railway toma main y configura web y tareas en el panel. Procfile queda como respaldo. No publicar, fusionar ni desplegar sin autorización expresa. Antes de un lanzamiento comprobar CI, respaldo recuperable, migraciones y plan de reversión. Verificar después el commit de ambos servicios, HTTPS, /salud/, conectividad PostgreSQL y ejecución del cron BCV. La ruta de salud solo comprueba el proceso. Para arcadeo.app prever sincronización de pendientes en el dominio anterior antes de redirigir.


## Identidad regional · A-77 a A-79

Para casas regionalizadas usar TipoCompartido y sus proyecciones TipoMiembro. Conservar es_dueno como autoridad estructural. Solo el director puede nombrar subdirector o secretario. Contar una sola membresía por residente. No asociar perfiles heredados por coincidencia de nombre. No conceder acceso local con credenciales regionales ni persistir cargos vía update masivo. Al trasladar, mover la residencia explícita en la misma transacción y conservar Cargo y TrasladoMiembro. Verificar altas locales, Excel, supervisión, aislamiento y migración con filas anteriores en PostgreSQL.

## Día 7A · Preparación

Aplicar A-80 y A-81 al corregir residencias o cambiar la paginación. Verificar autorizaciones y concurrencia con dos conexiones. Seguir docs/DIA_7B.md. Mantener fuera del repositorio los volcados, artefactos y diagnósticos nominales. La verificación de una copia no habilita bajas reales ni autoriza publicar la rama.

## Día 7B complementario · A-82 a A-84

Reutilizar TipoRegional y AccesoRegional. Consultar regiones/services.py en cada petición. El permiso delegar es exclusivo del titular. Los permisos individuales nulos heredan el cargo y una lista vacía retira las capacidades. Usar regiones/equipo.py para reautenticar, serializar cambios de titular, invalidar sesiones y registrar el historial. Conservar Factor y las residencias al sustituir un acceso. Probar orígenes, dos regiones, concurrencia, formularios obsoletos y cada formato. Nunca inferir privilegios a partir de un nombre. Revisar docs/CIERRE_7B_COMPLEMENTARIO.md antes de publicar.

## Día 7E.2 · Ejercicios cerrados y firmas

- Aplicar A-86 también en altas, bajas, acciones masivas, API, sincronización y correcciones de tasa. No alterar saldos de un cierre desde un período anterior ni desactivar los disparadores de PostgreSQL para resolver errores.
- Usar finanzas/ajustes.py y la situación calculada de anticipos. Conservar el vale, sus equivalentes y el estado al cierre. Distinguir caja, justificación, reclasificación y flujos ordinarios. Probar solicitudes repetidas, concurrencia, informes y exportaciones por casa y región.
- Aplicar A-90 a A-92 y docs/AJUSTES_CIERRE.md. Comprobar el cargo vigente y la constancia de solicitud bajo bloqueo. Solo el director único puede confirmar su propia solicitud. Si hay otro cargo administrativo exigir dos personas de la casa, una de ellas Dirección. La suspensión del acceso no equivale a vacante. Reautenticar, exigir confirmación y registrar la resolución en la misma transacción. Sin escritura regional.
- Vincular las rectificaciones y conservar los efectos al corte. Separar reintegros, diferencias de cambio y presupuesto ordinario. Bloquear excesos y casos sin regla específica. Proteger fechas y propietarios del libro personal sin mezclarlo con el institucional.
- Ensayar migraciones con PostgreSQL 18 aislado. Para una copia real autorizada comprobar la huella cifrada, solicitar la frase únicamente por Pinentry, conciliar antes y después y retirar la instancia temporal. La evidencia nominal y los saldos quedan fuera de Git.

## Día 7D · Cargos y homologación

- Aplicar A-85 a A-89. Venezuela es la región inicial. Conservar la arquitectura multirregional y respetar la inmutabilidad de los ejercicios cerrados.
- No exigir los tres cargos locales simultáneamente ni crear miembros para cubrir vacantes. Respetar el flujo de dirección única y las designaciones posteriores por las interfaces autorizadas.
- El superadministrador registra al titular desde admin.arcadeo.app. No exigir su identidad ni residencia antes del despliegue. Mantener separadas las identidades de acceso central y local.
- Al homologar Arenales, conservar las fichas pendientes, cuentas e históricos. No asignar cargos automáticamente ni generar accesos. Separar el nombramiento y la habilitación de usuarios de la homologación.

## Presupuestos regionales · A-98

Usar presupuestos/planes.py para guardar y resolver propuestas con bloqueo, revisión esperada y trazabilidad. Presupuesto.estado refleja la vigencia contable y etapa la tramitación. Solo la aprobación materializa el plan en PartidaPresupuestaria. No usar monto_mensual como total para calendarios variables. Usar previsto(mes) y meses_del_ejercicio. Aplicar permisos regionales en servidor, sin operar como observador. Volver a probar doble envío, revocación, cierres, conceptos de otras casas, importes congelados y exportaciones. No combinar homologaciones de personas con migraciones presupuestarias.

## Residencia y acceso pendiente · A-99

Usar TipoCompartido.permite_pendiente y admite_acceso en altas, cambios, importación y traslados. El estado se deduce de la ficha sin usuario y del perfil estándar Residente. Preservar su cuenta personal y el historial. Nunca crear accesos al homologar. La activación posterior corresponde al Director de la misma casa vigente con la ficha activa y un identificador global libre. Exigir usuario para cargos directivos. Probar cambios de tipo, activación repetida, traslados y aislamiento.

A-98 se aplica por pertenencia a región, también sin plantilla. Mantener la remisión exclusiva de Dirección y los permisos regionales diferenciados. No habilitar una ruta local alternativa por ausencia de plantilla o de revisor.

## Distribución presupuestaria · A-100

Al publicar usar guardar_plantilla y distribuir dentro de la misma transacción. Resolver por región, versión, casa vigente, ejercicio abierto con fechas exactas y caja activa de la casa. Mantener el bloqueo regional antes de crear o completar. No escribir al consultar. Solo Dirección de la misma casa completa entregas pendientes por POST. Una referencia mensual corresponde a una partida, aunque existan varios conceptos locales. Los agrupadores no suman. Registrar los cambios de entrega y conservar VersionPlan. Verificar doble publicación y finalización simultánea con conexiones independientes. No crear partidas contables antes de la aprobación.
