# ARCA · Mantenimiento restringido

Las variables se leen al iniciar cada proceso. Configurar por separado web y tareas. No publicar listas de personas en Git ni en enlaces. El control reside en Django. Una dirección, una cabecera, una cookie o un parámetro del cliente por sí solos no acreditan la autorización.

| ARCA_MANTENIMIENTO | Admisión |
|---|---|
| abierto | Operación habitual. Valor por defecto para instalaciones anteriores. |
| cerrado | Salud y estáticos públicos. La versión local admite la inspección restringida descrita abajo, pendiente de validación en Railway. |
| verificacion | Salud y operadores de plataforma expresamente incluidos. Entrada en admin.arcadeo.app/cuentas/login/, segundo factor obligatorio, cambio de clave y salida. Consultas GET/HEAD de /plataforma/, /regional/ y /regional/monitor/. |
| piloto | Lo anterior más los usuarios locales indicados en su subdominio, con sus permisos, restricciones de sesión y membresía vigentes. |

Un valor desconocido cierra el paso. No retirar la variable para cambiar de fase. Una variable ausente equivale a abierto. Conservar cerrado explícito durante la pausa. Las listas vacías no incluyen a nadie.

- ARCA_VERIFICADORES contiene identificadores numéricos de usuarios de plataforma separados por comas. Exigir superadministrador activo sin casa y configurar previamente ARCA_MFA_KEYS. Comprobar el segundo acceso de recuperación. No se abre el admin de Django ni se autorizan altas o ediciones desde los paneles. Verificación permite escrituras técnicas de autenticación, MFA, auditoría y sesión. No usarla para congelar la base.
- ARCA_PILOTO contiene pares slug:id_usuario separados por comas, sin espacios. Confirmar identidad, ID de usuario (no de ficha), host, casa activa y permisos antes de incluir cada par. La autorización afecta a las sesiones de esa cuenta en el host designado, no a un dispositivo. Un director piloto conserva sus operaciones habituales. Elegir el perfil de menor alcance suficiente. La entrada es /<slug>/ en el propio subdominio. El dominio anterior y el portal regional ordinario permanecen en pausa hasta abierto.
- No se admiten sesiones ordinarias por su antigüedad. Se evalúa la lista en cada petición. Retirar de la lista no destruye la sesión. Para revocarla de forma permanente usar también los mecanismos ordinarios de revocación.
- Ante 503 y Retry-After, la cola conserva el UUID. No limpiar IndexedDB, cachés, aplicaciones ni redirigir el dominio antiguo. Las pantallas ya abiertas pueden conservar datos o capturar pendientes en el dispositivo. Avisar y detener nuevas capturas. Confirmar la recepción en el mismo origen y sesión antes del corte y tras reabrir.
- El comando actualizar_tasa_bcv, invocado por tareas_programadas, omite la actualización fuera de abierto en esta versión. La salida de pausa no acredita tasa actualizada. No afecta a comandos externos, migraciones, arranque, escritores directos ni procesos de versiones anteriores.

## Inspección de una casa durante el cierre · cambio local

1. En un perfil de navegador sin sesiones locales abiertas en las casas, entrar por https://admin.arcadeo.app/regional/inspeccion/ con el superusuario activo de plataforma ID 1. Requiere clave vigente y segundo factor previamente inscrito. Durante el cierre solo se permite verificarlo, sin altas ni sustituciones. Los demás perfiles siguen en mantenimiento.
2. Elegir una casa vigente. El pase dura hasta cinco minutos, sin renovación automática. La verificación MFA central debe tener menos de quince minutos. Si caducó, cerrar la sesión central y autenticarse de nuevo. Usar otro perfil si existe una sesión operativa en la casa. No borrar datos de navegación ni colas pendientes.
3. Volver al selector para cambiar de casa. Al terminar, pulsar «Cerrar sesión y revocar inspecciones». Salir del selector o cerrar una pestaña por sí solo no revoca el acceso. Cada consulta comprueba la sesión de origen, el usuario, su versión, el factor, la casa, el host HTTPS y el vencimiento. La salida central invalida también los códigos pendientes.

El intercambio requiere sesiones Django en base de datos, claves MFA y cookies de sesión y CSRF sin dominio compartido. El navegador obtiene un reto de la casa vinculado a una cookie aleatoria de uso local. El selector central emite por POST con CSRF un código aleatorio válido durante 60 segundos, asociado al reto, al actor y al identificador y subdominio de la casa. El código solo viaja en memoria y en el cuerpo de la petición HTTPS. No registrar cuerpos de solicitudes ni respuestas, cabeceras de cookies ni valores de autenticación.

La ruta técnica /cuentas/inspeccion/ acepta el origen exacto https://admin.arcadeo.app y rechaza sesiones locales autenticadas. Su POST de canje entre orígenes exige el código y la prueba del navegador en lugar de la cookie CSRF de la casa. El bloqueo de fila, el consumo y la emisión del pase son transaccionales. Las claves de búsqueda se derivan por HMAC y la referencia a la sesión central se cifra con la clave de MFA. La cookie de lectura usa el prefijo __Host-, Secure, HttpOnly, SameSite Strict y ruta raíz. No inicia sesión Django en la casa. Las filas vencidas se invalidan por fecha y son eliminables con la limpieza habitual de sesiones.

Solo los pasos técnicos de autenticación, autorización, canje y salida admiten POST. Los datos de la casa siguen limitados a GET y HEAD. El pase se ignora fuera de cerrado y no habilita la administración de Django, las API operativas ni el acceso desde el dominio anterior.

Las consultas se resuelven en core/inspeccion.py. El servidor usa el dominio para seleccionar la casa, deja la membresía vacía y sustituye las vistas operativas por proyecciones explícitas. Cada GET o HEAD admitido registra el actor, la casa, la región y la ruta lógica en AccesoTecnico. Se excluyen de la bitácora los nombres, importes y parámetros de búsqueda. Se exige una respuesta privada sin almacenamiento y una plantilla sin herramientas de edición, manifiesto ni sincronización.

| Área | Consultas habilitadas |
|---|---|
| Panel y finanzas | Indicadores, saldos, movimientos, detalle, ajustes vinculados, traslados y cuotas |
| Personal | Resumen de cuentas, estado individual, movimientos y saldos por miembro |
| Presupuestos y ejercicios | Presupuestos, ejecución, períodos y estado del cierre |
| Conciliación y rendición | Arqueos, diferencias, anticipos, gastos y ajustes relacionados |
| Transferencias | Eventos de las órdenes en las que participa la casa, sin mostrar cuentas de la otra casa |
| Administración | Miembros, cargos, tipos, datos de la casa y bitácora local |
| Reportes | Estado de ingresos y egresos y comparación de períodos |

Las rutas no incluidas, los formularios operativos, las exportaciones y la sincronización permanecen bloqueados. Los filtros admitidos son desde, hasta, moneda y pagina. Los identificadores de detalle se validan dentro de la casa. HTMX y AJAX siguen las mismas reglas. El acceso a la casa no cambia la sesión de organización ni crea membresías.

La retirada de Trinitarias se tramitará como tarea independiente. Requiere auditar previamente la conservación histórica y las dependencias y obtener autorización expresa del propietario. Los ensayos de esta excepción usan exclusivamente casas ficticias en PostgreSQL temporal.

## Secuencia operativa

1. Registrar SHA y estado de cada servicio, desactivar despliegues automáticos durante la ventana autorizada y drenar las solicitudes. Para una versión anterior sin esta barrera, detener los escritores por infraestructura. No desplegar el candidato para intervenir la base anterior. No usar DNS como barrera.
2. Al desplegar esta versión bajo autorización, configurar cerrado antes del primer arranque. El comando de arranque puede migrar y crear un administrador. Solo ejecutarlo en la etapa autorizada. Esperar la retirada de todas las réplicas antiguas en cada transición. Si hay solapamiento, no considerar efectiva la pausa hasta que hayan terminado y no queden transacciones. Comprobar los escritores directos y cron aparte.
3. Desde cada origen, incluido el anterior, verificar salud y mantenimiento sin sesión y con una sesión ordinaria. Validar 503 sin redirección en navegación, HTMX, enlaces directos y sincronización. Verificar que no avancen registros, firmas ni saldos. No generar movimientos ficticios en producción. Probar con datos sintéticos en la base aislada.
4. Tras la copia y la conciliación, habilitar verificacion con operadores explícitos. Comprobar MFA, paneles, rechazo a usuarios ajenos y a operaciones fuera de alcance. Pasar a piloto solo tras autorización. Conciliar la primera operación legítima y su UUID antes de ampliar el acceso.
5. Ante anomalías volver a cerrado, esperar drenaje, preservar movimientos posteriores y conciliar antes de reanudar. Ante indisponibilidad de la barrera retirar el servicio web y contener cron. No restaurar a ciegas.
6. Con autorización de reapertura pasar a abierto, retirar listas y revalidar dominios, colas, permisos, tasa y servicio programado. Las variables en Railway pueden provocar nuevos arranques. Verificar siempre el SHA, la ausencia de cambios adicionales y la respuesta de cada origen.
