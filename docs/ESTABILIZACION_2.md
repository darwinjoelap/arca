# ARCA · Contraseña y referencias del BCV

En el inicio de sesión, el botón del ojo muestra u oculta el mismo campo de contraseña. Se oculta de nuevo al enviar el formulario o abandonar la pestaña. Sin JavaScript se mantiene el acceso anterior. MFA y los formularios de emisión de credenciales no cambian.

El panel de la casa informa de las referencias oficiales USD/VES y EUR/VES. La tasa aplicada al libro conserva las reglas de fecha, fuente y tasa propia. EUR no se puede seleccionar como moneda operativa. En la administración de tasas, desplegar **Histórico EUR/VES** para ver la fecha valor, el importe y la última actualización de cada referencia.

La tarea habitual descarga una página y registra primero USD. El euro exige fecha valor, un importe positivo y el control de variación de A-44. Si falla, se conserva el último registro y se avisa en el log. Una cotización anterior se identifica con **Sin tasa de hoy**, que también puede aparecer en días no hábiles. Si solo existe una publicación futura se marca **Próxima · no vigente**. El histórico comienza con la primera descarga válida, sin reconstruir fechas anteriores.

La migración `cambio.0005_referencia_euro` añade dos tablas independientes para la referencia diaria y sus revisiones. No cambia filas existentes. En una reversión de código conservar las tablas y los movimientos posteriores al despliegue. Verificar la versión de web y tareas, la salud y el archivado antes de reanudar la actualización programada.
