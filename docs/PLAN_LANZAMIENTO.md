# Lanzamiento comercial de ARCA en arcadeo.app

Seguimiento iniciado el 17 de diciembre de 2026. Cada casilla describe un resultado verificable. Los cambios de producción requieren autorización expresa.

## Día 1 — Estabilización y pruebas

- [x] Partir de main limpio y sincronizado en bd0a102. Crear feature/arcadeo-launch.
- [x] Verificar dependencias y registrar diagnósticos en ESTADO.md.
- [x] Aplicar las migraciones desde cero y aprobar 234 pruebas en PostgreSQL 18 aislado.
- [x] Preparar CI y guía AGENTS.md.
- [ ] Verificar la primera ejecución en GitHub Actions tras autorizar la publicación.

## Día 2 — Arquitectura jerárquica, seguridad y permisos

- [x] Introducir región opcional y accesos separados, sin asignación automática.
- [x] Preparar observador, control de host, catálogo regional y consulta por período.
- [x] Probar actualizaciones en PostgreSQL y repetir auditoría.
- [x] Confirmar alcance personal de soporte y política para asociaciones históricas.

## Día 3 — Dashboard regional y directorio visual de casas

- [x] Mostrar solo casas autorizadas, navegación por capacidades y estados de acceso.
- [x] Completar consulta paginada, gestión de tipos y usuarios, adopción local con vigencias retroactivas.
- [x] Comprobar panel, directorio y observador en Chrome con tres tamaños de ventana.
- [ ] Validar en navegador accesos, revocación, exportaciones y flujos de claves.

## Día 4 — Supervisión, comparaciones y reportes consolidados

- [x] Conciliar totales, ejecución, partidas comunes, ejercicios, históricos, alertas y tendencias.
- [x] Verificar moneda, selección duplicada y exportación PDF y Excel del consolidado.
- [ ] Ampliar pruebas de traslados locales, fondos y gráficos de tendencias.

### Administración y continuidad del historial

- [x] Día 4. Transferencias en la misma moneda, tránsito, reversión completa, históricos autorizados, alertas, comparación libre y gráfico mensual. Repetir validación visual interactiva antes de publicar.
- [ ] Día 5. Separar administración del observador. Capacidades sensibles exclusivas del responsable en su región, sin delegación implícita. Crear casa con datos básicos, estado, región resuelta en servidor, validación de slug único y reservado, director único y acceso inicial con cambio obligatorio. Reutilizar crear_organizacion y verificar configuración inicial. Ejemplo de host futuro arenales.arcadeo.app, sin alta DNS individual tras validar comodín y TLS.
- [ ] Día 5. Edición de datos, asignación y recuperación de acceso del director, suspensión y reactivación regional. Distinguir bloqueo regional, restricción impuesta por plataforma y vencimiento. Probar dos regiones, tareas simultáneas y revocación.
- [ ] Día 5. Diseñar eliminación para plataforma y responsable de la región. Mostrar resumen de registros e impacto en reportes, transferencias pendientes y liquidadas, miembros, cuentas personales y relaciones externas. Bloquear ante dependencias sin resolución aprobada. Verificar copia y ensayo de restauración antes de confirmar por nombre o frase. Registrar actor, fecha, identificador y resultado en registro privado sin secretos. Sin borrado de registros reales.
- [ ] Fase posterior acordada. Traslado de miembro dentro de la región según A-65, con fecha, conciliación y revocación del acceso previo. Diseñar cierre y nueva cuenta personal o traslado de fondos con historial, saldo final, destino, idempotencia y reglas distintas del flujo institucional.
- [ ] Validar grandes volúmenes, paginar bandeja y detalle, y definir gestión de incidencias si una cuenta o casa queda suspendida en tránsito. Probar cambio regional con operaciones vinculadas antes de permitir reasignaciones.

## Día 5 — Consola administrativa y configuración de dominios

- [ ] Validar mapa de asignaciones, altas, transferencia segura, renovaciones y credenciales.
- [ ] Probar wildcard, HTTPS y cookies por host con autorización previa. Revisar MFA y límites de intentos.

## Día 6 — Monitorización, PWA, respaldos y recuperación

- [ ] Verificar salud web, PostgreSQL, cron y última copia desde la consola. Restaurar en aislamiento.
- [ ] Sincronizar pendientes del origen anterior y verificar reinstalación en Android y iPhone antes de redirigir.

## Día 7 — Validación integral y lanzamiento controlado

- [ ] Aprobar CI y pruebas con dos regiones, múltiples roles y operación sin conexión.
- [ ] Cerrar riesgos críticos, verificar reversión y obtener autorización expresa de lanzamiento.
- [ ] Verificar versión, HTTPS, autenticación y tareas tras la publicación.
