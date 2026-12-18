# Lanzamiento comercial de ARCA en arcadeo.app

Seguimiento iniciado el 17 de diciembre de 2026. Cada casilla describe un resultado verificable. Los cambios de producción requieren autorización expresa.

## Día 1 — Estabilización y pruebas

- [x] Partir de main limpio y sincronizado en bd0a102. Crear feature/arcadeo-launch.
- [x] Verificar dependencias y registrar diagnósticos en ESTADO.md.
- [x] Aplicar las migraciones desde cero y aprobar 234 pruebas en PostgreSQL 18 aislado.
- [x] Preparar CI y guía AGENTS.md.
- [ ] Verificar la primera ejecución en GitHub Actions tras autorizar la publicación.

## Día 2 — Seguridad y aislamiento multiorganización

- [ ] Obtener aprobación para resolver la discrepancia A-07/A-37 en Django Admin.
- [ ] Probar que soporte sin membresía no consulta dinero y que dos organizaciones no comparten datos en vistas, exportaciones ni sincronización.
- [ ] Revisar recuperación de claves, controles administrativos y avisos de dependencias. Validar las correcciones con la suite completa y repetir la auditoría.

## Día 3 — Centro de control de ARCADEO

- [ ] Gestionar altas, suspensión, límites y vencimientos desde plataforma con permisos y bitácora.
- [ ] Verificar transferencia de dirección sin perder la condición de director único ni mostrar datos financieros.

## Día 4 — Suscripciones, pagos y renovaciones

- [ ] Registrar pagos y renovaciones con historial por organización y evitar duplicados.
- [ ] Probar límites, avisos, vencimiento y recuperación del acceso al renovar.

## Día 5 — Migración a arcadeo.app

- [ ] Validar DNS, certificado HTTPS, hosts, CSRF, enlaces y manifiestos por organización.
- [ ] Probar en Android y iPhone la sincronización de pendientes en el origen anterior antes de redirigir. Verificar acceso en el nuevo dominio y documentar reversión.

## Día 6 — Monitorización, respaldo y recuperación

- [ ] Restaurar un respaldo cifrado en un entorno aislado, comprobar integridad y registrar tiempos.
- [ ] Verificar alertas de disponibilidad, conexión PostgreSQL, respaldos y última ejecución real del BCV.

## Día 7 — Validación integral y lanzamiento

- [ ] Aprobar CI y pruebas de extremo a extremo con dos organizaciones, diferentes roles y captura offline.
- [ ] Cerrar riesgos críticos, verificar reversión y obtener autorización de lanzamiento.
- [ ] Verificar versión publicada, HTTPS, acceso y tareas después del lanzamiento.
