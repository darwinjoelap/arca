# Guía de trabajo de ARCA

## Arquitectura y decisiones

Leer docs/ESTADO.md, docs/DECISIONES.md y docs/PLAN_LANZAMIENTO.md antes de cambiar un flujo. Las decisiones A-01 a A-56 y las heredadas vigentes son la referencia. Registrar contradicciones y pedir aprobación antes de resolverlas.

Monolito Django 5.2 con Python 3.13 y PostgreSQL compartido. core resuelve identidad, permisos y bitácora. organizaciones administra membresías, ejercicios y plataforma. finanzas concentra el libro y los traslados. presupuestos, reportes, inventario y personal mantienen sus propias reglas. cambio administra tasas y sync recibe movimientos con o sin conexión. Mantener las reglas en servicios compartidos por las distintas vías de entrada.

## Aislamiento y seguridad

- Resolver la organización desde la membresía activa y vigente mediante core/middleware.py. El enlace identifica la entrada. No confiar en identificadores enviados por el cliente para otorgar acceso.
- Filtrar consultas, relaciones, formularios, informes y exportaciones por organización. Usar core/mixins.py y comprobar permisos tanto al leer como al escribir. Probar con dos organizaciones y con membresías revocadas.
- El director es único. La supervisión total permite lectura. El acceso del director a cuentas personales requiere el interruptor de plataforma y bitácora. Respetar la separación del soporte según A-07 y A-37. La supervisión regional tiene su propia autorización para cuentas personales.
- No editar movimientos aprobados. Anular con motivo y registrar de nuevo. Respetar correlativos por caja y ejercicio, tasas congeladas y separación de traslados. Registrar operaciones sensibles en la bitácora.
- Preservar la idempotencia por uuid_cliente y la identidad de usuario y organización en la cola offline. Conservar pendientes al cambiar de sesión. Mantener el manifiesto por organización.
- No publicar secretos, archivos .env, volcados ni contraseñas temporales. No usar credenciales de producción para pruebas.

## Plataforma, región y organización

- Mantener una sola base. Las organizaciones sin región siguen operativas. Nunca asignarlas por defecto ni deducir una región del dominio.
- Validar el host y el usuario en regiones/middleware.py y la membresía local en core/middleware.py. Conservar las cookies por host. No enviar tokens o credenciales en enlaces.
- El observador vive en el origen de plataforma o región, sin membresía ficticia. Exigir en servidor observar y permiso específico. Solo GET y HEAD. Usar proyecciones de campos explícitos y registrar acceso administrativo en AccesoTecnico, sin importes ni datos personales.
- Solo un responsable puede administrar tipos y cuentas de su región. Filtrar formularios por región. Nunca tomar del cliente el actor, la región efectiva, la condición de responsable o permisos de plataforma.
- El catálogo permite publicar referencias. La administración local decide vincular conceptos existentes. No alterar PartidaPresupuestaria, su importe o su aprobación al vincular.
- Probar dos regiones, revocación, host incorrecto, sesiones ajenas y exportaciones por formato. Comprobar además la suite local existente y migración de casas sin asignar.

## Validación local

Usar un entorno virtual con requirements.txt y comprobar con python -m pip check. Antes de ejecutar Django, definir en el proceso DATABASE_URL de un clúster PostgreSQL desechable local con permiso de crear bases, SECRET_KEY aleatoria, ALLOWED_HOSTS locales y DJANGO_SETTINGS_MODULE=config.settings.test. Verificar el destino sin imprimir credenciales. Los ajustes de prueba leen la misma variable que base.py y pueden heredar .env. Django crea test_<nombre>.

Reproducir los pasos de .github/workflows/validacion.yml en la base aislada. Comprobar migraciones desde cero, ejecutar toda la suite y registrar advertencias. No silenciar fallos para aprobar la integración.

## Despliegue

Seguir docs/DESPLIEGUE.md y A-51. Railway toma main y configura web y tareas en el panel. Procfile queda como respaldo. No publicar, fusionar ni desplegar sin autorización expresa. Antes de un lanzamiento comprobar CI, respaldo recuperable, migraciones y plan de reversión. Verificar después el commit de ambos servicios, HTTPS, /salud/, conectividad PostgreSQL y ejecución del cron BCV. La ruta de salud solo comprueba el proceso. Para arcadeo.app prever sincronización de pendientes en el dominio anterior antes de redirigir.
