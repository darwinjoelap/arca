# ARCA · Ajustes de ejercicios cerrados

## Día 7E.2 · Política vigente

Rigen A-86 y A-90 a A-92. La aprobación está habilitada en el candidato local. No se han aplicado ajustes en datos reales.

ARCA registra la entrega como un egreso provisional. La rendición ordinaria anula el vale de entrega y crea egresos por los gastos justificados. En un ejercicio abierto el sobrante vuelve al saldo por la diferencia entre esos importes. Una anulación quita del cálculo el movimiento original. Un arqueo con diferencia crea un movimiento por el faltante o sobrante. Los traslados y las transferencias entre casas tienen registros propios. El catálogo regional clasifica conceptos por vigencia, sin modificar el vale. Ninguno de estos mecanismos debe servir para sustituir un asiento cerrado.

### Protección activa

- Los servicios comprueban el ejercicio y bloquean filas. PostgreSQL verifica también el registro anterior y el nuevo ante escrituras masivas, cambios de fecha, cambio de ejercicio y borrados. Un cierre no puede editarse ni reabrirse. Se conservan movimientos, traslados, anticipos y vínculos de gastos, arqueos, presupuestos, partidas y eventos de transferencia. No recalcular pendientes de un cierre al corregir la tasa.
- Se protege el saldo acumulado incluso ante una fecha anterior a un cierre posterior de la misma casa. Si quedó un período anterior abierto, revisar esa secuencia antes de intentar operar. El saldo inicial carece de fecha, por lo que tras el primer cierre solo se admiten altas con saldo inicial cero. Se conserva el saldo inicial existente y su moneda. Un cierre, incluso corto, impide eliminar la casa junto con sus registros.
- Cada casa registra el evento de una transferencia en su propio ejercicio abierto. Una recepción posterior al cierre del origen agrega un evento en destino y conserva el envío y el tránsito al corte. Una revisión rechazada solo documenta la decisión, incluso si el ejercicio de destino se cerró mientras se esperaba. El rechazo no altera el libro.

### Tramitación local

Desde el detalle del vale confirmado de un ejercicio cerrado o de su anticipo se puede solicitar un ajuste de la misma casa, con fecha efectiva posterior al cierre, dentro de un ejercicio abierto y hasta hoy. Indicar importe en moneda original, motivo, referencia del comprobante y concepto de destino cuando corresponda. La referencia identifica el soporte, cuya autenticidad debe contrastar el revisor. La solicitud conserva autor, hora e identificador único. Un reintento idéntico reutiliza la solicitud. No repetir comprobante para el mismo vale y clase salvo rechazo previo.

La solicitud y la aprobación son actos separados con reautenticación y limitación de intentos. La segunda acción exige confirmar expresamente y fundamentar la decisión. La bitácora, la resolución y el efecto contable se confirman juntos o se revierten juntos. `APROBAR_AJUSTES_CIERRE` permite suspender la aprobación sin desproteger el historial.

| Estructura de la casa | Resolución |
|---|---|
| Dirección como único cargo administrativo | La misma persona puede aprobar su solicitud después de volver a identificarse y confirmar. La bitácora indica autorización individual. |
| Existe Subdirección o Secretaría | Una persona solicita y otra aprueba. Deben intervenir Dirección y uno de esos cargos en cualquier orden. Dos auxiliares no sustituyen a Dirección. |
| Cargo con acceso suspendido, membresía desactivada o usuario ausente | Sigue contando para la doble firma mientras conserve el cargo. Las autorizaciones de consulta personal son independientes. |
| Estructura incompatible, administrador heredado sin clasificación o firma no verificable | Conservar la solicitud y revisar. No conceder firma individual por omisión. |

Se bloquea la casa durante las altas administrativas, los cambios y la resolución. Se comprueba de nuevo al solicitante por membresía, usuario, cargo, historial de nombramientos y versión de sesión. Un cargo nombrado y retirado entre ambos pasos impide pasar a firma única. Se preserva el requisito más estricto de las solicitudes pendientes o rechazadas del mismo vale, incluso ante un reenvío con UUID o comprobante distinto. La vacante debe ser formal y anterior a la solicitud, sin trámites incompatibles. Los cambios de cargo legítimos se gestionan por las interfaces de administración existentes. Si no existe firmante válido queda pendiente. La supervisión regional conserva la lectura autorizada y no interviene en la aprobación.

### Conciliación ensayada

| Operación en USD | Saldo de la cuenta | Pendiente de rendición | Ingreso ordinario del nuevo período |
|---|---:|---:|---:|
| Al cierre, saldo inicial 50 más ingresos 200 menos entrega 100 | 150 | 100 | 0 |
| Justificación de 30 y después 50 | 150 | 20 | 0 |
| Solicitud de reintegro de 20 sin aprobar | 150 | 20 | 0 |
| Recepción real de 20 comprobada y aprobada | 170 | 0 | 0 |

El vale de entrega sigue confirmado y el anticipo conserva el estado que tenía al cierre. La consulta vigente resta solo justificaciones y reintegros aprobados. Con tasa histórica de 80 VES por USD, la porción reintegrada equivalía a 1.600 VES. Si la tasa aplicable al cobro es 100, se muestran 2.000 VES y una diferencia informativa de 400 VES, sin sumarla al efectivo ni reconocer automáticamente un resultado cambiario. El redondeo proporcional se calcula por tramos acumulados a cuatro decimales.

El informe de ajustes y sus exportaciones PDF y Excel identifican el ajuste y su original. El libro de cuenta los distingue con AJ. El estado ordinario, el diario, el flujo mensual del ejercicio y el comparativo de presupuesto muestran notas separadas. En el análisis regional, el ejercicio y la fecha filtran el ajuste, y la partida y concepto filtran el original. Se exige acceso a movimientos y además a anticipos para consultar sus liquidaciones. Los fondos actuales incorporan el efecto aprobado una vez. Los importes ordinarios y la ejecución aprobada quedan separados. Los pendientes actuales y los saldos de hoy no sustituyen al corte histórico.

### Rectificaciones y casos protegidos

- Una rectificación compensa íntegramente un ajuste aprobado mediante un registro nuevo de la misma casa y vale. Identificar el ajuste, replicar su importe y justificar la corrección. El servidor comprueba el vínculo, la fecha y la ausencia de una rectificación previa o en trámite. Rechazar una solicitud libera el vínculo. No reescribir ni encadenar rectificaciones. Para corregir parcialmente, compensar primero el ajuste documental erróneo y documentar después el correcto.
- Si se rectifica una justificación, vuelve a quedar pendiente el importe correspondiente desde esa fecha. La reclasificación y su rectificación no mueven caja. La rectificación de una corrección de saldo aplica el signo inverso y conserva los equivalentes. Una devolución de dinero realmente cobrada no se deshace con un asiento documental. Requiere definir el pago efectivo, su autorización y la diferencia de cambio.
- No rendir más que el importe entregado o el saldo que queda pendiente. En el ejercicio abierto se rechaza el exceso antes de anular el provisional. En el cerrado se comprueba al solicitar y al aprobar. El circuito específico para gastos excedentes requiere definir soportes, autorización y desembolso. No registrar automáticamente una reposición.
- Los movimientos personales se protegen según su fecha y casa, también al cambiar la fecha o borrar en lote. Se conserva la protección de las cuentas trasladadas y el aislamiento de sus titulares. No se habilitan ajustes personales desde el vale institucional. Las asignaciones personales, los arqueos y los gastos ya rendidos vinculados requieren revisión propia. Un vale pendiente al cierre sigue sin efecto en caja.

### Migración y reversión

Aplicar `core.0014`, `finanzas.0006`, `finanzas.0007` y `finanzas.0008` con respaldo verificado y escrituras suspendidas. La última migración incorpora las dos modalidades, la constancia de solicitud, la referencia a la rectificación, restricciones y protección en PostgreSQL del historial personal. Las solicitudes antiguas sin constancia de cargo se conservan sin atribuirles una firma retrospectiva.

Se verificó el artefacto de 7A por SHA-256 y se descifró mediante GnuPG y Pinentry local. Restauración transaccional en PostgreSQL 18.6 temporal de loopback con SCRAM. Se compararon las columnas originales de 27 tablas y las de las 42 tablas del esquema de 7D, con 43 tablas desde finanzas.0007. Se contrastaron saldos por cuenta y por membresía en ambas monedas con los servicios, presupuestos, pendientes, configuraciones, claves foráneas, índices y UUID. Sin diferencias en los registros preexistentes ni concesiones nuevas. Se retiró el clúster y se mantuvo la evidencia privada fuera de Git. El respaldo carecía de anticipos y partidas presupuestarias, por lo que esos casos se validaron con datos ficticios.

Repetir la conciliación con un respaldo del corte antes de publicar. Ante un incidente, suspender aprobaciones y escrituras, conservar el registro de eventos posteriores y reconstruir en una copia aislada. La reversión de 0008 se bloquea si pierde constancias o vínculos y la de 0007 si hay solicitudes. Preferir una corrección hacia delante. Nunca restaurar sobre operaciones posteriores sin reconciliar.
