# ARCA · Propuesta de ajustes por ejercicios cerrados

**A-86 implementada en el candidato local.** La protección del cierre y el registro de solicitudes están activos. La autorización de efectos contables sigue pendiente.

## Día 7E.1 · Funcionamiento y límites

ARCA registra la entrega como un egreso provisional. La rendición ordinaria anula el vale de entrega y crea egresos por los gastos justificados. En un ejercicio abierto el sobrante vuelve al saldo por la diferencia entre esos importes. Una anulación quita del cálculo el movimiento original. Un arqueo con diferencia crea un movimiento por el faltante o sobrante. Los traslados y las transferencias entre casas tienen registros propios. El catálogo regional clasifica conceptos por vigencia, sin modificar el vale. Ninguno de estos mecanismos debe servir para sustituir un asiento cerrado.

### Protección activa

- Los servicios comprueban el ejercicio y bloquean filas. PostgreSQL verifica también el registro anterior y el nuevo ante escrituras masivas, cambios de fecha, cambio de ejercicio y borrados. Un cierre no puede editarse ni reabrirse. Se conservan movimientos, traslados, anticipos y vínculos de gastos, arqueos, presupuestos, partidas y eventos de transferencia. No recalcular pendientes de un cierre al corregir la tasa.
- Se protege el saldo acumulado incluso ante una fecha anterior a un cierre posterior de la misma casa. Si quedó un período anterior abierto, revisar esa secuencia antes de intentar operar. El saldo inicial carece de fecha, por lo que tras el primer cierre solo se admiten altas con saldo inicial cero. Se conserva el saldo inicial existente y su moneda. Un cierre, incluso corto, impide eliminar la casa junto con sus registros.
- Cada casa registra el evento de una transferencia en su propio ejercicio abierto. Una recepción posterior al cierre del origen agrega un evento en destino y conserva el envío y el tránsito al corte. Una revisión rechazada solo documenta la decisión, incluso si el ejercicio de destino se cerró mientras se esperaba. El rechazo no altera el libro.

### Tramitación local

Desde el detalle del vale confirmado de un ejercicio cerrado o de su anticipo se puede solicitar un ajuste de la misma casa, con fecha efectiva posterior al cierre, dentro de un ejercicio abierto y hasta hoy. Indicar importe en moneda original, motivo, referencia del comprobante y concepto de destino cuando corresponda. La referencia identifica el soporte, cuya autenticidad debe contrastar el revisor. La solicitud conserva autor, hora e identificador único. Un reintento idéntico reutiliza la solicitud. No repetir comprobante para el mismo vale y clase salvo rechazo previo.

La aprobación está deshabilitada por defecto en el servidor. No se ha configurado una vía de activación en producción. Las pruebas habilitan exclusivamente en su proceso `APROBAR_AJUSTES_CIERRE`. La propuesta exige dos cuentas locales distintas, Dirección y una Subdirección o Secretaría vigentes, reautenticación de ambas, fundamento de revisión y bitácora. Al resolver se vuelven a comprobar permisos, sesión, ejercicio, cuenta e importe pendiente bajo bloqueo transaccional. La región y la plataforma no firman por la casa. Con solo Dirección, conservar la solicitud pendiente hasta que se designe a otra persona real autorizada. Cualquier excepción necesita una decisión expresa y controles propios.

### Conciliación ensayada

| Operación en USD | Saldo de la cuenta | Pendiente de rendición | Ingreso ordinario del nuevo período |
|---|---:|---:|---:|
| Al cierre, saldo inicial 50 más ingresos 200 menos entrega 100 | 150 | 100 | 0 |
| Justificación de 30 y después 50 | 150 | 20 | 0 |
| Solicitud de reintegro de 20 sin aprobar | 150 | 20 | 0 |
| Recepción real de 20 comprobada y aprobada | 170 | 0 | 0 |

El vale de entrega sigue confirmado y el anticipo conserva el estado que tenía al cierre. La consulta vigente resta solo justificaciones y reintegros aprobados. Con tasa histórica de 80 VES por USD, la porción reintegrada equivalía a 1.600 VES. Si la tasa aplicable al cobro es 100, se muestran 2.000 VES y una diferencia informativa de 400 VES, sin sumarla al efectivo ni reconocer automáticamente un resultado cambiario. El redondeo proporcional se calcula por tramos acumulados a cuatro decimales.

El informe de ajustes y sus exportaciones PDF y Excel identifican el ajuste y su original. El libro de cuenta los distingue con AJ. El estado ordinario, el diario, el flujo mensual del ejercicio y el comparativo de presupuesto muestran notas separadas. En el análisis regional, el ejercicio y la fecha filtran el ajuste, y la partida y concepto filtran el original. Se exige acceso a movimientos y además a anticipos para consultar sus liquidaciones. Los fondos actuales incorporan el efecto aprobado una vez. Los importes ordinarios y la ejecución aprobada quedan separados. Los pendientes actuales y los saldos de hoy no sustituyen al corte histórico.

### Decisiones y casos pendientes

1. Ratificar la doble intervención local o definir un segundo autorizador local específico. No hay autorización automática para un director único.
2. Ratificar el anexo separado del presupuesto abierto o definir su incidencia por partida y período. Conservar siempre la ejecución cerrada.
3. Ratificar los equivalentes proporcionales y la tasa del reintegro según A-47 o definir otro tratamiento para la diferencia. No automatizar asientos de cambio.
4. La simulación admite una sola compensación de importe, anulación de asiento erróneo o reclasificación por vale ordinario. Permite varias liquidaciones parciales de una entrega hasta su importe. Excesos, nuevas rectificaciones de un ajuste, operaciones con moneda incompatible, gastos ya rendidos, arqueos y asignaciones personales vinculadas requieren revisión. No usar la compensación de un error para simular una devolución de dinero real. Los vales pendientes al cierre permanecen sin aprobar, sin efecto en caja. Queda por definir su resolución documental.

### Migración y reversión

Aplicar juntas `core.0014`, `finanzas.0006` y `finanzas.0007` con respaldo verificado y escrituras suspendidas. Antes de publicar, ensayar con copia autorizada y comparar cierres, fechas, saldos, pendientes y equivalentes. Los disparadores protegen escrituras futuras y no reparan inconsistencias previas. La reversión ensayada corresponde a una tabla de ajustes vacía. Si ya existen solicitudes, la migración impide eliminar la tabla. Conservar eventos posteriores al corte, verificar una copia independiente y preparar corrección hacia delante con conciliación antes de reanudar. No retirar protecciones ni restaurar sobre registros nuevos.

## Propuesta contable de 7D

## Registro común

- Impedir edición, aprobación tardía, anulación, eliminación o sustitución de asientos, rendiciones y presupuestos cerrados por cualquier vía. Mantener la operación, su estado histórico, sus equivalentes y la tasa original.
- Documentar en un ejercicio abierto de la misma casa la fecha efectiva, operación y ejercicio originales, motivo, comprobante, cuenta, moneda, importes, responsable y aprobación. Usar identificador único por solicitud, control de importes ya compensados y validación bajo bloqueo. Exigir revisión independiente de quien solicita el ajuste.
- Separar la reclasificación sin caja del cobro o pago efectivo. Mostrar el ajuste en una sección propia del período abierto. Conservar intacta la ejecución presupuestaria cerrada. Conciliar caja, partidas, anticipos y consolidado antes de confirmar. Una rectificación posterior requiere otro vínculo trazable.

## Tratamiento por operación

| Caso | Propuesta |
|---|---|
| Rendición posterior al cierre | Mantener la entrega provisional original. Reclasificar en el ejercicio abierto la parte justificada desde anticipo hacia gastos por concepto sin un segundo egreso de caja. Aplicar las devoluciones contra el provisional cuando se cobren. Mantener lo no justificado ni reintegrado pendiente. Si se justifica un exceso, documentarlo y registrar la salida adicional solo al pagarla. Determinar el estado vigente a partir de los registros vinculados sin sobrescribir el estado al cierre. |
| Anulación | Si el asiento fue erróneo, registrar su contrapartida por el importe no compensado como corrección de saldo, sin simular un cobro o pago. Si existió el flujo real, compensar caja solo cuando se acredite la devolución. En una transferencia entre casas aplicar el flujo inverso autorizado, con confirmación de ambas y sin duplicar ingresos o egresos regionales. |
| Corrección | Para concepto equivocado, reclasificar el mismo importe entre conceptos sin afectar caja. Para un importe erróneo, registrar únicamente la diferencia firmada y conciliada con el comprobante. Para un registro pendiente de aprobación al cierre, resolver documentalmente en el abierto sin aprobar ni revertir un asiento que nunca afectó caja. |

**Ejemplo en USD.** Se entregaron 100 en el ejercicio cerrado. En el abierto se justifican 80 y se reciben 20. Reclasificar 80 del provisional al gasto definitivo, con efecto neto cero en caja. Registrar el reintegro de 20 contra el provisional, separado del ingreso ordinario. Variación de caja del abierto de +20 y salida neta acumulada de 80. Si aún no se reciben los 20, siguen pendientes y la variación de caja es cero.

**Decisiones por aprobar.** Definir quién revisa y autoriza, cómo se presentan las correcciones en el presupuesto abierto y la política de diferencias cambiarias. Se propone conservar los equivalentes originales proporcionales en compensaciones documentales, aplicar a flujos nuevos la tasa de su fecha según A-47 y exponer por separado la diferencia. Bloquear los casos sin conciliación o con monedas incompatibles hasta definir el tratamiento. No recalcular históricos.
