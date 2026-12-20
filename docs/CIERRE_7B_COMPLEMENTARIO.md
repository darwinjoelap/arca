# ARCA · Cierre complementario del día 7B

**Resultado local** · 397 pruebas aprobadas sobre PostgreSQL 18 aislado. Los cambios parten de `bdf935e9d0decca717a795a49dfe78b9c87494e7` en `feature/arcadeo-launch` y siguen pendientes de revisión y commit. El SHA anterior identifica la versión de 7A.

## Administración

En `admin.arcadeo.app`, Administración → Regiones permite crear y editar regiones. La denominación del titular se configura en la ficha de región. Administración → Usuarios y titular reúne a los usuarios de la región. Plataforma registra nombre, usuario, correo y teléfono del titular. Puede nombrar a una persona nueva o promover a un delegado que completó su activación. El acceso temporal exige cambiar la clave. Un restablecimiento conserva el segundo factor. La sustitución exige confirmar al titular vigente y la contraseña de quien actúa. El registro anterior permanece suspendido con su historial y residencia. Solo puede haber un titular activo. Si está suspendido, la región puede quedar provisionalmente sin titular operativo.

En `arcadeo.app`, Administración regional → Usuarios y permisos ofrece búsqueda, filtros por cargo, acceso y MFA, paginación, residencia vinculada e historial. Administrador regional, Secretario regional y Observador regional son perfiles configurables. Un perfil creado por la migración comienza vacío. Los perfiles existentes conservan sus permisos. Solo el titular gestiona el equipo. La selección individual reemplaza al conjunto del cargo. Desmarcar la selección individual restaura la herencia del cargo. Para retirar todos los permisos conservando el acceso, activar la selección individual y dejar todas las casillas vacías.

El cambio de permisos, la suspensión, la reactivación, el relevo y el cierre explícito invalidan las sesiones centrales afectadas. Un cambio de permisos de un cargo alcanza a quienes lo heredan. La versión de sesión pertenece al usuario central y su revocación puede exigir identificarse de nuevo en otras regiones de esa misma cuenta. Se conservan la membresía, el historial, los saldos y las credenciales locales independientes. Para vincular o corregir la residencia se utiliza el flujo de Miembros con verificación de identidad. Los permisos locales dependen exclusivamente del cargo en la casa.

## Matriz de privacidad

| Actor y origen | Cuenta propia local | Lectura de cuentas ajenas | Cambiar la política de una casa |
| --- | --- | --- | --- |
| Plataforma | Sin membresía de oficio | Todas las casas, también sin región | Sin acceso a este control local |
| Titular regional | Con su identidad residencial local | Todas las casas de su región | Solo si es director por nombramiento local independiente |
| Delegado regional | Según su membresía local | Observar y personales en su región | Solo por nombramiento local independiente como director |
| Director local | Sí | Con interruptor general encendido | Sí, con reautenticación |
| Subdirector o secretario local | Sí | Interruptor encendido y concesión a esa membresía y cargo | Nunca |
| Residente | Sí | Nunca por residencia | Nunca |
| Supervisor, administrador heredado o tipo adicional | Según su cuenta | Sin acceso por ese cargo | Nunca |
| Supernumerario y cooperador iniciales | Sin acceso por defecto | Sin acceso | Sin acceso |

El director abre Configuración → Privacidad de cuentas personales. Apagar retira todas las autorizaciones individuales. Encender de nuevo solo habilita al director. Al cambiar la dirección se requiere una decisión nueva. Las asignaciones institucionales siguen disponibles a sus gestores. La lectura ajena cubre saldos, movimientos, estadísticas y archivos de consulta, sin edición. El observador regional consulta también el histórico personal de casas inactivas. Cada lectura autorizada se registra antes de entregar datos. Una falla de registro bloquea la operación. Los intentos denegados en las rutas personales identificadas se registran sin copiar el identificador introducido por el solicitante.

## Grupos de delegación

| Grupo | Alcance y condiciones |
| --- | --- |
| Casas | Observación. Edición separada de dirección y contacto de casas vigentes. Altas, bajas, dirección y restricciones permanecen reservadas. |
| Miembros | Directorio e historial con observar, miembros, reportes, comparación y estadísticas. Los aportes requieren además movimientos y finanzas. Traslado y vinculación quedan reservados al titular. |
| Finanzas institucionales | Finanzas, movimientos, inventario, anticipos y cuotas con autorizaciones independientes. |
| Cuentas personales | Observar y personales. El interruptor local carece de efecto en la consulta central. |
| Presupuestos | Lectura de presupuesto y ejecución. Permiso separado para administrar partidas regionales. |
| Transferencias | Informes de transferencias y tránsito con permiso específico dentro del análisis. Las operaciones siguen en las casas. |
| Reportes y estadísticas | Observación, finanzas, reportes, comparación y estadísticas para el análisis. Alertas sujetas a permiso y ámbito de cada módulo. |
| Exportaciones | PDF y Excel independientes. La exportación personal regional exige observar, personales, reportes y el formato solicitado. |
| Catálogo de miembros | Consulta delegable. Publicar tipos y modificar sus permisos corresponde al titular. |

Los controles de servidor son comunes a solicitudes normales y HTMX. La API de sincronización es institucional. El observador solo admite GET y HEAD. Se preservan los bloqueos de conservación, respaldo y eliminación definitiva.

## Evidencias y transición

- Las 367 pruebas de referencia pasaron antes de los cambios. La ejecución final sumó 30 nuevas y terminó con 397 correctas y cero fallidas. Se ajustaron las pruebas afectadas por el traslado de la configuración al director, la reautenticación, los perfiles iniciales y la independencia de miembros y transferencias.
- Las pruebas incluyen las ocho combinaciones locales, privacidad de la cuenta propia, rechazo de autorizaciones cruzadas y cambios obsoletos, denegación de escrituras, auditoría, exportaciones, suspensión y reactivación, promoción, relevo con residencia, MFA y dos sustituciones simultáneas con una sola ganadora. La simulación de fallo de auditoría genera errores de servidor esperados y comprueba que no se entregan datos ni se confirman permisos.
- Navegador local con datos ficticios en 1440 × 1050, 820 × 1180 y 390 × 844. Se comprobó la búsqueda en ambos directorios, el estado de las casillas según herencia y selección individual y el control del director. Sin desbordamiento horizontal en las vistas capturadas.
- `pip check`, comprobación de Django, detección de cambios de modelos y migraciones correctos. `check --deploy` mantiene security.W005 y security.W021. Revisar HTTPS de todos los subdominios antes de extender HSTS o solicitar precarga. No se cambiaron dependencias.
- `organizaciones.0009` conserva el interruptor previo, añade una revisión y crea las concesiones individuales apagadas. `regiones.0006` añade denominación, permisos individuales, revisión e historial técnico. Completa los perfiles ausentes sin sobrescribir coincidencias. Se ensayaron ambas desde cero y con datos sintéticos sobre el esquema de 7A. Los cargos delegados existentes necesitan concesión explícita para las nuevas capacidades.
- **Arenales** queda sin homologar. El diagnóstico anterior indicó cinco configuraciones de cuenta personal que deben preservarse. La homologación de la subdirección, la emisión de acceso y la autorización para leer cuentas ajenas son decisiones independientes. No asignar el tipo heredado 6 por coincidencia ni deducir una residencia o región. Conservar fuera de Git cualquier informe nominal.
- **Dictamen** · Preparado para revisión local. La restauración de 7A precede a estas dos migraciones. Antes de publicar, confirmar el nuevo SHA, el respaldo recuperable, un ensayo autorizado con copia actual, los permisos y residencias, CI, MFA, dominios, dispositivos y las autorizaciones de cada paso. Si se revierte, bloquear primero las rutas sensibles para evitar que una versión anterior reabra autorizaciones colectivas o ignore revocaciones. Seguir el [plan de recuperación](DIA_7B.md).
