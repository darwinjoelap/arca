# Decisiones

Cada decisión lleva un código para citarla desde el código. Las heredadas de Edumia conservan el suyo (D-xx).

## Arca

**A-01 — Multi-organización con una sola base de datos.** Cada tabla con datos de una organización tiene una
FK `organizacion` (heredando de `ModeloDeOrganizacion`). No se usa un esquema de PostgreSQL por organización:
es más simple de migrar y respaldar en Railway.

**A-02 — El aislamiento es explícito, no automático.** No hay un manager que filtre solo por un "tenant
actual" guardado en un hilo. Las vistas filtran siempre por `request.organizacion` (`DeLaOrganizacionMixin` o
`get_object_or_404(..., organizacion=request.organizacion)`), y hay pruebas que piden por URL objetos de otra
organización y esperan 404. Un filtro implícito es cómodo, pero falla en silencio en comandos y tareas.

**A-03 — La organización activa nunca viene del cliente.** Se guarda en la sesión y el middleware la valida en
cada petición contra las membresías activas del usuario. Desactivar una membresía corta el acceso de inmediato.

**A-04 — Un solo rol fijo: el director, que es el dueño.** `Membresia.es_dueno`, uno por organización
(restricción en la base). Puede nombrar administradores, que hacen todo salvo modificar al director o a otros
administradores. El traspaso de la dirección lo hace el superadmin.

**A-05 — Tipos de miembro con nombre libre y permisos.** Reemplazan los cinco roles fijos de Edumia. La lista
de permisos vive en `organizaciones.models.PERMISOS`.

**A-06 — La visibilidad de las cuentas personales la decide el superadmin.** Campo
`Organizacion.director_ve_cuentas_personales`, editable solo en `/admin/`. Apagado por defecto. Cada cambio queda
en la bitácora de esa organización, y el miembro verá un aviso en su cuenta (Fase 5).

**A-07 — Identidades separadas y consulta autorizada (revisada el 18-12-2026).** La plataforma
administra regiones, organizaciones y cuentas administrativas. Puede consultar todas las casas, incluidas las cuentas personales, a través del
observador sin adquirir membresía ni permisos operativos. La consulta regional requiere acceso explícito
vigente. A-06 sigue rigiendo al director local. La consulta personal regional requiere su permiso propio.

**A-08 — Un director solo restablece la clave de usuarios exclusivos de su organización.** Si el usuario
pertenece a otra organización o es de plataforma, se rechaza: de lo contrario un director podría tomar una
cuenta ajena.

**A-09 — Desactivar es por membresía, no por usuario.** La persona puede seguir activa en otras organizaciones.

**A-10 — La tasa de cambio es global.** Una fila por día y fuente sirve a todas las organizaciones, así que la
carga el superadmin (y, desde la Fase 2, un comando).

**A-11 — Sin archivos adjuntos.** Solo datos, como en Edumia (D-05). No hay `MEDIA_ROOT`.

**A-12 — Las apps de Edumia entran por fases, no de golpe.** `academico` no se usa. `ingresos`, `gastos`,
`recibos`, `reportes` y `sync` no se copiaron todavía: dependen de la institución única y de los roles fijos, y
se reescriben como `finanzas`, `presupuestos`, `personal`, `inventario`, `reportes` y `sync` en sus fases,
tomando de Edumia el patrón y el código que sirva.

**A-13 — Saldos en la moneda de la cuenta; la conversión es solo para verlos.** Cada cuenta tiene una
moneda y todo movimiento toma la de su cuenta, así que el saldo de una cuenta es una suma exacta. «Ver en USD /
Ver en Bs.» convierte esos saldos con la tasa vigente (cuánto tengo hoy). Los ingresos y egresos de un período
usan el equivalente congelado de cada movimiento (cuánto entró y salió, a la tasa de su día). Edumia sumaba
equivalentes congelados también para el saldo; con cuentas en dos monedas eso da una cifra que no existe en
ninguna parte.

**A-14 — Un movimiento, un monto.** Sin renglones de producto, cantidad y precio como en Edumia: el libro del
Excel trabaja así y es mucho más rápido de capturar en el teléfono.

**A-15 — El saldo inicial vive en la cuenta, no en la caja.** La caja agrupa cuentas y tendrá el presupuesto;
el dinero está en las cuentas. Cambiar un saldo inicial queda en la bitácora como evento propio.

**A-16 — Aprobación de egresos opcional.** Con `requiere_aprobacion_egresos` apagado, todo se confirma al
registrarse. Encendido, el egreso de quien no es director ni administrador queda «por aprobar» y no cuenta en el
saldo hasta que uno de ellos lo apruebe. Los ingresos nunca esperan.

**A-17 — Quién ve el libro.** Director, administradores y quien tenga `puede_ver_movimientos` ven todo y ven
los saldos. Quien solo registra ve únicamente lo que registró él, y no ve saldos.

**A-18 — Un movimiento no se edita.** Ni siquiera recién creado: se anula con motivo y se registra de nuevo
(D-09). El `uuid_cliente` evita el duplicado por doble envío y será la clave de la cola offline.

**A-19 — Un traslado no es ingreso ni egreso.** Mueve dinero entre dos cuentas de la organización y guarda
dos montos, cada uno en la moneda de su cuenta. En un cambio de divisas se escribe lo que de verdad se recibió;
si se deja vacío, se usa la tasa del día. La diferencia contra la tasa oficial se ve como una variación de los
fondos disponibles: es la «diferencia por cambios» del Excel, que ya no hay que calcular a mano. Solo director
y administradores registran y anulan traslados.

**A-20 — Offline como en Edumia: con la app ya abierta.** Se registra sin conexión solo desde un formulario que
ya estaba cargado; no se precargan pantallas ni catálogos para abrir la app desde cero sin señal. Es más simple
y evita trabajar con cuentas, conceptos o tasa desactualizados.

**A-21 — El formulario siempre envía por el endpoint de sync.** No se confía en `navigator.onLine`: con wifi
sin internet dice que hay conexión. El formulario intenta enviar y, si no hay respuesta en 12 segundos, guarda
en el teléfono. Si el servidor sí recibió y solo se perdió la respuesta, el reintento no duplica (`uuid_cliente`).

**A-22 — Solo un JSON con `resultado` cuenta como guardado.** Una redirección al login o la página de un portal
cautivo responden 200 con HTML; darlas por buenas borraría de la cola algo que nunca llegó. Por eso el endpoint
nunca redirige (responde 401/409 en JSON) y el cliente exige el JSON. Edumia tenía ese hueco.

**A-23 — La cola es del teléfono, pero cada pendiente es de quien lo capturó.** Lleva el usuario y la
organización; el servidor rechaza con 409 lo que no sea de la sesión actual y el teléfono lo conserva.

**A-24 — Presupuesto mensual por concepto.** Como en los Excel: un monto al mes; el acumulado es ese monto por
los meses transcurridos del ejercicio. Lo ejecutado no se guarda, se suma de los movimientos confirmados de la
caja en la moneda del presupuesto, con la tasa de su día.

**A-25 — Un reporte, tres salidas.** Cada reporte se construye una vez como un `Reporte` (columnas y filas con
su clase: sección, grupo, normal, subtotal, total) y de ahí salen la pantalla, el Excel y el PDF. Agregar un
reporte es escribir una función en `reportes/services.py` y registrarlo en `CATALOGO`.

**A-26 — Favorable o desfavorable depende del tipo.** En egresos es favorable gastar menos; en ingresos,
recibir más. El color acompaña siempre a un número con su signo; nunca es el único indicio.

**A-27 — El gráfico no usa el verde y el terracota de los montos.** Ese par no se distingue con daltonismo
rojo-verde. Las columnas usan verde y ámbar, validados, con leyenda y con los valores en el globo y en la tabla.

**A-28 — Los reportes los ve quien ve el libro completo.** `puede_ver_movimientos` (director y administradores
incluidos). El presupuesto y su comparativo los ve además quien tiene `puede_ver_presupuesto`.

**A-28 (revisada) — Los reportes tienen permiso propio.** `puede_ver_reportes`, que el director marca por tipo
de miembro. La migración lo enciende a quien ya tenía `puede_ver_movimientos`.

**A-29 — Miembro no es lo mismo que usuario.** Una membresía puede no tener usuario: figura en ingresos,
egresos y cuotas, pero no entra. Sin usuario no puede ser director ni administrador. «Dar acceso» le crea el
usuario después sin perder su historial.

**A-30 — El director también es miembro.** No hay dos cuentas ni cambio de modo: el menú tiene una sección
«Personal» (Mi resumen, Mi cuenta) igual para todos, y debajo lo que cada quien puede hacer por su permiso.

**A-31 — La cuota es una expectativa, no un cobro.** Se define miembro + concepto + monto mensual + vigencia.
Lo pagado no se guarda: es la suma de los ingresos confirmados a nombre del miembro con ese concepto.

**A-32 — Una asignación son dos asientos atados.** Egreso en el libro de la organización y entrada en la
cuenta personal, unidos por `origen`. La entrada no se edita ni se borra desde la cuenta personal; anular el
egreso la retira.

**A-33 — La cuenta personal es del miembro.** No toca saldos de la organización. Su saldo es la suma de los
equivalentes congelados de cada movimiento. El director ve solo lo asignado; el detalle, únicamente si el
soporte activa `director_ve_cuentas_personales`, y cada consulta queda en la bitácora.

**A-34 — El presupuesto avisa, no impide.** Al registrar un egreso con concepto, el formulario muestra cuánto
queda de la partida del mes y advierte si se pasa; se puede guardar igual y queda un aviso tras guardar. Solo
rigen los presupuestos aprobados y las partidas con monto. Cuenta lo confirmado del mes, en la moneda del
presupuesto. Lo ve quien puede registrar egresos. Sin conexión el aviso no aparece.

**A-35 — Suscripción por organización, desde /plataforma/.** Estructura tomada de Ordo: plan, «activa hasta»,
límite de usuarios, notas internas y suspensión. Suspendida o vencida corta el acceso de todo el equipo en la
siguiente petición, sin borrar nada. El límite cuenta solo membresías activas con usuario; los miembros sin
acceso no ocupan cupo. Cada cambio queda en la bitácora de esa organización.

**A-36 — La clave temporal la genera el sistema.** Nadie la escribe: ni el superadmin al crear al director ni
el director al crear o restablecer a un miembro. Formato `Arca-` + 10 caracteres sin los que se confunden. Se
muestra una sola vez, en una respuesta sin caché, y obliga a cambiarla al entrar.

**A-37 — Soporte observador sin suplantación (revisada el 18-12-2026).** El soporte conserva su
identidad. Las consultas usan proyecciones de solo lectura y registro técnico privado de actor, fecha,
acción y casa. No se copian importes ni credenciales al registro. Las acciones de negocio como cambiar
la visibilidad local conservan su bitácora. Las consultas personales de soporte se registran exclusivamente en AccesoTecnico. Nunca se utiliza una clave de director para observar.

**A-38 — Cada organización tiene su enlace y sus propios usuarios.** Como en Ordo: se entra por `/<enlace>/`
y el usuario es único dentro de la organización (`organizacion_cuenta` + `username`), así que «maria» puede
existir en dos. Las cuentas de plataforma no tienen organización y entran por la dirección principal. Una
cuenta no cruza a otra organización: quien pertenezca a dos tiene dos cuentas. El equipo recuerda su enlace
(cookie) para que la app instalada y «cerrar sesión» vuelvan a su login. Los datos siguen en una sola base,
aislados por la columna `organizacion` (A-01): no hay esquema ni base por organización.

**A-39 — El inventario no toca el dinero.** Bienes y consumibles en un mismo catálogo. El valor por unidad es
informativo (cuánto vale lo que hay); una compra se registra aparte como egreso en el libro. No hay enlace
entre una entrada de inventario y un vale.

**A-40 — Las existencias no se guardan, se suman.** Son el resultado de los movimientos vigentes (entrada,
salida, traslado) por artículo y ubicación. Un movimiento no se edita: se anula con motivo. No se puede sacar
más de lo que hay en la ubicación de origen, ni anular una entrada si deja una ubicación en negativo; el
desfase con la realidad se corrige con un ajuste por conteo.

**A-41 — Mínimo solo en consumibles, estado solo en bienes.** El aviso «por reponer» salta cuando la existencia
total llega al mínimo o baja de él. El responsable es por artículo, no por ubicación.

**A-42 — El arqueo guarda una foto y ofrece el ajuste.** Se guarda el saldo que el sistema tenía a la fecha y
lo contado; si después cambia el libro, el arqueo no cambia. La diferencia no se lleva sola al libro: se ofrece
un botón que la registra como ingreso (sobrante) o egreso (faltante), una sola vez.

**A-43 — Anticipo en ejercicio abierto.** La entrega es un egreso provisional sin concepto. En la rendición ordinaria del ejercicio abierto se sustituye por los gastos justificados y se devuelve el sobrante. Solo se anula desde el anticipo. A-86 y A-91 sustituyen esta mecánica si la entrega pertenece a un cierre. A-92 impide pagar automáticamente cualquier exceso.

**A-44 — La tasa del BCV se guarda con su «Fecha Valor», no con la fecha de la consulta.** El BCV publica en la
tarde la tasa del siguiente día hábil. Guardarla con su fecha hace que los movimientos de hoy sigan con la de
hoy y que el lunes ya tenga la suya desde el viernes. La consulta corre tres veces al día; repetirla no duplica.
Una tasa que cambia más de 50 % respecto a la anterior se rechaza: es más probable una lectura mala. La tasa
automática no tiene «cargada por». No se desactiva la verificación TLS del BCV: se completa su cadena por AIA.

**A-45 — Los datos en Excel son del director.** Descargar todo y cargar desde Excel solo lo hace el dueño, no
los administradores ni la plataforma (que no ve el dinero de la organización). La descarga no incluye las
cuentas personales de los miembros.

**A-46 — La carga desde Excel es todo o nada y siempre se revisa antes.** Primero se simula y se muestra qué se
crearía y qué filas fallan; solo sin errores se puede confirmar. Lo que ya existe por nombre se omite. Cada
movimiento lleva una huella de su contenido, así que subir dos veces el mismo archivo no duplica. Los miembros
entran sin acceso; los tipos de miembro nuevos, sin permisos. Los movimientos entran confirmados, a nombre del
director, y pasan por las mismas reglas que uno escrito a mano (ejercicio abierto, tasa, vale).

**A-47 — Cada organización puede cargar su propia tasa (como en Ordo).** La tasa del BCV es global y llega
sola. El director o un administrador puede cargar además una tasa propia, una por día, que solo vale para su
organización. Se usa la más reciente entre la propia y la global; si son del mismo día, gana la propia. Sirve
de respaldo si el BCV falla y también para quien trabaja con otra tasa. No se cargan tasas a futuro. Una tasa
propia ya usada en movimientos no se elimina, solo se corrige, y corregirla no cambia lo confirmado (D-09). La
plataforma no lista las tasas propias.

**A-48 — Reportes de la cuenta personal.** Cada miembro saca en Excel o PDF sus dos pantallas: «Mi cuenta»
(estado de cuenta con saldo corrido) y «Mi resumen» (lo que aportó y recibió en el libro de la organización).
El director y los administradores tienen además el reporte «Cuentas personales» (asignado, entradas, gastos y
saldo de cada miembro), y pueden sacar el estado de cuenta de un miembro, pero ambos SOLO con la supervisión
activada por la plataforma; cada consulta en pantalla queda en la bitácora como consulta de cuenta personal y
cada archivo como emisión de reporte. Los montos van en una moneda, con la tasa del día de cada movimiento.

**A-49 — Supervisión total: ver todo, no cambiar nada.** Es un permiso más del tipo de miembro («Supervisión
total»), pensado para un vicario o un consejo. Quien lo tiene ve lo mismo que el director: libro, traslados,
reportes, presupuesto, cuotas, anticipos, arqueos, inventario, asignaciones, configuración y bitácora; y las
cuentas personales solo si la plataforma activó esa supervisión. No registra, no aprueba, no anula, no edita, y
no ve «Datos en Excel» (es del director). La regla está en el servidor, no solo en los botones: las pantallas
compartidas aceptan GET con este permiso y exigen ser director o administrador para cualquier POST.

**A-50 — Cada organización tiene su manifiesto de instalación.** En iPhone la app instalada no comparte cookies
con Safari: con el manifiesto general (`start_url: /`) el ícono abría la entrada de la plataforma, donde las
cuentas de una organización no existen, y el usuario no podía entrar. Ahora toda pantalla con organización
(su entrada y el sistema) enlaza `/manifest/<enlace>.webmanifest`, con `start_url` en su enlace. Para quien ya
la instaló, la entrada principal tiene un campo «Escribe su enlace» que lleva a la entrada correcta (la app
instalada no tiene barra de direcciones).

**A-51 — La configuración de Railway vive en el panel, no en el repositorio.** Railway dejó de leer
`railway.json` / `railway.toml` («Config as Code») el 2026-12-01. Se evaluó su reemplazo, el archivo
`.railway/railway.ts` («Infrastructure as Code»), pero exige Node y la CLI de Railway en un proyecto Python
para cuatro ajustes. Se eligió el panel: comando de arranque, health check `/salud/` y reinicio del servicio
`web`, y comando y horario del servicio `tareas`. Están escritos en docs/DESPLIEGUE.md para rehacerlos.
Se borraron `railway.json` y `railway.cron.json`; `Procfile` queda como respaldo.

**A-52 — Regiones.** Una organización pertenece como máximo a una región. La FK admite nulos
durante la transición. Las migraciones no asignan casas. Inventariar enlaces y responsables, obtener
la aprobación del mapa de casas, crear regiones y asignar individualmente desde administración.
Verificar el directorio autorizado con dos identidades antes de abrir accesos. Las casas sin asignar
siguen funcionando y no son visibles para regiones. El cambio posterior de región exige revisar
históricos y vínculos del catálogo antes de habilitar una transferencia.

**A-53 — Acceso y delegación.** Cada región admite un responsable activo. Una autorización adicional
requiere otra fila explícita de acceso creada por plataforma. Solo el responsable gestiona sus tipos y
cuentas. Las cuentas delegadas se crean nuevas, sin reutilizar usuarios de otra región. No se delegan
la gestión de usuarios, el nombramiento de responsables ni privilegios de plataforma. El permiso de
observación se combina con el del recurso. Exportar exige además reportes, finanzas y el formato.
Se comprueban vigencia, región y tipo en cada consulta. Suspender una casa corta acceso local y
regional. La plataforma conserva la consulta de soporte.

**A-54 — Orígenes.** arcadeo.app corresponde a regiones, admin.arcadeo.app a plataforma y un único
nivel de slug a cada casa. Configurar .arcadeo.app en ALLOWED_HOSTS solo cuando DNS y TLS estén
listos. Mantener cookies por host y evitar comodines CSRF. Los centros observan en su propio origen
bajo /regional/casas/, sin reenviar cookies ni emitir sesiones locales. Conservar el origen anterior
y sus enlaces durante la transición. Revisar colisiones con nombres reservados antes del cambio.

**A-55 — Catálogo opcional.** El identificador de PartidaRegional es común. El responsable o un
delegado autorizado define disponibilidad, tipo, moneda y referencia. El director asocia un concepto del mismo tipo, existente o nuevo, con fecha de inicio configurable.
Desactivar impide nuevas asociaciones y conserva las anteriores. Los importes se definen localmente
en presupuestos en borrador. El catálogo no modifica movimientos ni partidas aprobadas.

**A-56 — Comparaciones.** Solicitar un intervalo común inclusivo y una moneda USD o VES. Reutilizar
reportes.services por casa, con los montos confirmados ya convertidos y sin sumar traslados,
asignaciones personales ni saldos iniciales como ingresos. Eliminar casas repetidas y rechazar el
conjunto completo ante una casa ajena. Para comparar ejercicios validar sus fechas y moneda antes
de agregar. Los saldos son cortes a fecha y no se suman entre períodos.

**A-57 — Vigencias históricas.** El director puede clasificar de forma retroactiva. Cada evento
entra en vigor ese día y deja de regir al comenzar el siguiente evento del concepto. Antes del primero
no hay clasificación. No se actualizan eventos existentes. Bloquear el concepto en la transacción,
rechazar fechas repetidas y asociaciones iguales contiguas. Al migrar, las asociaciones previas sin
fecha documentada toman la fecha local de migración, sin inferir retroactividad. Para reportes utilizar
la última fecha menor o igual al movimiento en una subconsulta restringida por organización y región.

**A-58 — Panel y observación.** El panel identifica casas inactivas de la región sin abrir su detalle
a usuarios regionales. Los indicadores generales usan casas vigentes. Los ingresos y egresos del
período se expresan en la moneda solicitada con importes congelados. Fondos disponibles suma saldos
actuales de cuentas activas de esa moneda en cajas activas. La búsqueda filtra el directorio, no los
indicadores regionales. Las cuentas personales se consultan en su propia sección y sus importes no
se suman al libro institucional. En soporte, el registro técnico de acceso no incluye el miembro consultado.

## Consolidación regional de lectura · Día 4

El permiso conjunto de observar, comparar, estadisticas, finanzas y reportes habilita el análisis. Cada sección sensible y cada formato comprueba su permiso adicional. Se rechaza la selección completa si alguna casa queda fuera del alcance. El observador permanece cerrado para casas suspendidas. La excepción histórica queda definida en A-62.

Una fila confirmada aporta una vez su equivalente registrado en USD o VES. Los traslados locales solo afectan saldos. El resultado es ingresos menos egresos. Las cuentas y cajas activas aportan fondos actuales en moneda original. Los anticipos actuales se listan en moneda nativa y nunca se suman otra vez al flujo. No hay valoración histórica de fondos, reexpresión al cambio actual ni cálculo de diferencias cambiarias.

La última vigencia aplicable en la fecha del movimiento determina su partida. Sin vínculo se conserva la fila en un grupo propio. Se usan los meses cubiertos por el intervalo y los planes aprobados en la moneda elegida, sin prorrateo. Un cambio dentro del mes deja la mensualidad en un grupo separado. Suprimir diferencias sin cobertura comparable. En un filtro de partida individual se excluye el plan ambiguo. La comparación temporal usa meses completos consecutivos del intervalo con actividad en el segundo.

## Cierre del día 4 · Decisiones aprobadas

**A-59 — Alcance.** Una región es un ámbito administrativo y de supervisión. Puede cubrir ciudades o países distintos. El alcance inicial vigente se define en A-85. El primer alcance monetario es Venezuela con USD, VES y BCV. No deducir países por dominio ni imponer fronteras. Las extensiones nacionales futuras requerirán sus propias reglas, sin cambios retroactivos.

**A-60 — Transferencias institucionales.** Complementa A-19. Traslado conserva su alcance local. Transferencia identifica por UUID una orden entre casas distintas y vigentes de la misma región activa. Cada EventoTransferencia conserva fecha efectiva, registro, usuario y ejercicio local. Solo director o administrador local opera. El envío debita la cuenta local. El destino elige la cuenta al recibir el importe completo en igual moneda. Un rechazo motivado no acredita. El origen confirma la devolución con soporte y recupera el importe en la cuenta original. La reversión completa es un nuevo envío inverso con motivo y vínculo único, iniciado por quien recibió, sujeto a nueva recepción. No hay conversiones, diferencias de cambio, inferencia de parejas ni movimientos ordinarios ficticios.

Bloquear casas por clave ordenada, región, membresía, orden al resolver, cuenta y ejercicio. Verificar fechas no futuras, orden cronológico y ejercicio abierto. Eventos y bitácora local comparten transacción. UUID único y validación del contenido del reintento. Respuesta única en base y un evento por tipo. Los asientos firmados afectan saldos, arqueos y libro de cuenta. El diario de ingresos y egresos y los presupuestos conservan su definición.

**A-61 — Corte regional.** Los envíos y créditos se presentan por fecha efectiva y moneda original. La selección determina si son internos o externos al conjunto. Solo computar el lado incluido. Para el conjunto completo, tránsito final = tránsito inicial + envíos − recepciones − devoluciones. Atribuir tránsito al origen hasta recepción o devolución real. Para subconjuntos, una recepción externa no consume tránsito propio y una salida recibida fuera del conjunto deja de estar en tránsito. El informe reconstruye el estado al cierre, incluso si hoy ya se liquidó. Los saldos actuales de cuentas activas no son saldos al cierre. No sumarlos a tránsito de otra fecha.

**A-62 — Inactivas.** Excepción a A-53 y A-58. Responsable y delegados autorizados consultan historia de su región desde Análisis, con estado explícito. Por defecto solo vigentes. Mantener cerrados acceso local y observador de inactivas, excluir sus fondos y anticipos actuales. La consulta no reactiva. El detalle requiere movimientos y las descargas requieren permiso por formato.

**A-63 — Administración regional prevista.** El responsable administra casas de su región con capacidades sensibles explícitas separadas de los permisos delegables y del observador. Incluye alta, datos, subdominio, director único, accesos y restablecimiento, suspensión y reactivación local. Mantener usuarios y tipos regionales, catálogo y lectura autorizada financiera y personal. Suspensiones de plataforma, seguridad y suscripción prevalecen. Separar el bloqueo regional del bloqueo de plataforma antes de habilitar reactivación.

**A-64 — Eliminación prevista.** Administrador general o responsable en su región. Desactivar conserva la historia. Para eliminación definitiva exigir inventario de dependencias, advertencia irreversible, confirmación reforzada, nueva comprobación de autoridad y bloqueo, respaldo recuperable y registro técnico privado. No borrar en cascada datos de terceros. Hasta aprobar política de retención y cómo conservar la conciliación histórica, bloquear eliminaciones con historia financiera, miembros, cuentas o vínculos entre organizaciones. No habilitada en el día 4.

**A-65 — Traslado de miembros y cuentas personales previsto.** El responsable autorizado gestiona la fecha efectiva y una identidad sin duplicación en su región. Cerrar acceso anterior manteniendo propiedad, asignaciones, cuotas, anticipos, movimientos y membresía histórica. Registrar saldo de cierre por moneda, destino justificado y vínculo de cuentas. Apertura desde cero tras liquidación documentada o traslado personal con débito y crédito únicos conciliados. Definir tratamiento de pendientes y reglas propias antes de implementar. Nunca mezclar dinero personal con transferencias institucionales.

## Día 5 · Administración general y regional

**A-66 — Autoridad y separación.** En admin.arcadeo.app la consola /regional/administracion/0/ exige superusuario activo de plataforma. En arcadeo.app /regional/administracion/<región>/ exige el acceso responsable activo de esa región. Se vuelven a comprobar permisos y ámbito al escribir. Ningún tipo delegado obtiene administración de casas. Las altas crean una identidad propia con cambio obligatorio de clave, sin generar actividad financiera. La plataforma asigna inicialmente casas sin región. La reasignación entre regiones con datos sigue fuera de alcance. La dirección saliente se desactiva con su membresía y se conserva para auditoría. El relevo crea una identidad local nueva y exige reautenticación, igual que el restablecimiento desde la consola.

**A-67 — Estados independientes.** La casa está vigente únicamente si plataforma la habilita, la suscripción no venció y no hay pausa regional. Los dos últimos estados no se cambian entre sí. Revocar sesiones locales al pasar de vigente a suspendida mediante la versión del usuario. Una pausa voluntaria exige ausencia de fondos en tránsito, incluidos los rechazos sin devolución. La restricción superior de seguridad puede impedir la operación aun con tránsito. En tal caso bloquear altas operativas, notificar a plataforma, conciliar por UUID y extractos, resolver el incidente, habilitar con autorización de plataforma y registrar recepción o devolución real en ejercicio abierto. No acreditar automáticamente. Si el ejercicio ya cerró, remitir el caso a revisión contable.

**A-68 — Conservación.** Completa A-64. Primera actividad es la menor fecha de movimientos institucionales y personales, traslados, arqueos, anticipos, inicio de cuota o eventos de transferencia, incluso anulados. No usar el alta administrativa. Al cumplirse el aniversario (28 de febrero si el siguiente año no tiene día 29) o existir un ejercicio cerrado que cubra al menos un año inclusive, conservar. Bloquear fechas inciertas, saldos iniciales sin fecha, presupuestos aprobados, anticipos pendientes, cuentas personales, asociaciones regionales, transferencias incluso liquidadas, restricciones superiores y dependencias externas. Son criterios conservadores de esta implementación, sujetos a revisión. Se admite una casa sin actividad demostrada ni señales de incertidumbre.

**A-69 — Baja irreversible.** Solo desde la consola autorizada. Inventario de registros firmado por diez minutos con casa, actor, región, fecha inicial y recuentos. Reautenticar y exigir nombre exacto, declaración de respaldo y aceptación. Bloquear filas y recalcular condiciones dentro de la transacción. Retirar dependientes locales antes de sus padres. Se pierde la bitácora local y la casa desaparece de los reportes. Persiste AccesoTecnico con identificador, actor, fecha y huella de la referencia de respaldo. Una referencia declarada no acredita una restauración. Aplicar el procedimiento previo del plan y suspender toda baja real hasta verificarlo.

**A-70 — Accesos privilegiados.** La consola separa administración y observación. Límites compartidos en PostgreSQL por ventana de diez minutos, 12 envíos por usuario de login central, 120 por dirección remota y 10 confirmaciones de consola por actor. Cuentan también los éxitos. Identificadores con HMAC. Verificar la dirección visible detrás del proxy antes del lanzamiento. MFA pendiente. Preparar inscripción TOTP con reautenticación y segundo factor confirmado, semilla cifrada con clave externa rotatoria, control de reutilización del intervalo, códigos aleatorios de un uso almacenados solo como hashes y consumo transaccional. Revocar sesiones y auditar recuperación o sustitución. No guardar semillas, códigos ni claves temporales en registros.

## A-71 a A-76 · Continuidad operativa

**A-71 — Monitorización basada en evidencia.** /salud/ conserva su función de comprobar el proceso. El host admin ofrece /salud/postgresql/ con SELECT 1 y respuesta vacía 204 o 503. Una observación puntual no mide disponibilidad externa. /regional/monitor/ requiere superusuario de plataforma. Mostrar registro automático BCV y fecha efectiva por separado. No inferir éxito del cron de una tasa manual ni disponibilidad del proveedor. Una transferencia rechazada sigue pendiente de devolución hasta el asiento correspondiente.

**A-72 — Bajas reales deshabilitadas.** Sustituye la habilitación manual de A-69. Ningún identificador escrito habilita por sí mismo una baja. El servidor exige entorno exclusivo de pruebas, PostgreSQL local con nombre test_, autorización explícita de ensayo y evidencia reciente coincidente. La fecha de la copia debe estar dentro de las últimas 24 horas, la verificación debe ser posterior o simultánea y la copia no debe haber expirado. Exigir huella SHA-256, procedimiento y restauración exitosa. Respaldo es una tabla de evidencia interna sin formulario administrativo. No hay ingestión automática verificada desde GitHub. Mantener cerrada la baja real aun con evidencia hasta aprobar verificación externa, restauración y recuperación selectiva. A-68 permanece vigente y se bloquean casas vinculadas por traslado de miembros.

**A-73 — Segundo factor.** Aplicar TOTP de seis cifras y períodos de 30 segundos con un intervalo adyacente de tolerancia y contador de último uso bloqueado en transacción. QR generado en servidor. Semilla aleatoria de 160 bits cifrada con Fernet y claves independientes suministradas fuera del repositorio. Alta provisional cifrada en sesión durante diez minutos. Ocho códigos aleatorios de 96 bits, solo hashes persistentes y consumo transaccional. Revocar otras sesiones al inscribir, sustituir o recuperar. El usuario recuperado debe sustituir el autenticador y custodiar los nuevos códigos. La inscripción voluntaria precede a la exigencia global. Una cuenta inscrita sigue exigiendo segundo factor aun si se retira la obligatoriedad global.

**A-74 — Intentos.** Los límites por diez minutos reservan cuota antes de autenticar. Liberar la reserva del intento correcto por señal de login o validación explícita del factor o contraseña. No borrar fallos anteriores. Límites por identidad de casa o central (12), segundo factor (8), confirmación (10) y origen de red (120). Ignorar X-Forwarded-For. Solo aceptar X-Real-IP de un último salto incluido expresamente en ARCA_PROXIES_CONFIABLES y tras verificar que sobrescribe la cabecera. En otro caso usar REMOTE_ADDR. Sin validación real del proxy puede haber límites compartidos entre usuarios.

**A-75 — Traslado de miembros.** Desarrolla A-65 sin cambio retroactivo de propiedad. Solo el responsable regional activo entre dos casas vigentes de su región. Fecha efectiva limitada al día local de confirmación. Excluir directores, administradores y perfiles de supervisión en destino. Exigir perfil de la nueva casa, identidad nueva sin coincidencias automáticas, contraseña actual del responsable y aceptación. Bloquear y comprobar autoridad, casas, membresía, perfil, límites y saldo. Relación única de origen y de destino, bitácora técnica en ambas casas. Conservar membresía inactiva, revocar usuario anterior y generar acceso independiente con clave temporal. No trasladar asignaciones, anticipos, cuotas o bienes por edición de sus propietarios.

**A-76 — Cierre personal.** Conservar ambos equivalentes históricos. Ante saldo positivo solo admitir una salida que reproduzca exactamente VES y USD con la tasa local de la fecha. Para traslado, exigir lo mismo en el destino, registrar entrada vinculada y comprobar ambos saldos en la misma transacción. En cierre documentar el destino del dinero sin entrada en la otra casa. Con saldo cero no crear movimientos de importe cero. Bloquear saldos negativos o incompletos, fechas futuras, cuotas abiertas o sin conciliación, anticipos pendientes, movimientos por aprobar, ausencia de tasa o diferencias cambiarias. Proteger asientos vinculados y asignaciones incorporadas al cierre. Un cierre personal no mueve fondos institucionales.

## Heredadas de Edumia que siguen vigentes

- **D-02 (revisado)** — El valor de una tasa se puede corregir; recalcula lo no congelado.
- **D-05** — No se guardan archivos.
- **D-09** — Lo aprobado no se recalcula ni se edita: se anula con motivo y se registra de nuevo.
- **D-28** — La llamada a la bitácora se escribe en el mismo cambio que crea el flujo.
- **D-33** — Los catálogos se borran solo si no están en uso (`on_delete=PROTECT` + `eliminar_protegido`).


## Día 6 complementario · Identidad

**A-77 — Catálogo de miembros.** Para las casas con región se sustituye la configuración local de tipos. TipoCompartido pertenece a la región y se identifica por código estable. Los seis códigos de sistema son comunes y los adicionales usan UUID. El alta de región siembra el catálogo y cada casa recibe proyecciones operativas para conservar las claves locales. El director se resuelve mediante es_dueno. Solo el responsable publica tipos y modifica sus permisos. Cambiar nombre, acceso, condición residencial o cuenta de un tipo publicado requiere otro perfil para conservar la historia. Los tipos de usuarios regionales siguen siendo independientes. Las casas sin región mantienen su configuración.

| Cargo | Administración local | Residente | Acceso y cuenta propia |
|---|---|---|---|
| Director | Sí, designa administradores | Sí | Sí |
| Subdirector y secretario | Sí, sin nombrar administradores | Sí | Sí |
| Residente | No | Sí | Sí |
| Supernumerario y cooperador | No | No | No, pueden aportar |
| Adicional | Permisos seleccionados, sin mando estructural | Configurable | Configurable |

Siguen vigentes las condiciones de consulta de cuentas ajenas y los límites de plataforma.

**A-78 — Residencia.** Una cuenta regional puede tener una única membresía local vinculada por región, comprobada personalmente por el responsable. Cada membresía solo acepta un vínculo. La identidad se conserva con credenciales y sesiones independientes. La cuenta de plataforma queda fuera del padrón. Hasta verificar una residencia, se indica como pendiente y no se fabrica una membresía. El traslado documenta origen y destino y actualiza el vínculo en la transacción de cierre. Para un relevo de dirección con residencia verificada se conserva la misma membresía como Residente y se invalidan sesiones. Rigen los límites de suscripción. Los titulares de cargos administrativos deben dejar el cargo antes del traslado.

**A-79 — Evidencia.** Cargo registra altas y cambios desde la implantación. Los perfiles anteriores permanecen sin homologación. El directorio exige observar, personales, reportes, comparar y estadisticas. Para importes exige además movimientos y finanzas. Los aportes se presentan como ingresos confirmados asociados al miembro en USD histórico, sin inferir su naturaleza por el texto. El filtro de tipo emplea la ficha para la distribución y la vigencia para aportes. Fechas anteriores a la evidencia o con relevos ambiguos quedan sin acreditar. La vista inicial considera casas vigentes y cuenta membresías activas. El historial incluye bajas.

## Día 7A · Rectificación y revisión previa

**A-80 — Corrección de residencia.** Solo el responsable regional activo rectifica una vinculación de su región. Exigir contraseña actual con límite de intentos, sesión MFA si está inscrito o es obligatoria, motivo cerrado, confirmación y coincidencia del identificador de membresía, usuario local y subdominio. Firmar durante diez minutos la cuenta, vínculo anterior, región, actor y versión de sesión. Revalidar y bloquear las filas dentro de una transacción. Registrar origen y destino en AccesoTecnico sin nombres ni saldos. No mover usuarios, permisos, membresías o fondos. Un traslado real sigue A-75 y A-76.

**A-81 — Directorio.** Paginar las fichas con orden estable y filtros conservados. Mostrar los traslados de las fichas de la página y calcular las cifras de distribución e ingresos sobre el universo autorizado completo. No incluir fichas sin autorización en los selectores. Mantener el diagnóstico real fuera del repositorio.

## Día 7B complementario · Equipo y privacidad

**A-82 — Consulta personal local.** Sustituye la decisión de plataforma sobre la visibilidad local y la inclusión implícita de cuentas ajenas por supervisión o administración de A-06, A-48 y A-49. Solo el director vigente decide desde Configuración → Privacidad de cuentas personales, con contraseña actual, límite de intentos, control de versión y bitácora. Conservar el valor previo de `director_ve_cuentas_personales` como interruptor de casa. Apagado impide toda lectura local ajena, incluida la del director. Encendido permite al director consultar y conceder por membresía a cada subdirector o secretario reconocido por código de la región, con cargo, usuario y membresía activos. Los demás perfiles carecen de esa facultad. Una bandera administrativa, un nombre o un vínculo residencial son insuficientes. Los permisos individuales nacen apagados. Apagar revoca las concesiones. Un cambio de cargo, de identidad o una baja revoca la autorización afectada. Un relevo de dirección cierra la consulta local y exige una nueva decisión. Preservar la cuenta propia y el libro institucional.

**A-83 — Observación independiente.** Plataforma conserva la observación general sin membresías. El titular regional ve todas sus casas. Cada delegado requiere observar y personales en su región activa. La sección personal admite consulta histórica de casas inactivas por esa misma vía. Las descargas regionales requieren además reportes y el permiso de formato. Usar el estado de cuenta del miembro seleccionado o el resumen de cuentas de la casa, indicando cuál se descarga. Aplicar el control antes de generar el archivo. A-79 exige ahora miembros en el lugar de personales para el directorio, además de observar, reportes, comparar y estadísticas. Los importes institucionales conservan los requisitos de finanzas y movimientos. Las transferencias y sus alertas en análisis requieren transferencias. El saldo institucional sigue incluyendo sus asientos reales. Los registros locales de consulta y concesión se escriben en RegistroAuditoria. AccesoTecnico registra consultas centrales, denegaciones identificables y cambios del equipo por identificadores internos. Excluir importes, nombres, claves, semillas y filtros libres.

**A-84 — Titular y equipo.** Mantener AccesoRegional, TipoRegional, el catálogo independiente TipoCompartido, la residencia uno a uno y Factor. Solo plataforma nombra, sustituye, suspende, reactiva o restablece al titular. La restricción de base permite como máximo un titular activo. Las regiones nuevas o con titular suspendido quedan sin titular operativo hasta un nombramiento o reactivación explícita. El relevo verifica al anterior bajo bloqueo, exige reautenticación, conserva la ficha histórica y revoca sesiones de ambas partes. Puede promoverse a un delegado activo que ya cambió su clave temporal. Conservar MFA, residencia, cuenta personal y membresías locales. Una clave nueva exige cambio al entrar y se presenta una sola vez. La denominación de la región es configurable, sin efecto sobre permisos.

Solo el titular puede administrar cargos y accesos delegados en su región. Los tres perfiles iniciales nuevos comienzan vacíos. Conservar sin cambios perfiles preexistentes de igual nombre. `permisos_propios` nulo hereda el cargo, una lista lo reemplaza y una lista vacía retira todas las capacidades. Usar exclusivamente PERMISOS. Delegar, alterar la titularidad, administrar accesos de plataforma, modificar el catálogo de miembros, ejecutar traslados y realizar operaciones críticas de casas quedan fuera de los permisos delegables. Se delega la edición de dirección y contacto de casas vigentes, la lectura del catálogo y las consultas autorizadas. Cada cambio de acceso y cada modificación de permisos heredados incrementan la versión de sesión de las cuentas afectadas. La revocación alcanza la identidad central completa si participa en varias regiones. Las credenciales locales son independientes. La inscripción MFA está disponible para todo acceso regional y su exigencia sigue la política de activación gradual.

## Definiciones posteriores al día 7C

**A-85 — Región inicial.** Sustituye el alcance territorial inicial de A-59. La primera región se denomina Venezuela y comprende exclusivamente el territorio venezolano. Conservar la arquitectura multirregional y la independencia entre región, dominio y reglas monetarias. No incorporar restricciones geográficas fijas ni asignar casas automáticamente. La región y su titularidad requieren alta o verificación autorizada.

**A-86 — Inmutabilidad del ejercicio cerrado.** Los ejercicios económicos cerrados deben permanecer inalterables. Ninguna corrección, anulación o rendición posterior puede reescribir sus registros, estados, saldos, tasas ni presupuestos. Las compensaciones deben documentarse en un ejercicio abierto y vincularse al original. En 7E.2 rigen la [política de ajustes](AJUSTES_CIERRE.md) y las decisiones A-90 a A-92. Un rechazo documentado no modifica el resultado histórico.

**A-87 — Cargos locales vacantes.** No es obligatorio ocupar simultáneamente Dirección, Subdirección y Secretaría. Las vacantes se cubren posteriormente por las interfaces autorizadas, sin personas ficticias. Se conserva la unicidad de la dirección y la protección contra dejar una casa involuntariamente sin responsable. El alta actual exige director. La decisión de no exigir la terna completa no cambia ese requisito por sí sola.

**A-88 — Nombramiento del titular.** La región inicial es Venezuela según A-85. El superadministrador registra directamente al titular desde `admin.arcadeo.app`, con la denominación visible configurable «Vicario Regional». Su identidad no es requisito de despliegue. La región puede quedar temporalmente sin titular operativo según A-84. Verificar y vincular su residencia por separado cuando se identifique la membresía, sin inferir identidad ni conceder cargos locales.

**A-89 — Homologación de Arenales.** Conservar cargos y accesos existentes. No asignar cargos automáticamente ni generar accesos a miembros existentes durante la homologación. Cualquier nombramiento o habilitación posterior requiere su propio acto autorizado. Conservar las fichas pendientes de clasificación con su tipo heredado, identificadores, cuentas personales, saldos, movimientos y relaciones históricas. Si el perfil propuesto requiere un acceso inexistente, mantener la ficha pendiente. La simulación de 7C con altas ficticias no autoriza reproducir esas altas en datos reales.

## Día 7E.2 · Autorización y conciliación

**A-90 — Autorización local de ajustes de cierre.** Cuando el director es el único cargo administrativo puede solicitar y aprobar en dos actuaciones reautenticadas. Si existe Subdirección o Secretaría, deben intervenir Dirección y una persona distinta en uno de esos cargos. Verificar al aprobar la estructura, el mandato y la vigencia de ambas identidades. La ausencia, una suspensión o la pérdida de permisos particulares no crean vacantes. Un cambio de cargo o reenvío no puede rebajar la autorización exigida en un trámite. Exigir confirmación expresa, motivo, comprobante, vínculo, control concurrente y bitácora transaccional. La región conserva su supervisión sin facultad de firma.

**A-91 — Ejecución y moneda.** Conservar la entrega al cierre. Las justificaciones y reclasificaciones no mueven caja. Contabilizar un reintegro comprobado una sola vez en el ejercicio abierto, separado de ingresos ordinarios. Exponer los ajustes aparte del presupuesto ordinario y conciliar los efectos de saldo. Conservar los equivalentes históricos proporcionales. Aplicar la tasa de A-47 de la fecha efectiva al dinero recibido. Separar la diferencia cambiaria sin revalorizar históricos.

**A-92 — Casos especiales.** El exceso requiere justificación y autorización específica, también en el abierto. Rectificar con otro ajuste vinculado sin borrar el aprobado. Conservar el historial de las cuentas personales y sus permisos propios. Mantener protegidos los casos que necesiten reglas adicionales, incluyendo la devolución de un reintegro efectivo y la instrumentación del desembolso por exceso.

## Día 7E.5 · Preparación del lanzamiento

**A-93 — Excepción temporal de Pillow.** Aceptación condicionada al alcance revisado de 13.0.0. Mantener mitigaciones, vigilancia diaria y validación de la corrección compatible. Revaluar cualquier cambio de rutas o dependencias. Evidencia y límites en [7E.5](DIA_7E_5.md).

**A-94 — DNS y HTTPS.** Cloudflare solo como DNS de ARCA y terminación HTTPS directa en Railway. Mantener la configuración TLS general de la zona y los registros ajenos. Altas y publicación sujetas a autorización de intervención.

**A-95 — Transición conservadora.** Aprobado el alcance de vincular Arenales a Venezuela según A-85 y A-87 a A-89. Conservar Director, accesos, miembros, cuentas, pendientes e históricos. No otorgar cargos ni credenciales. El propietario registra posteriormente al titular regional. La ejecución en producción y el corte requieren autorización independiente.

**A-96 — Identidad y traslado entre casas.** El nombre de usuario se reserva globalmente sin distinguir mayúsculas. La identidad local acompaña a la persona sin restablecer sus credenciales ni importar permisos. La pertenencia histórica permanece en origen. No fusionar cuentas ni conceder acceso por traslado. Exigir conciliación de dispositivos, revocación de sesiones, residencia explícita y conservación de ambos libros. Esta decisión sustituye el criterio anterior de nombres repetibles por casa y emisión de nuevas credenciales al trasladar. Ver [procedimiento](IDENTIDAD_TRASLADOS.md).

**A-97 — Por justificar · estabilización 4, candidato local.** Sustituye la liquidación automática de A-43 en ejercicios abiertos. La entrega es una salida de caja provisional. La justificación registra el gasto por concepto sin otra salida. Mientras se admitan más comprobantes el saldo sigue por justificar. Al marcar el resto para devolución pasa íntegramente a pendiente de recepción. Solo la confirmación independiente por administración local devuelve fondos a la cuenta y nunca constituye ingreso ordinario. No sumar los dos componentes y el pendiente total. La anulación corresponde exclusivamente a una entrega que nunca se hizo efectiva, sin aplicaciones. Se bloquean excesos y anulaciones aisladas.

La justificación usa la parte proporcional de los equivalentes de la entrega, con redondeo acumulado. La recepción usa la tasa aplicable a su fecha y separa la diferencia en la moneda contraparte. A-86 y A-90 a A-92 siguen rigiendo el cierre. Los ajustes posteriores descuentan los tramos ya aplicados. Los comprobantes se identifican por referencia. La consulta del beneficiario se filtra por su membresía actual, sin extender privilegios sobre el libro ni sobre cuentas personales.

**A-98 — Planificación y aprobación regional, candidato local.** Amplía A-24. Se conserva un presupuesto por caja y ejercicio, expresado en USD o VES. El importe mensual fijo coexiste con el calendario de importes y el extraordinario en un único mes. No se contabilizan agrupadores como partidas adicionales. Una plantilla regional corresponde a las fechas exactas del ejercicio y la moneda presupuestaria. La versión se fija al crear el presupuesto. Los valores de referencia orientan y no obligan a copiar importes. La casa selecciona conceptos vinculados por Dirección y puede incluir otros conceptos clasificados. La propuesta toma el último vínculo aplicable hasta el fin del ejercicio. Los movimientos se siguen clasificando a su propia fecha.

Para esta implementación se consideran sujetas a aprobación regional las casas con región. Sustituye su aprobación y reapertura locales. Sin región se conserva el circuito local. La directiva elabora, Dirección envía y un revisor autorizado inicia revisión, corrige o devuelve. Un aprobador puede aprobar la versión guardada, incluso si la revisó él mismo, con reautenticación. El permiso para autorizar modificaciones es distinto del de primera aprobación. Se conserva el plan vigente mientras se tramita su sustitución. En ejercicios abiertos el reemplazo aprobado cubre el ejercicio completo y el historial conserva las versiones anteriores. No se alteran movimientos, equivalentes ni cierres.

La consulta usa presupuestos. Las facultades plantillas, revisar_plan, aprobar_plan, modificar_plan y exportar_plan no se agregan a los cargos delegados existentes. La descarga exige además reportes y el formato. Los consolidados exigen comparar, la ejecución requiere los controles del análisis financiero y los avisos de exceso requieren alertas. La supervisión general no habilita escritura presupuestaria.

**A-99 — Clasificación y habilitación independientes.** Precisa A-77 a A-79. El tipo compartido estándar Residente admite ficha sin usuario con activación pendiente. Se conserva la cuenta personal y la residencia computa aunque no se pueda iniciar sesión. La clasificación por sí sola no crea credenciales, privilegios ni vinculaciones regionales. Se mantiene la posibilidad de alta inicial con acceso explícito por la directiva autorizada. Solo Dirección puede habilitar posteriormente al residente pendiente desde la casa vigente. El nombre de usuario debe ser único en toda la plataforma, sin distinción de mayúsculas. Se conserva la clave temporal con cambio obligatorio. Los cargos administrativos requieren usuario. Los tipos personalizados conservan sus reglas. El traslado mantiene la condición de acceso y protege la ficha histórica de origen.

Se ratifica A-98 para todas las casas regionalizadas de Venezuela, sin excepción por plantilla o por antigüedad de la propuesta. La casa prepara y solo Dirección remite. La región puede revisar, corregir, devolver y aprobar con permisos específicos. Los aprobados conservan su vigencia hasta aprobar la modificación en ejercicio abierto. Las casas sin región mantienen su circuito local y se protegen los expedientes con tramitación regional previa.

**A-100 — Entrega al publicar una plantilla.** Amplía A-98. El envío a todas las casas toma las vigentes de esa región en la publicación. La selección explícita se limita a las vigentes elegidas. Una entrega por casa y versión, sin reconstrucción retroactiva. El ejercicio debe coincidir en ambas fechas y estar abierto. Una caja compatible es una caja activa de la misma casa. Las cajas admiten ambas monedas y la plantilla fija la moneda de planificación. Si hay varias, el Director selecciona una libre. Si faltan ejercicio, caja o clasificación obligatoria, la entrega indica los requisitos. El Director completa mediante los flujos existentes y vuelve a pulsar Completar entrega. No se crean ejercicios, cuentas ni vínculos ficticios.

La casa recibe una propuesta mensual editable, con la referencia una sola vez en el concepto apto de menor identificador de la partida. Se prefieren los conceptos de detalle para no sumar simultáneamente el principal. Si solo es obligatorio el agrupador se propone el primer hijo vinculado según el orden de la plantilla. Las líneas opcionales restantes se ofrecen sin sumarlas. La directiva puede redistribuir y variar los importes. Debe guardar antes de que el Director remita. La aprobación sigue siendo regional. El borrador no altera saldos, movimientos ni partidas aprobadas.

Si no queda caja libre se informa de la existencia de presupuesto previo. Una versión posterior releva las entregas pendientes de la serie, incluso si una casa sale de la selección. No cambia los presupuestos ya creados ni mueve sus versiones. Los reintentos sin cambio no generan otro borrador ni otro evento. El seguimiento muestra el estado de entrega y la tramitación de la propuesta. Se respetan consulta regional, comparación, aislamiento, autorizaciones y cierres.
