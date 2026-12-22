# ARCA · Propuesta de ajustes por ejercicios cerrados

**Pendiente de aprobación e implementación.** A-86 fija la inmutabilidad. Esta propuesta define cómo resolver diferencias sin reabrir el ejercicio.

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
