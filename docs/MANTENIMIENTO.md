# ARCA · Mantenimiento restringido

Las variables se leen al iniciar cada proceso. Configurar por separado web y tareas. No publicar listas de personas en Git ni en enlaces. El control reside en Django y no confía en direcciones, cabeceras de proxy, cookies adicionales o parámetros del cliente para conceder acceso.

| ARCA_MANTENIMIENTO | Admisión |
|---|---|
| abierto | Operación habitual. Valor por defecto para instalaciones anteriores. |
| cerrado | Solo GET y HEAD de /salud/ y, en admin.arcadeo.app, /salud/postgresql/. WhiteNoise puede servir estáticos públicos. |
| verificacion | Salud y operadores de plataforma expresamente incluidos. Entrada en admin.arcadeo.app/cuentas/login/, segundo factor obligatorio, cambio de clave y salida. Consultas GET/HEAD de /plataforma/, /regional/ y /regional/monitor/. |
| piloto | Lo anterior más los usuarios locales indicados en su subdominio, con sus permisos, restricciones de sesión y membresía vigentes. |

Un valor desconocido cierra el paso. No retirar la variable para cambiar de fase. Una variable ausente equivale a abierto. Conservar cerrado explícito durante la pausa. Las listas vacías no incluyen a nadie.

- ARCA_VERIFICADORES contiene identificadores numéricos de usuarios de plataforma separados por comas. Exigir superadministrador activo sin casa y configurar previamente ARCA_MFA_KEYS. Comprobar el segundo acceso de recuperación. No se abre el admin de Django ni se autorizan altas o ediciones desde los paneles. Verificación permite escrituras técnicas de autenticación, MFA, auditoría y sesión. No usarla para congelar la base.
- ARCA_PILOTO contiene pares slug:id_usuario separados por comas, sin espacios. Confirmar identidad, ID de usuario (no de ficha), host, casa activa y permisos antes de incluir cada par. La autorización afecta a las sesiones de esa cuenta en el host designado, no a un dispositivo. Un director piloto conserva sus operaciones habituales. Elegir el perfil de menor alcance suficiente. La entrada es /<slug>/ en el propio subdominio. El dominio anterior y el portal regional ordinario permanecen en pausa hasta abierto.
- No se admiten sesiones ordinarias por su antigüedad. Se evalúa la lista en cada petición. Retirar de la lista no destruye la sesión. Para revocarla de forma permanente usar también los mecanismos ordinarios de revocación.
- Ante 503 y Retry-After, la cola conserva el UUID. No limpiar IndexedDB, cachés, aplicaciones ni redirigir el dominio antiguo. Las pantallas ya abiertas pueden conservar datos o capturar pendientes en el dispositivo. Avisar y detener nuevas capturas. Confirmar la recepción en el mismo origen y sesión antes del corte y tras reabrir.
- El comando actualizar_tasa_bcv, invocado por tareas_programadas, omite la actualización fuera de abierto en esta versión. La salida de pausa no acredita tasa actualizada. No afecta a comandos externos, migraciones, arranque, escritores directos ni procesos de versiones anteriores.

## Secuencia operativa

1. Registrar SHA y estado de cada servicio, desactivar despliegues automáticos durante la ventana autorizada y drenar las solicitudes. Para una versión anterior sin esta barrera, detener los escritores por infraestructura. No desplegar el candidato para intervenir la base anterior. No usar DNS como barrera.
2. Al desplegar esta versión bajo autorización, configurar cerrado antes del primer arranque. El comando de arranque puede migrar y crear un administrador. Solo ejecutarlo en la etapa autorizada. Esperar la retirada de todas las réplicas antiguas en cada transición. Si hay solapamiento, no considerar efectiva la pausa hasta que hayan terminado y no queden transacciones. Comprobar los escritores directos y cron aparte.
3. Desde cada origen, incluido el anterior, verificar salud y mantenimiento sin sesión y con una sesión ordinaria. Validar 503 sin redirección en navegación, HTMX, enlaces directos y sincronización. Verificar que no avancen registros, firmas ni saldos. No generar movimientos ficticios en producción. Probar con datos sintéticos en la base aislada.
4. Tras la copia y la conciliación, habilitar verificacion con operadores explícitos. Comprobar MFA, paneles, rechazo a usuarios ajenos y a operaciones fuera de alcance. Pasar a piloto solo tras autorización. Conciliar la primera operación legítima y su UUID antes de ampliar el acceso.
5. Ante anomalías volver a cerrado, esperar drenaje, preservar movimientos posteriores y conciliar antes de reanudar. Ante indisponibilidad de la barrera retirar el servicio web y contener cron. No restaurar a ciegas.
6. Con autorización de reapertura pasar a abierto, retirar listas y revalidar dominios, colas, permisos, tasa y servicio programado. Las variables en Railway pueden provocar nuevos arranques. Verificar siempre el SHA, la ausencia de cambios adicionales y la respuesta de cada origen.
